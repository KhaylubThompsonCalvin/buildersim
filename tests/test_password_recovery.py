"""Account recovery completion: admins use the same public Forgot
password flow as end users, resets change authentication material only,
a security notice follows every successful web reset, and the request
endpoint is rate limited without leaking account existence."""
from __future__ import annotations

import re

import pytest

from tests.conftest import (
    ADMIN_EMAIL, ADMIN_PASSWORD, CSRF, login, make_end_user, seed_csrf,
)
from webapp import security
from webapp.models import EmailEvent, Job, User

NEW_PASSWORD = "brand-new-pass-77"


def _db(app):
    return app.extensions["session_factory"]()


def _request_reset(client, email):
    form = seed_csrf(client)
    return client.post("/auth/forgot", data={"email": email, **form})


def _reset_link(app) -> str:
    db = _db(app)
    try:
        event = (db.query(EmailEvent).filter_by(template="password_reset")
                 .order_by(EmailEvent.id.desc()).first())
        assert event is not None
        return re.search(r"/auth/reset/[A-Za-z0-9_\-]+", event.body).group(0)
    finally:
        db.close()


def _complete_reset(client, link, password=NEW_PASSWORD):
    form = seed_csrf(client)
    return client.post(link, data={
        "password": password, "confirm": password, **form})


# --- the admin uses the normal public flow -----------------------------------

def test_admin_recovers_through_the_public_forgot_flow(app, client):
    response = _request_reset(client, ADMIN_EMAIL)
    assert response.status_code == 200
    link = _reset_link(app)
    done = _complete_reset(client, link)
    assert done.status_code == 200
    assert "did not work" not in done.get_data(as_text=True)
    # reset never logs anyone in; normal login is required afterward
    assert client.get("/admin/").status_code == 302
    # old password dead, new password works, role and dashboard intact
    assert login(client, password=ADMIN_PASSWORD).status_code == 401
    seed_csrf(client)
    assert login(client, password=NEW_PASSWORD).status_code == 302
    assert client.get("/admin/").status_code == 200
    db = _db(app)
    try:
        user = db.query(User).filter_by(email=ADMIN_EMAIL).one()
        assert user.role == "admin"
    finally:
        db.close()


def test_reset_changes_authentication_material_only(app, client):
    uid, email, password = make_end_user(app)
    db = _db(app)
    try:
        db.add(Job(public_id="reset-own", name="Reset owner job",
                   site_zip="97201", owner_user_id=uid))
        db.commit()
        before = db.get(User, uid)
        snapshot = (before.email, before.role, before.status,
                    before.verified_at, before.public_id)
    finally:
        db.close()
    _request_reset(client, email)
    _complete_reset(client, _reset_link(app))
    db = _db(app)
    try:
        after = db.get(User, uid)
        assert (after.email, after.role, after.status,
                after.verified_at, after.public_id) == snapshot
        job = db.query(Job).filter_by(public_id="reset-own").one()
        assert job.owner_user_id == uid  # ownership untouched
    finally:
        db.close()


# --- session invalidation across browsers ------------------------------------

def test_other_browser_session_dies_when_password_resets(app):
    _uid, email, password = make_end_user(app)
    browser_a = app.test_client()
    assert login(browser_a, email=email, password=password).status_code == 302
    assert browser_a.get("/portal/").status_code == 200
    browser_b = app.test_client()
    _request_reset(browser_b, email)
    _complete_reset(browser_b, _reset_link(app))
    # browser A's cookie now carries a stale session epoch
    assert browser_a.get("/portal/").status_code == 302


# --- the security notice ------------------------------------------------------

def test_password_change_sends_a_notice_without_the_password(app, client):
    _request_reset(client, ADMIN_EMAIL)
    _complete_reset(client, _reset_link(app))
    db = _db(app)
    try:
        notice = (db.query(EmailEvent).filter_by(template="password_changed")
                  .order_by(EmailEvent.id.desc()).first())
        assert notice is not None
        assert notice.to_email == ADMIN_EMAIL
        assert NEW_PASSWORD not in notice.body
        assert "was just changed" in notice.body
    finally:
        db.close()


def test_failed_reset_sends_no_notice(app, client):
    _request_reset(client, ADMIN_EMAIL)
    link = _reset_link(app)
    _complete_reset(client, link)          # consumes the token
    _complete_reset(client, link)          # replay fails
    db = _db(app)
    try:
        count = (db.query(EmailEvent)
                 .filter_by(template="password_changed").count())
        assert count == 1  # only the genuine change notified
    finally:
        db.close()


# --- enumeration and rate limiting -------------------------------------------

def test_forgot_response_is_identical_for_admin_pending_and_unknown(
        app, admin_client, client):
    admin_client.post("/admin/users/invite",
                      data={"email": "pending@x.test", "_csrf": CSRF})
    pages = {}
    for label, email in (("admin", ADMIN_EMAIL),
                         ("pending", "pending@x.test"),
                         ("unknown", "ghost@nowhere.test")):
        response = _request_reset(client, email)
        assert response.status_code == 200
        pages[label] = response.get_data(as_text=True)
    assert pages["admin"] == pages["pending"] == pages["unknown"]
    for html in pages.values():
        assert "admin" not in html.lower().replace("administrator", "")


def test_forgot_is_rate_limited(app, client, monkeypatch):
    monkeypatch.setattr(security, "_ip_window", {})
    for i in range(security._IP_LIMIT):
        _request_reset(client, f"anyone{i}@x.test")
    response = _request_reset(client, "ghost@nowhere.test")
    assert response.status_code == 429
    assert "Too many attempts" in response.get_data(as_text=True)


def test_reset_request_never_locks_the_account(app, client, monkeypatch):
    """OWASP: reset requests must not become a denial of service."""
    monkeypatch.setattr(security, "_ip_window", {})
    for _ in range(3):
        _request_reset(client, ADMIN_EMAIL)
    assert login(client).status_code == 302
