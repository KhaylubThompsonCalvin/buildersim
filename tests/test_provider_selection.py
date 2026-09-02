"""One provider-selection rule for every consumer.

Born from a real incident: a stale dev-server process silently used the
development outbox for signup verification while fresh CLI processes
used real SMTP under the same .env. These tests pin the rule (web
requests and CLI share the factory's choice), make the active provider
observable at /healthz, and prove environment variables can never
smuggle the real SMTP provider into a TESTING app. No test here touches
the network: SmtpProvider.send is always replaced."""
from __future__ import annotations

import pytest

from tests.conftest import CSRF, seed_csrf
from webapp import create_app
from webapp.models import EmailEvent
from webapp.services.emailer import SmtpProvider

SMTP_ENV = {
    "BUILDERSIM_SMTP_HOST": "smtp.example",
    "BUILDERSIM_SMTP_SENDER": "accounts@manors.example",
}


def _smtp_app(db_path, monkeypatch, record):
    """A TESTING app that explicitly opts into the smtp provider, with
    the network call replaced by a recorder."""
    for key, value in SMTP_ENV.items():
        monkeypatch.setenv(key, value)

    def fake_send(self, to, subject, body):
        record.append((to, subject))
        return "sent", None

    monkeypatch.setattr(SmtpProvider, "send", fake_send)
    app = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "DEMO_MODE": True, "SECRET_KEY": "t",
        "TESTING": True, "EMAIL_PROVIDER": "smtp"})
    return app


def test_web_signup_under_smtp_config_uses_smtp_provider(db_path,
                                                         monkeypatch):
    sent = []
    app = _smtp_app(db_path, monkeypatch, sent)
    try:
        assert app.extensions["email_provider"].name == "smtp"
        client = app.test_client()
        with client.session_transaction() as session:
            session["_csrf"] = CSRF
        client.post("/auth/signup", data={
            "email": "smtp-path@x.test", "password": "signup-pass-123",
            "confirm": "signup-pass-123", "_csrf": CSRF})
        assert sent and sent[0][0] == "smtp-path@x.test"
        db = app.extensions["session_factory"]()
        try:
            event = db.query(EmailEvent).order_by(
                EmailEvent.id.desc()).first()
            assert event.provider == "smtp"
            assert event.status == "sent"
        finally:
            db.close()
    finally:
        app.extensions["db_engine"].dispose()


def test_web_password_reset_under_smtp_config_uses_smtp_provider(
        db_path, monkeypatch):
    sent = []
    app = _smtp_app(db_path, monkeypatch, sent)
    try:
        client = app.test_client()
        with client.session_transaction() as session:
            session["_csrf"] = CSRF
        from tests.conftest import ADMIN_EMAIL
        client.post("/auth/forgot", data={"email": ADMIN_EMAIL,
                                          "_csrf": CSRF})
        assert sent and sent[0][0] == ADMIN_EMAIL
        db = app.extensions["session_factory"]()
        try:
            event = (db.query(EmailEvent)
                     .filter_by(template="password_reset")
                     .order_by(EmailEvent.id.desc()).first())
            assert event is not None and event.provider == "smtp"
        finally:
            db.close()
    finally:
        app.extensions["db_engine"].dispose()


def test_explicit_outbox_config_still_uses_outbox(app):
    # the standard test app: no EMAIL_PROVIDER passed, TESTING pins outbox
    assert app.extensions["email_provider"].name == "outbox"


def test_environment_cannot_smuggle_smtp_into_a_testing_app(db_path,
                                                            monkeypatch):
    """The incident's inverse: even with the real-provider toggle exported
    in the shell, a TESTING app must stay on the outbox so pytest can
    never send real mail."""
    monkeypatch.setenv("BUILDERSIM_EMAIL_PROVIDER", "smtp")
    for key, value in SMTP_ENV.items():
        monkeypatch.setenv(key, value)
    app = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "DEMO_MODE": True, "SECRET_KEY": "t",
        "TESTING": True})
    try:
        assert app.extensions["email_provider"].name == "outbox"
    finally:
        app.extensions["db_engine"].dispose()


def test_non_testing_factory_honors_smtp_env(db_path, monkeypatch,
                                             tmp_path):
    """The flask-run path: a NON-testing app under smtp env selects the
    SmtpProvider. REPO_ROOT is pointed at an empty directory so the
    owner's real .env is never read, and nothing is sent."""
    import webapp as webapp_module
    monkeypatch.setattr(webapp_module, "REPO_ROOT", tmp_path)
    monkeypatch.setenv("BUILDERSIM_EMAIL_PROVIDER", "smtp")
    for key, value in SMTP_ENV.items():
        monkeypatch.setenv(key, value)
    app = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "DEMO_MODE": True, "SECRET_KEY": "t"})
    try:
        assert app.extensions["email_provider"].name == "smtp"
    finally:
        app.extensions["db_engine"].dispose()


def test_smtp_without_required_settings_fails_loudly(db_path, monkeypatch,
                                                     tmp_path):
    import webapp as webapp_module
    monkeypatch.setattr(webapp_module, "REPO_ROOT", tmp_path)
    monkeypatch.setenv("BUILDERSIM_EMAIL_PROVIDER", "smtp")
    monkeypatch.delenv("BUILDERSIM_SMTP_HOST", raising=False)
    monkeypatch.delenv("BUILDERSIM_SMTP_SENDER", raising=False)
    with pytest.raises(RuntimeError, match="email-status"):
        create_app({
            "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
            "SEED_DEMO": False, "DEMO_MODE": True, "SECRET_KEY": "t"})


def test_healthz_reports_the_active_provider_without_secrets(app):
    payload = app.test_client().get("/healthz").get_json()
    assert payload["email_provider"] == "outbox"
    text = str(payload)
    assert "smtp.example" not in text and "@" not in text
    assert "BUILDERSIM" not in text


def test_healthz_shows_smtp_when_smtp_is_active(db_path, monkeypatch):
    sent = []
    app = _smtp_app(db_path, monkeypatch, sent)
    try:
        payload = app.test_client().get("/healthz").get_json()
        assert payload["email_provider"] == "smtp"
        # names only, never configuration values
        assert "smtp.example" not in str(payload)
    finally:
        app.extensions["db_engine"].dispose()
