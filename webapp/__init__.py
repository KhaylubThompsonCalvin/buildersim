"""Flask app factory: durable persistence, authentication, admin, portal.

Run locally:

    .venv/Scripts/python -m flask --app webapp run

Configuration comes from environment variables (production) or defaults
(development). The SQLite database lives in instance/; migrations are
Alembic-managed and a non-empty database is backed up before any automatic
upgrade. See docs/database/runbook.md.
"""
from __future__ import annotations

import os
import pathlib
import secrets
from datetime import timedelta

from flask import Flask, g, request

from webapp import migrate as migrate_mod
from webapp import security
from webapp.db import make_engine, make_session_factory
from webapp.services.jobs import DbStore, backup_database, load_packs_and_crosswalk

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def _resolve_secret_key(instance_dir: pathlib.Path) -> str:
    env = os.environ.get("BUILDERSIM_SECRET_KEY")
    if env:
        return env
    key_file = instance_dir / "secret_key"
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip()
    key = secrets.token_hex(32)
    key_file.write_text(key, encoding="utf-8")
    return key


def _load_dotenv() -> None:
    """Load KEY=VALUE lines from an optional repo-root .env into the
    environment WITHOUT overriding variables that are already set. The
    file is gitignored; it is the local home for SMTP credentials so they
    never live in a shell profile or, worse, in Git."""
    env_file = REPO_ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _sep, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key:
            os.environ.setdefault(key, value)


def _email_provider(app: Flask):
    """The ONE provider-selection rule, shared by every consumer: web
    requests and CLI commands both go through create_app, so both get the
    provider chosen here. EMAIL_PROVIDER=smtp yields SmtpProvider (with a
    clear error if required settings are missing); anything else yields
    the development outbox."""
    from webapp.services.emailer import OutboxProvider, SmtpProvider
    if app.config["EMAIL_PROVIDER"] == "smtp":
        host = os.environ.get("BUILDERSIM_SMTP_HOST")
        sender = os.environ.get("BUILDERSIM_SMTP_SENDER")
        if not host or not sender:
            raise RuntimeError(
                "EMAIL_PROVIDER=smtp requires BUILDERSIM_SMTP_HOST and "
                "BUILDERSIM_SMTP_SENDER; run 'flask email-status' to see "
                "what is missing.")
        return SmtpProvider(
            host=host,
            port=int(os.environ.get("BUILDERSIM_SMTP_PORT", "587")),
            username=os.environ.get("BUILDERSIM_SMTP_USERNAME"),
            password=os.environ.get("BUILDERSIM_SMTP_PASSWORD"),
            sender=sender,
            use_tls=os.environ.get(
                "BUILDERSIM_SMTP_USE_TLS", "true").lower() != "false",
            sender_name=os.environ.get("BUILDERSIM_SMTP_SENDER_NAME"),
        )
    return OutboxProvider()


def create_app(config: dict | None = None) -> Flask:
    if not (config or {}).get("TESTING"):
        # The suite must stay deterministic even when the owner has a real
        # .env with live SMTP credentials sitting in the repo root.
        _load_dotenv()
    app = Flask(__name__)
    instance_dir = pathlib.Path(app.instance_path)
    instance_dir.mkdir(parents=True, exist_ok=True)

    production = os.environ.get("BUILDERSIM_ENV", "").lower() == "production"
    app.config.update(
        PRODUCTION=production,
        DATABASE=os.environ.get(
            "BUILDERSIM_DATABASE", str(instance_dir / "buildersim.sqlite")),
        # Under TESTING, environment variables must not be able to smuggle
        # in the real SMTP provider (dotenv is already skipped, but a
        # shell-exported BUILDERSIM_EMAIL_PROVIDER=smtp would otherwise
        # leak through and let pytest send real mail). A test that wants
        # SmtpProvider passes EMAIL_PROVIDER explicitly in its config.
        EMAIL_PROVIDER=("outbox" if (config or {}).get("TESTING")
                        else os.environ.get(
                            "BUILDERSIM_EMAIL_PROVIDER",
                            "smtp" if production else "outbox")),
        #: Absolute origin for links inside emails (verification, reset).
        #: Empty means "use the requesting origin", which is right for
        #: local development; production sets the public HTTPS origin.
        BASE_URL=os.environ.get("BUILDERSIM_BASE_URL", ""),
        #: AI request drafting (2026-10-15): off without a key; never read under TESTING.
        ANTHROPIC_API_KEY=("" if (config or {}).get("TESTING")
                           else os.environ.get("BUILDERSIM_ANTHROPIC_API_KEY", "")),
        ANTHROPIC_MODEL=os.environ.get("BUILDERSIM_ANTHROPIC_MODEL", "claude-haiku-5-5"),
        #: Voice walk-through (2026-10-20): speech to text with faster-whisper (the `voice` extra); on by
        #: default when the package is installed, off with BUILDERSIM_VOICE=0; never used under TESTING.
        VOICE_ENABLED=os.environ.get("BUILDERSIM_VOICE", "1") != "0",
        WHISPER_MODEL=os.environ.get("BUILDERSIM_WHISPER_MODEL", "small"),
        #: Off-server backup download for the owner's automation; off unless set (never read under TESTING).
        OPS_BACKUP_TOKEN=("" if (config or {}).get("TESTING") else os.environ.get("BUILDERSIM_BACKUP_TOKEN", "")),
        SEED_DEMO=not production,
        DEMO_MODE=not production,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=production,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
    )
    if config:
        app.config.update(config)
    # Flask ships SECRET_KEY=None in the default config, so setdefault would
    # never fire; treat empty/None as unset.
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _resolve_secret_key(instance_dir)
    if production:
        import logging
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s"))
        logging.getLogger().setLevel(logging.INFO)
        logging.getLogger().addHandler(handler)
        trusted = os.environ.get("BUILDERSIM_TRUSTED_HOSTS")
        if not trusted:
            raise RuntimeError(
                "Production requires BUILDERSIM_TRUSTED_HOSTS (fail-safe).")
        app.config["TRUSTED_HOSTS"] = [h.strip() for h in trusted.split(",")]
        if app.config["EMAIL_PROVIDER"] == "outbox":
            raise RuntimeError(
                "Production must not use the development outbox provider.")
    else:
        # Temporary LAN demonstration (scripts/manors_demo.py --lan): these only ever
        # narrow access, so they are read in every non-production mode, tests included.
        trusted = os.environ.get("BUILDERSIM_TRUSTED_HOSTS")
        if trusted:
            app.config["TRUSTED_HOSTS"] = [h.strip() for h in trusted.split(",") if h.strip()]
        allow = os.environ.get("BUILDERSIM_DEMO_LAN_ALLOW")
        if allow:
            allowed = frozenset(a.strip() for a in allow.split(",") if a.strip())

            @app.before_request
            def _demo_lan_allowlist():
                from flask import abort
                if request.remote_addr not in allowed:
                    abort(403)

    # --- database ------------------------------------------------------------
    db_path = app.config["DATABASE"]
    db_exists = pathlib.Path(db_path).exists()
    if not app.config.get("SKIP_MIGRATIONS"):
        current = migrate_mod.current_revision(db_path) if db_exists else None
        head = migrate_mod.head_revision(db_path)
        if current != head:
            if db_exists and current is not None:
                backup_database(db_path, label="pre-migration")
            migrate_mod.upgrade_to_head(db_path)

    app.extensions["db_engine"] = make_engine(db_path)
    app.extensions["session_factory"] = make_session_factory(
        app.extensions["db_engine"])
    packs, crosswalk = load_packs_and_crosswalk()
    app.extensions["packs"] = packs
    app.extensions["crosswalk"] = crosswalk
    app.extensions["email_provider"] = _email_provider(app)
    app.logger.info("email provider: %s",
                    app.extensions["email_provider"].name)

    # Settings groups exist from startup so reads never lazily create rows.
    db = app.extensions["session_factory"]()
    try:
        from webapp.services.settings import SEED_DEFAULTS, get_group
        for group in SEED_DEFAULTS:
            get_group(db, group)
        db.commit()
    finally:
        db.close()

    if app.config["SEED_DEMO"]:
        db = app.extensions["session_factory"]()
        try:
            from webapp.services.seed import seed_demo_jobs
            seed_demo_jobs(DbStore(db, packs, crosswalk,
                                   sample_wages=app.config["DEMO_MODE"]))
            db.commit()
        finally:
            db.close()

    # --- request lifecycle ---------------------------------------------------
    @app.before_request
    def _open_session():
        if request.endpoint == "static":
            return None
        g.db = app.extensions["session_factory"]()
        g.store = DbStore(g.db, app.extensions["packs"],
                          app.extensions["crosswalk"],
                          sample_wages=app.config["DEMO_MODE"])
        g.current_user = security.load_current_user(g.db)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            from webapp.services import phone as phone_service
            if request.endpoint in phone_service.MEASURE_ENDPOINTS:
                # Only the two board-measurement routes accept larger photos; every other
                # request keeps the app-wide MAX_CONTENT_LENGTH. Set before the CSRF check
                # below reads the form body.
                request.max_content_length = phone_service.MAX_MEASURE_PHOTO_BYTES + 200_000
            elif request.endpoint == "jobs.walk_unit":
                from webapp.services import transcribe
                request.max_content_length = transcribe.MAX_AUDIO_BYTES + 200_000
            # The device API authenticates by bearer header and carries no
            # cookies, so CSRF does not apply there (see the device auth
            # design spec); every cookie-authenticated mutation stays
            # CSRF-checked.
            if request.blueprint != "device_api":
                security.verify_csrf()
        return None

    @app.teardown_request
    def _close_session(exc):
        db = g.pop("db", None)
        if db is not None:
            try:
                if exc is None:
                    db.commit()
                else:
                    db.rollback()
            finally:
                db.close()

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    # --- blueprints ----------------------------------------------------------
    from webapp.routes import admin as admin_routes
    from webapp.routes import api as api_routes
    from webapp.routes import device_api as device_api_routes
    from webapp.routes import auth as auth_routes
    from webapp.routes import crew, items, jobs, measure, pages, phone
    from webapp.routes import portal as portal_routes
    from webapp.routes import price_intel as price_intel_routes
    from webapp.routes import schedule as schedule_routes

    app.register_blueprint(auth_routes.bp)
    app.register_blueprint(api_routes.bp)
    app.register_blueprint(device_api_routes.bp)
    app.register_blueprint(admin_routes.bp)
    app.register_blueprint(portal_routes.bp)
    app.register_blueprint(price_intel_routes.bp)
    app.register_blueprint(schedule_routes.bp)
    app.register_blueprint(pages.bp)
    app.register_blueprint(jobs.bp)
    app.register_blueprint(measure.bp)
    app.register_blueprint(items.bp)
    app.register_blueprint(phone.bp)
    app.register_blueprint(crew.bp)
    from webapp.routes import ops as ops_routes
    app.register_blueprint(ops_routes.bp)

    @app.get("/favicon.ico")
    def favicon():
        return app.send_static_file("favicon.svg")

    @app.get("/healthz")
    def healthz():
        """Deployment health check: app up, database reachable, schema at
        head. No authentication (it reveals nothing sensitive) so load
        balancers and uptime monitors can use it."""
        from flask import jsonify
        from sqlalchemy import text as _text
        try:
            with app.extensions["db_engine"].connect() as connection:
                connection.execute(_text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        current = migrate_mod.current_revision(app.config["DATABASE"])
        head = migrate_mod.head_revision(app.config["DATABASE"])
        healthy = db_ok and current == head
        # The provider NAME only ("smtp"/"outbox"): lets anyone confirm
        # what the RUNNING process actually uses, without secrets. A stale
        # dev server silently using the outbox is visible in one request.
        return jsonify(status="ok" if healthy else "degraded",
                       database=db_ok,
                       email_provider=app.extensions["email_provider"].name,
                       migrations_current=current == head),             200 if healthy else 503

    def _demo_notice():
        """Demo mode only, and only as true as the data: see services/data_status."""
        if not app.config["DEMO_MODE"] or g.get("db") is None:
            return None
        from webapp.services import data_status
        return data_status.banner(data_status.status(g.db))

    def _company_name() -> str | None:
        """The contractor's business name from Settings, or None while it is still the product default."""
        db = g.get("db")
        if db is None:
            return None
        from webapp.services.settings import SEED_DEFAULTS, get_group
        name = (get_group(db, "business").get("name") or "").strip()
        return name if name and name != SEED_DEFAULTS["business"]["name"] else None

    @app.template_filter("local")
    def _local_time(dt, fmt="%b %d, %I:%M %p"):
        """A stored UTC timestamp shown in the business time zone (2026-10-20)."""
        from webapp.db import to_local
        d = to_local(dt)
        import re
        return re.sub(r"(?<![^\s])0(?=\d)", "", d.strftime(fmt)) if d else ""  # 07:05 PM -> 7:05 PM, Oct 05 -> Oct 5

    @app.template_filter("day")
    def _short_day(d, year=False):
        """A plain date: "Oct 17", with the year when it is not this year (owner review 2026-10-20)."""
        from webapp.db import short_day
        return short_day(d, year=year)

    @app.context_processor
    def _globals() -> dict:
        return {
            "demo_notice": _demo_notice(),
            "uses_samples": lambda view: __import__(
                "webapp.services.data_status", fromlist=["uses_samples"]).uses_samples(view),
            "sample_note": lambda view: __import__(
                "webapp.services.data_status", fromlist=["sample_note"]).sample_note(view),
            "crew_progress": lambda view: __import__(
                "webapp.services.crew", fromlist=["progress"]).progress(g.db, g.store, view.row),
            "price_changes": lambda view: __import__(
                "webapp.services.price_updates", fromlist=["changes"]).changes(g.store, view),
            "market_context": lambda view: __import__(
                "webapp.services.market_index", fromlist=["job_context"]).job_context(g.db, view),
            "store": g.get("store"),
            "company_name": _company_name(),
            "current_user": g.get("current_user"),
            "csrf_token": security.csrf_token,
            "suggest_work": lambda view: __import__(
                "webapp.services.suggest", fromlist=["build"]).build(view, g.store),
            "get_measurement_providers": lambda: [
                info for info, _p in __import__(
                    "webapp.services.measurement",
                    fromlist=["all_providers"]).all_providers(
                        production=app.config["PRODUCTION"])],
        }

    # --- CLI -----------------------------------------------------------------
    from webapp.cli_admin import register_cli
    register_cli(app)

    # Behind a known number of reverse proxies (Render terminates HTTPS: BUILDERSIM_PROXY_HOPS=1), trust
    # X-Forwarded-For/-Proto from exactly that many hops so self-built links (crew and phone QR links) use
    # https. Unset means the headers are ignored and cannot be spoofed.
    hops = os.environ.get("BUILDERSIM_PROXY_HOPS", "").strip()
    if hops:
        from werkzeug.middleware.proxy_fix import ProxyFix
        n = int(hops)
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n)
    return app
