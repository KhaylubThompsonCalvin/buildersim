"""Real transactional email readiness: resend verification, honest
delivery-failure UX, header-injection refusal, sender identity, link
origins, the owner CLI commands, and .env loading. Everything runs on
the development/fake providers; pytest never sends internet mail."""
from __future__ import annotations

import re

import pytest

from tests.conftest import ADMIN_EMAIL, CSRF, login, make_end_user, seed_csrf
from webapp import create_app, security
from webapp.models import AuthToken, EmailEvent, User
from webapp.services.emailer import FailingProvider, OutboxProvider, SmtpProvider

EMAIL = "resend-me@customer.test"
PASSWORD = "resend-pass-123456"


def _db(app):
    return app.extensions["session_factory"]()


def _signup(client, email=EMAIL, password=PASSWORD):
    form = seed_csrf(client)
    return client.post("/auth/signup", data={
        "email": email, "password": password, "confirm": password, **form})


def _resend(client, email=EMAIL):
    form = seed_csrf(client)
    return client.post("/auth/resend", data={"email": email, **form})


def _verify_links(app) -> list[str]:
    db = _db(app)
    try:
        events = (db.query(EmailEvent).filter_by(template="verification")
                  .order_by(EmailEvent.id).all())
        matches = (re.search(r"/auth/verify/[A-Za-z0-9_\-]+", e.body)
                   for e in events)
        # real-provider audit records are token-redacted; only outbox
        # bodies carry working links
        return [m.group(0) for m in matches if m]
    finally:
        db.close()


# --- resend verification -----------------------------------------------------

def test_resend_issues_fresh_link_and_newest_wins(app, client):
    _signup(client)
    response = _resend(client)
    assert response.status_code == 200
    links = _verify_links(app)
    assert len(links) == 2 and links[0] != links[1]
    assert client.get(links[0]).status_code == 400  # revoked by resend
    assert client.get(links[1]).status_code == 200  # newest wins
    assert login(client, email=EMAIL, password=PASSWORD).status_code == 302


def test_resend_stays_generic_for_everyone_else(app, admin_client, client):
    make_end_user(app, email="active@x.test")
    admin_client.post("/admin/users/invite",
                      data={"email": "invited@x.test", "_csrf": CSRF})
    for email in (ADMIN_EMAIL, "active@x.test", "invited@x.test",
                  "ghost@nowhere.test"):
        response = _resend(client, email=email)
        assert response.status_code == 200
        assert "Check your email" in response.get_data(as_text=True)
    db = _db(app)
    try:
        assert db.query(AuthToken).filter_by(purpose="verify").count() == 0
    finally:
        db.close()


def test_resend_is_rate_limited(app, client, monkeypatch):
    monkeypatch.setattr(security, "_ip_window", {})
    for i in range(security._IP_LIMIT):
        _resend(client, email=f"any{i}@x.test")
    assert _resend(client).status_code == 429


# --- honest delivery failure -------------------------------------------------

def test_signup_reports_send_failure_honestly_and_recovers(app, client):
    app.extensions["email_provider"] = FailingProvider()
    response = _signup(client)
    html = response.get_data(as_text=True)
    assert "couldn't send the verification email" in html
    assert "has not been activated" in html
    # no provider internals leak to the user
    assert "smtp" not in html.lower() and "traceback" not in html.lower()
    db = _db(app)
    try:
        user = db.query(User).filter_by(email=EMAIL).one()
        assert user.status == "invited"  # account intact, still pending
        event = db.query(EmailEvent).order_by(EmailEvent.id.desc()).first()
        assert event.status == "failed" and event.provider_error
    finally:
        db.close()
    # provider comes back: resend succeeds and the account activates
    app.extensions["email_provider"] = OutboxProvider()
    _resend(client)
    assert client.get(_verify_links(app)[-1]).status_code == 200
    assert login(client, email=EMAIL, password=PASSWORD).status_code == 302


def test_resend_failure_stays_generic(app, client):
    _signup(client)
    app.extensions["email_provider"] = FailingProvider()
    response = _resend(client)
    # a resend response must never confirm the account is pending
    assert response.status_code == 200
    assert "Check your email" in response.get_data(as_text=True)
    app.extensions["email_provider"] = OutboxProvider()


# --- injection and identity --------------------------------------------------

def test_header_injection_emails_are_rejected(app, client):
    for evil in ("a@b.test\r\nbcc:steal@evil.test",
                 "a@b.test\nX-Injected: 1", "a b@c.test", "a@b@c.test"):
        response = _signup(client, email=evil)
        assert response.status_code == 400, evil
    db = _db(app)
    try:
        assert db.query(User).count() == 1  # only the admin fixture
    finally:
        db.close()


def test_smtp_provider_formats_sender_name_and_refuses_bad_envelope():
    provider = SmtpProvider(
        host="smtp.example", port=587, username="u", password="p",
        sender="accounts@manors.example", sender_name="Manors.ai")
    msg = provider.build_message("to@x.test", "Hello", "Body")
    # the dot in the display name gets RFC-correct quoting
    assert msg["From"] == '"Manors.ai" <accounts@manors.example>'
    status, error = provider.send("bad\r\nrcpt@x.test", "s", "b")
    assert status == "failed" and "envelope" in error


def test_email_links_use_configured_base_url(db_path):
    app = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "DEMO_MODE": True, "SECRET_KEY": "t",
        "TESTING": True, "BASE_URL": "https://app.manors.example"})
    try:
        client = app.test_client()
        with client.session_transaction() as session:
            session["_csrf"] = CSRF
        client.post("/auth/signup", data={
            "email": EMAIL, "password": PASSWORD, "confirm": PASSWORD,
            "_csrf": CSRF})
        db = app.extensions["session_factory"]()
        try:
            event = db.query(EmailEvent).order_by(
                EmailEvent.id.desc()).first()
            assert ("https://app.manors.example/auth/verify/"
                    in event.body)
            assert "127.0.0.1" not in event.body
        finally:
            db.close()
    finally:
        app.extensions["db_engine"].dispose()


def test_real_provider_audit_records_redact_token_links(app, client):
    """The dev outbox is the mailbox, so it keeps links; any REAL provider's
    stored audit record must not let a database read mint a link."""
    app.extensions["email_provider"] = FailingProvider()  # name != outbox
    _signup(client)
    db = _db(app)
    try:
        event = db.query(EmailEvent).order_by(EmailEvent.id.desc()).first()
        assert "/auth/verify/[redacted]" in event.body
        assert not re.search(r"/auth/verify/[A-Za-z0-9_\-]{20,}", event.body)
    finally:
        db.close()
    app.extensions["email_provider"] = OutboxProvider()


# --- owner CLI commands ------------------------------------------------------

def test_email_test_command_reports_outbox_honestly(app):
    result = app.test_cli_runner().invoke(
        args=["email-test", "--to", "owner@example.local"])
    assert result.exit_code == 0, result.output
    assert "DEVELOPMENT OUTBOX ONLY" in result.output


def test_email_test_command_reports_failure_honestly(app, monkeypatch):
    app.extensions["email_provider"] = FailingProvider()
    result = app.test_cli_runner().invoke(
        args=["email-test", "--to", "owner@example.local"])
    assert result.exit_code == 1
    assert "send failed" in result.output


def test_email_test_command_rejects_bad_address(app):
    result = app.test_cli_runner().invoke(
        args=["email-test", "--to", "not-an-email"])
    assert result.exit_code != 0
    assert "valid email" in result.output


def test_email_status_never_prints_secret_values(app, monkeypatch):
    monkeypatch.setenv("BUILDERSIM_SMTP_PASSWORD", "super-secret-value")
    monkeypatch.setenv("BUILDERSIM_SMTP_HOST", "smtp.example")
    app.extensions["email_provider"] = SmtpProvider(
        host="smtp.example", port=587, username="u",
        password="super-secret-value", sender="a@b.test")
    result = app.test_cli_runner().invoke(args=["email-status"])
    assert result.exit_code == 0
    assert "super-secret-value" not in result.output
    assert "BUILDERSIM_BASE_URL" in result.output
    assert "BUILDERSIM_SMTP_PASSWORD: set" in result.output
    assert "TLS: enabled" in result.output


# --- .env loading ------------------------------------------------------------

def test_dotenv_loads_without_overriding_environment(tmp_path, monkeypatch):
    import webapp as webapp_module
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n"
        "BUILDERSIM_TEST_FRESH=from-dotenv\n"
        "BUILDERSIM_TEST_TAKEN='quoted-value'\n",
        encoding="utf-8")
    monkeypatch.setattr(webapp_module, "REPO_ROOT", tmp_path)
    monkeypatch.delenv("BUILDERSIM_TEST_FRESH", raising=False)
    monkeypatch.setenv("BUILDERSIM_TEST_TAKEN", "from-environment")
    webapp_module._load_dotenv()
    import os
    assert os.environ["BUILDERSIM_TEST_FRESH"] == "from-dotenv"
    assert os.environ["BUILDERSIM_TEST_TAKEN"] == "from-environment"
    monkeypatch.delenv("BUILDERSIM_TEST_FRESH", raising=False)
