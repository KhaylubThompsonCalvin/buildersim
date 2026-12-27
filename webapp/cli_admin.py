"""Owner CLI: admin bootstrap and database administration.

    flask --app webapp admin-create
    flask --app webapp admin-reset-password
    flask --app webapp db-status
    flask --app webapp db-schema
    flask --app webapp db-backup
    flask --app webapp db-upgrade
    flask --app webapp ai-status
    flask --app webapp ai-check
    flask --app webapp ai-eval

Passwords are prompted without echo and never printed, logged, or stored in
anything but an Argon2id hash.
"""
from __future__ import annotations

import click
from flask import Flask, current_app
from sqlalchemy import inspect, text

from webapp import migrate as migrate_mod
from webapp import security
from webapp.db import utcnow
from webapp.models import User
from webapp.services.jobs import backup_database
from webapp.services.users import normalize_email


def _session():
    return current_app.extensions["session_factory"]()


def register_cli(app: Flask) -> None:

    @app.cli.command("admin-create")
    def admin_create() -> None:
        """Create an administrator account (secure local bootstrap)."""
        email = normalize_email(click.prompt("Admin email"))
        password = click.prompt(
            "Password", hide_input=True, confirmation_prompt=True)
        if len(password) < 10:
            raise click.ClickException("Use at least 10 characters.")
        db = _session()
        try:
            if db.query(User).filter_by(email=email).one_or_none():
                raise click.ClickException("That email already exists.")
            db.add(User(
                email=email, role="admin", status="active",
                password_hash=security.hash_password(password),
                verified_at=utcnow(),
            ))
            db.commit()
        finally:
            db.close()
        click.echo(f"Administrator {email} created.")

    @app.cli.command("admin-reset-password")
    def admin_reset_password() -> None:
        """Reset a local account password (invalidates existing sessions)."""
        email = normalize_email(click.prompt("Account email"))
        password = click.prompt(
            "New password", hide_input=True, confirmation_prompt=True)
        if len(password) < 10:
            raise click.ClickException("Use at least 10 characters.")
        db = _session()
        try:
            user = db.query(User).filter_by(email=email).one_or_none()
            if user is None:
                raise click.ClickException("No such account.")
            user.password_hash = security.hash_password(password)
            user.session_epoch += 1
            user.failed_logins = 0
            user.locked_until = None
            if user.status == "invited":
                user.status = "active"
                user.verified_at = utcnow()
            db.commit()
        finally:
            db.close()
        click.echo(f"Password updated for {email}. Old sessions invalidated.")

    @app.cli.command("db-status")
    def db_status() -> None:
        """Database location, migration revision, and table row counts."""
        path = current_app.config["DATABASE"]
        click.echo(f"database: {path}")
        click.echo(f"alembic current: {migrate_mod.current_revision(path)}")
        click.echo(f"alembic head:    {migrate_mod.head_revision(path)}")
        engine = current_app.extensions["db_engine"]
        with engine.connect() as conn:
            fk = conn.execute(text("PRAGMA foreign_keys")).scalar()
            click.echo(f"foreign_keys pragma: {fk}")
            for table in sorted(inspect(engine).get_table_names()):
                count = conn.execute(
                    text(f'SELECT COUNT(*) FROM "{table}"')).scalar()
                click.echo(f"  {table:<18} {count} rows")

    @app.cli.command("db-schema")
    def db_schema() -> None:
        """Print every table, column, and constraint."""
        engine = current_app.extensions["db_engine"]
        inspector = inspect(engine)
        for table in sorted(inspector.get_table_names()):
            click.echo(f"\nTABLE {table}")
            for col in inspector.get_columns(table):
                nullable = "NULL" if col["nullable"] else "NOT NULL"
                click.echo(f"  {col['name']:<24} {col['type']} {nullable}")
            for fk in inspector.get_foreign_keys(table):
                click.echo(f"  FK {fk['constrained_columns']} -> "
                           f"{fk['referred_table']}{fk['referred_columns']}")
            for uq in inspector.get_unique_constraints(table):
                click.echo(f"  UNIQUE {uq['column_names']}")
            for ix in inspector.get_indexes(table):
                click.echo(f"  INDEX {ix['name']} {ix['column_names']}")

    @app.cli.command("db-backup")
    def db_backup() -> None:
        """Timestamped backup into instance/Backups."""
        dest = backup_database(current_app.config["DATABASE"], label="manual")
        click.echo(f"backup written: {dest}")

    @app.cli.command("market-index-import")
    @click.option("--series", default="WPUSI012011", show_default=True)
    @click.option("--file", "path", required=True, type=click.Path(exists=True, dir_okay=False))
    @click.option("--source-url", default=None)
    def market_index_import(series: str, path: str, source_url: str | None) -> None:
        """Import a FRED CSV of a price index (market context, never a price).
        A backup is taken first; re-importing the same file changes nothing."""
        import os
        from webapp.services import market_index
        text = open(path, encoding="utf-8-sig").read()
        backup_database(current_app.config["DATABASE"], label="pre-index-import")
        db = _session()
        try:
            report = market_index.import_csv(
                db, text, series_id=series, source_url=source_url,
                file_name=os.path.basename(path))
            db.commit()
        except market_index.MarketIndexError as exc:
            db.rollback()
            raise click.ClickException(str(exc))
        finally:
            db.close()
        click.echo(f"{series}: {report['created']} created · {report['updated']} updated · "
                   f"{report['unchanged']} unchanged · {report['skipped']} skipped")

    @app.cli.command("serve")
    @click.option("--host", default="127.0.0.1")
    @click.option("--port", default=8080, type=int)
    @click.option("--threads", default=8, type=int)
    def serve(host: str, port: int, threads: int) -> None:
        """Serve with the production WSGI server (waitress)."""
        from waitress import serve as waitress_serve
        click.echo(f"waitress serving on http://{host}:{port} "
                   f"({threads} threads)")
        waitress_serve(current_app._get_current_object(), host=host,
                       port=port, threads=threads)

    @app.cli.command("email-status")
    def email_status() -> None:
        """Show the configured email provider and whether its settings are
        present. Never prints secret values."""
        import os as _os
        provider = current_app.extensions["email_provider"]
        click.echo(f"provider: {provider.name}")
        if provider.name == "smtp":
            for var in ("BUILDERSIM_SMTP_HOST", "BUILDERSIM_SMTP_PORT",
                        "BUILDERSIM_SMTP_USERNAME",
                        "BUILDERSIM_SMTP_PASSWORD",
                        "BUILDERSIM_SMTP_SENDER",
                        "BUILDERSIM_SMTP_SENDER_NAME",
                        "BUILDERSIM_BASE_URL"):
                click.echo(f"  {var}: "
                           f"{'set' if _os.environ.get(var) else 'MISSING'}")
            tls = _os.environ.get("BUILDERSIM_SMTP_USE_TLS", "true")
            click.echo(f"  TLS: "
                       f"{'disabled' if tls.lower() == 'false' else 'enabled'}")
        else:
            click.echo("  development outbox: no external mail leaves "
                       "this machine")

    @app.cli.command("ai-status")
    def ai_status() -> None:
        """Is AI request drafting on? Never prints the key; sends nothing."""
        on = bool(current_app.config.get("ANTHROPIC_API_KEY"))
        click.echo(f"AI drafting: {'on' if on else 'off'}")
        click.echo(f"  BUILDERSIM_ANTHROPIC_API_KEY: {'set' if on else 'MISSING'}")
        click.echo(f"  model: {current_app.config.get('ANTHROPIC_MODEL') or 'claude-haiku-5-5'}")
        if not on:
            click.echo("  To turn it on: docs/owner/ai-drafting.md (key in .env locally, in the Render dashboard online).")

    @app.cli.command("ai-eval")
    @click.option("--yes", is_flag=True, help="Send without asking (one paid request per message).")
    @click.option("--limit", type=click.IntRange(min=1), help="Only the first N messages.")
    @click.option("--bar", type=click.FloatRange(0, 100), help="Fail unless this percent are right and none are silently wrong.")
    def ai_eval(yes: bool, limit: int | None, bar: float | None) -> None:
        """Score the drafter on the fictional manager messages in data/draft_eval (paid; saves nothing)."""
        from webapp.services import draft_eval as ev
        from webapp.services import request_draft as rd
        drafter = rd.drafter_for(current_app)
        if drafter is None:
            raise click.ClickException("AI drafting is off: no API key is set. See docs/owner/ai-drafting.md.")
        cases = ev.load_cases()[:limit]
        if not yes:
            click.confirm(f"This sends {len(cases)} paid requests to Anthropic. Continue?", abort=True)
        packs = current_app.extensions["packs"]
        catalog, tally, tokens = rd.catalog(packs), {"right": 0, "asked": 0, "silent": 0}, [0, 0]
        for case in cases:
            try:
                raw, usage = drafter.draft(case["text"], catalog)
            except rd.DraftError as exc:
                raise click.ClickException(f"Stopped at {case['id']}: {exc}")
            result = ev.score(case, rd.validate(raw, packs))
            tally[result.verdict] += 1
            tokens = [tokens[0] + (usage.get("input_tokens") or 0), tokens[1] + (usage.get("output_tokens") or 0)]
            if result.verdict != "right":
                click.echo(f"  {result.verdict.upper()} {case['id']}: {'; '.join(result.notes)}")
        click.echo(f"right: {tally['right']} of {len(cases)}")
        click.echo(f"wrong or unsure, but the app would stop and ask: {tally['asked']}")
        click.echo(f"silently wrong: {tally['silent']}")
        click.echo(f"tokens: {tokens[0]} in, {tokens[1]} out")
        if bar is not None and (tally["silent"] or 100 * tally["right"] / len(cases) < bar):
            raise click.ClickException(f"Below the bar ({bar:g}% right and none silently wrong).")

    @app.cli.command("ai-check")
    @click.option("--yes", is_flag=True, help="Send without asking (one paid request).")
    def ai_check(yes: bool) -> None:
        """Send ONE fictional turnover request to the model and print the checked draft (a few cents)."""
        from webapp.services import request_draft as rd
        drafter = rd.drafter_for(current_app)
        if drafter is None:
            raise click.ClickException("AI drafting is off: no API key is set. See docs/owner/ai-drafting.md.")
        if not yes:
            click.confirm("This sends one request to Anthropic (billed, a few cents). Continue?", abort=True)
        packs = current_app.extensions["packs"]
        try:
            raw, usage = drafter.draft(rd.SAMPLE_REQUEST, rd.catalog(packs))
        except rd.DraftError as exc:
            raise click.ClickException(str(exc))
        d = rd.validate(raw, packs)
        click.echo(f"Request: {rd.SAMPLE_REQUEST}")
        click.echo(f"Drafted by {usage.get('model')} ({usage.get('input_tokens')} tokens in, "
                   f"{usage.get('output_tokens')} tokens out)")
        for item in d.items:
            shown = ", ".join(f"{k}={v}" for k, v in item.inputs.items() if v != 0)
            click.echo(f"  ITEM {item.name}: {shown}")
        for line in d.dropped:
            click.echo(f"  LEFT OUT {line}")
        for q in d.questions:
            click.echo(f"  QUESTION {q}")
        if not d.items:
            raise click.ClickException("The model answered, but no item passed the checks. Read the lines above.")
        click.echo("Check passed: the key works and the draft validated. Nothing was saved.")

    @app.cli.command("email-test")
    @click.option("--to", "to_email", prompt="Destination email",
                  help="Where to send the harmless test message.")
    def email_test(to_email: str) -> None:
        """Send one harmless test email through the CONFIGURED provider and
        report honestly what the provider said. Never prints secrets."""
        from webapp.services.emailer import deliver
        from webapp.services.users import (
            UserError, normalize_email, validate_email_address,
        )
        to_email = normalize_email(to_email)
        try:
            validate_email_address(to_email)
        except UserError as exc:
            raise click.ClickException(str(exc))
        provider = current_app.extensions["email_provider"]
        db = _session()
        try:
            event = deliver(
                db, provider, to=to_email,
                subject="Manors.ai test message",
                template="owner_test",
                body=("This is a test message from your Manors Bid "
                      "installation. If you are reading it in "
                      "your inbox, transactional email delivery works.\n\n"
                      "No action is needed."))
            db.commit()
            if event.status == "sent":
                if provider.name == "outbox":
                    click.echo("accepted (DEVELOPMENT OUTBOX ONLY: nothing "
                               "left this machine; see /admin/outbox)")
                else:
                    click.echo(f"accepted by provider ({provider.name}); "
                               f"check the {to_email} inbox to confirm "
                               f"real delivery")
            else:
                click.echo(f"send failed via {provider.name}: "
                           f"{event.provider_error or 'no detail'}")
                raise SystemExit(1)
        finally:
            db.close()

    @app.cli.command("db-upgrade")
    def db_upgrade() -> None:
        """Back up, then migrate the database to head."""
        path = current_app.config["DATABASE"]
        if migrate_mod.current_revision(path) is not None:
            dest = backup_database(path, label="pre-migration")
            click.echo(f"backup written: {dest}")
        migrate_mod.upgrade_to_head(path)
        click.echo(f"database at head: {migrate_mod.current_revision(path)}")
