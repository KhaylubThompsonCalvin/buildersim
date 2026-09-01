"""Owner CLI: admin bootstrap and database administration.

    flask --app webapp admin-create
    flask --app webapp admin-reset-password
    flask --app webapp db-status
    flask --app webapp db-schema
    flask --app webapp db-backup
    flask --app webapp db-upgrade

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

    @app.cli.command("db-upgrade")
    def db_upgrade() -> None:
        """Back up, then migrate the database to head."""
        path = current_app.config["DATABASE"]
        if migrate_mod.current_revision(path) is not None:
            dest = backup_database(path, label="pre-migration")
            click.echo(f"backup written: {dest}")
        migrate_mod.upgrade_to_head(path)
        click.echo(f"database at head: {migrate_mod.current_revision(path)}")
