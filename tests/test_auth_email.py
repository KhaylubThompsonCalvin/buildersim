"""Authentication, invitation, email verification, and password reset."""
from __future__ import annotations

import re
from datetime import timedelta

import pytest

from tests.conftest import (
    ADMIN_EMAIL, ADMIN_PASSWORD, CSRF, login, make_end_user, seed_csrf,
)
from webapp import security
from webapp.db import utcnow
from webapp.models import AuthToken, EmailEvent, Message, User
from webapp.services import users as user_service
from webapp.services.emailer import FailingProvider, OutboxProvider


def _db(app):
    return app.extensions["session_factory"]()


def _link_token(db, template: str) -> str:
    event = (db.query(EmailEvent).filter_by(template=template)
             .order_by(EmailEvent.id.desc()).first())
    assert event is not None
    match = re.search(r"/auth/(?:accept|reset)/([A-Za-z0-9_\-]+)", event.body)
    assert match, event.body
    return match.group(1)


# --- login basics ------------------------------------------------------------

def test_admin_login_success_and_logout(client):
    response = login(client)
    assert response.status_code == 302
    assert client.get("/admin/").status_code == 200
    seed_csrf(client)
    client.post("/auth/logout", data={"_csrf": CSRF})
    assert client.get("/admin/").status_code == 302


def test_wrong_password_is_generic_401(client):
    response = login(client, password="wrong-password-xx")
    assert response.status_code == 401
    html = response.get_data(as_text=True)
    assert "did not work" in html
    assert "exist" not in html.lower()


def test_unknown_email_gets_the_same_generic_message(client):
    known = login(client, password="wrong-password-xx").get_data(as_text=True)
    client2_response = login(client, email="ghost@nowhere.test",
                             password="whatever-123")
    assert client2_response.status_code == 401
    assert "did not work" in client2_response.get_data(as_text=True)
    assert "did not work" in known


def test_lockout_after_repeated_failures(app, client):
    for _ in range(security.MAX_FAILED_LOGINS):
        login(client, password="wrong-password-xx")
    # correct password now also fails while locked
    response = login(client)
    assert response.status_code == 401
    db = _db(app)
    user = db.query(User).filter_by(email=ADMIN_EMAIL).one()
    assert user.locked_until is not None
    db.close()


def test_disabled_user_cannot_log_in(app):
    user_id, email, password = make_end_user(app)
    db = _db(app)
    user_service.disable_user(db, db.get(User, user_id))
    db.commit()
    db.close()
    c = app.test_client()
    assert login(c, email=email, password=password).status_code == 401


def test_session_survives_but_dies_on_epoch_bump(app):
    user_id, email, password = make_end_user(app)
    c = app.test_client()
    assert login(c, email=email, password=password).status_code == 302
    assert c.get("/portal/").status_code == 200
    db = _db(app)
    db.get(User, user_id).session_epoch += 1
    db.commit()
    db.close()
    assert c.get("/portal/").status_code == 302  # invalidated


# --- invitation / verification -----------------------------------------------

def test_full_invitation_flow(app, admin_client):
    response = admin_client.post("/admin/users/invite", data={
        "email": "New.Customer@Example.com", "role": "end_user",
        "_csrf": CSRF})
    assert response.status_code == 302

    db = _db(app)
    user = db.query(User).filter_by(email="new.customer@example.com").one()
    assert user.status == "invited"
    assert user.password_hash is None
    token = _link_token(db, "invitation")
    stored = db.query(AuthToken).filter_by(user_id=user.id).all()
    assert all(t.token_hash != token for t in stored), \
        "raw token must never be stored"
    db.close()

    c = app.test_client()
    assert c.get(f"/auth/accept/{token}").status_code == 200
    form = seed_csrf(c)
    response = c.post(f"/auth/accept/{token}", data={
        "password": "brand-new-pass-1", "confirm": "brand-new-pass-1", **form})
    assert response.status_code == 302

    db = _db(app)
    user = db.query(User).filter_by(email="new.customer@example.com").one()
    assert user.status == "active"
    assert user.verified_at is not None
    assert user.password_hash.startswith("$argon2id$")
    db.close()

    # token is single-use
    c2 = app.test_client()
    assert c2.get(f"/auth/accept/{token}").status_code == 400

    # and the new credentials log in
    c3 = app.test_client()
    assert login(c3, email="new.customer@example.com",
                 password="brand-new-pass-1").status_code == 302
    assert c3.get("/portal/").status_code == 200


def test_expired_token_is_rejected(app, admin_client):
    admin_client.post("/admin/users/invite", data={
        "email": "late@example.com", "role": "end_user", "_csrf": CSRF})
    db = _db(app)
    token_row = (db.query(AuthToken).join(User)
                 .filter(User.email == "late@example.com").one())
    token_row.expires_at = utcnow() - timedelta(hours=1)
    raw = _link_token(db, "invitation")
    db.commit()
    db.close()
    assert app.test_client().get(f"/auth/accept/{raw}").status_code == 400


def test_resend_revokes_prior_link(app, admin_client):
    admin_client.post("/admin/users/invite", data={
        "email": "resend@example.com", "role": "end_user", "_csrf": CSRF})
    db = _db(app)
    first = _link_token(db, "invitation")
    user = db.query(User).filter_by(email="resend@example.com").one()
    public_id = user.public_id
    db.close()
    admin_client.post(f"/admin/users/{public_id}/resend", data={"_csrf": CSRF})
    db = _db(app)
    second = _link_token(db, "invitation")
    db.close()
    assert first != second
    c = app.test_client()
    assert c.get(f"/auth/accept/{first}").status_code == 400   # revoked
    assert c.get(f"/auth/accept/{second}").status_code == 200  # newest works


def test_revoked_invitation_disables_the_link(app, admin_client):
    admin_client.post("/admin/users/invite", data={
        "email": "revoke@example.com", "role": "end_user", "_csrf": CSRF})
    db = _db(app)
    raw = _link_token(db, "invitation")
    public_id = db.query(User).filter_by(
        email="revoke@example.com").one().public_id
    db.close()
    admin_client.post(f"/admin/users/{public_id}/revoke", data={"_csrf": CSRF})
    assert app.test_client().get(f"/auth/accept/{raw}").status_code == 400


def test_wrong_purpose_token_is_rejected(app, admin_client):
    """An invite token must not work on the reset endpoint."""
    admin_client.post("/admin/users/invite", data={
        "email": "purpose@example.com", "role": "end_user", "_csrf": CSRF})
    db = _db(app)
    raw = _link_token(db, "invitation")
    db.close()
    assert app.test_client().get(f"/auth/reset/{raw}").status_code == 400


# --- password reset ----------------------------------------------------------

def test_password_reset_flow_invalidates_sessions(app):
    user_id, email, password = make_end_user(app)
    logged_in = app.test_client()
    assert login(logged_in, email=email, password=password).status_code == 302

    c = app.test_client()
    form = seed_csrf(c)
    response = c.post("/auth/forgot", data={"email": email, **form})
    assert response.status_code == 200
    db = _db(app)
    raw = _link_token(db, "password_reset")
    db.close()

    form = seed_csrf(c)
    response = c.post(f"/auth/reset/{raw}", data={
        "password": "reset-password-1", "confirm": "reset-password-1", **form})
    assert response.status_code == 200

    # old session is dead, old password dead, new password works
    assert logged_in.get("/portal/").status_code == 302
    c2 = app.test_client()
    assert login(c2, email=email, password=password).status_code == 401
    assert login(c2, email=email, password="reset-password-1").status_code == 302
    # reset token is single-use
    assert app.test_client().get(f"/auth/reset/{raw}").status_code == 400


def test_forgot_never_reveals_account_existence(app, client):
    form = seed_csrf(client)
    real = client.post("/auth/forgot",
                       data={"email": ADMIN_EMAIL, **form}).get_data(as_text=True)
    form = seed_csrf(client)
    fake = client.post("/auth/forgot",
                       data={"email": "ghost@nowhere.test", **form}
                       ).get_data(as_text=True)
    assert real == fake


# --- email provider honesty --------------------------------------------------

def test_outbox_provider_records_sent(app, admin_client):
    admin_client.post("/admin/users/invite", data={
        "email": "outbox@example.com", "role": "end_user", "_csrf": CSRF})
    db = _db(app)
    event = db.query(EmailEvent).order_by(EmailEvent.id.desc()).first()
    assert event.status == "sent"
    assert event.provider == "outbox"
    assert event.sent_at is not None
    db.close()


def test_failing_provider_records_failure_honestly(app):
    db = _db(app)
    admin = db.query(User).filter_by(email=ADMIN_EMAIL).one()
    user_service.invite_user(
        db, FailingProvider(), email="fail@example.com", role="end_user",
        invited_by=admin, base_url="http://test")
    db.commit()
    event = db.query(EmailEvent).order_by(EmailEvent.id.desc()).first()
    assert event.status == "failed"
    assert event.sent_at is None
    assert "rejected" in event.provider_error
    db.close()


def test_admin_message_creates_audit_record_and_email(app, admin_client):
    user_id, email, _ = make_end_user(app, email="msg@test.local")
    db = _db(app)
    public_id = db.get(User, user_id).public_id
    db.close()
    response = admin_client.post(f"/admin/users/{public_id}/message", data={
        "subject": "Your proposal is ready",
        "body": "Please review it in your portal.",
        "kind": "proposal_available", "_csrf": CSRF})
    assert response.status_code == 302
    db = _db(app)
    message = db.query(Message).filter_by(user_id=user_id).one()
    assert message.kind == "proposal_available"
    event = db.query(EmailEvent).filter_by(message_id=message.id).one()
    assert event.to_email == "msg@test.local"
    assert event.status == "sent"
    db.close()


def test_outbox_page_is_dev_only(app, admin_client):
    assert admin_client.get("/admin/outbox").status_code == 200
    app.config["PRODUCTION"] = True
    try:
        assert admin_client.get("/admin/outbox").status_code == 404
    finally:
        app.config["PRODUCTION"] = False


# --- security hardening proofs ----------------------------------------------

def test_safe_next_blocks_open_redirects():
    assert security.safe_next("/jobs/kitchen-smith") == "/jobs/kitchen-smith"
    for evil in ("https://evil.example/", "//evil.example",
                 "http://evil.example", "/\evil.example",
                 "javascript:alert(1)", ""):
        assert security.safe_next(evil) is None, evil


def test_production_boot_fails_safe(monkeypatch, db_path):
    from webapp import create_app
    monkeypatch.setenv("BUILDERSIM_ENV", "production")
    monkeypatch.delenv("BUILDERSIM_TRUSTED_HOSTS", raising=False)
    with pytest.raises(RuntimeError, match="TRUSTED_HOSTS"):
        create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
                    "SEED_DEMO": False, "SECRET_KEY": "x"})
    monkeypatch.setenv("BUILDERSIM_TRUSTED_HOSTS", "example.com")
    monkeypatch.setenv("BUILDERSIM_EMAIL_PROVIDER", "outbox")
    with pytest.raises(RuntimeError, match="outbox"):
        create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
                    "SEED_DEMO": False, "SECRET_KEY": "x"})
