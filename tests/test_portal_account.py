"""END-USER Account area: navigation, profile, and safe self-service
account deletion (deactivate + anonymize, never a cascade)."""
from __future__ import annotations

import re

import pytest

from tests.conftest import (
    ADMIN_EMAIL, ADMIN_PASSWORD, CSRF, login, make_end_user, seed_csrf,
)
from webapp import security
from webapp.models import AuthToken, EmailEvent, Job, Message, User

PASSWORD = "customer-pass-123"


def _db(app):
    return app.extensions["session_factory"]()


def _customer(app, client):
    uid, email, password = make_end_user(app)
    assert login(client, email=email, password=password).status_code == 302
    seed_csrf(client)
    return uid, email, password


def _delete(client, password=PASSWORD, confirm="yes", **extra):
    data = {"password": password, "_csrf": CSRF, **extra}
    if confirm is not None:
        data["confirm_delete"] = confirm
    return client.post("/portal/account/delete", data=data)


# --- navigation and access ---------------------------------------------------

def test_end_user_nav_shows_the_three_tabs(app, client):
    _customer(app, client)
    html = client.get("/portal/").get_data(as_text=True)
    for label in ("My jobs", "Messages", "Account"):
        assert label in html
    # no internal concepts leak into the customer shell (CSS attribute
    # values like style margins are not UI copy, so match visible labels)
    for forbidden in ("Price book", ">Admin<", "burden", "Target margin",
                      "overhead"):
        assert forbidden not in html


def test_admin_gets_no_account_area_and_no_self_delete(app, admin_client):
    assert admin_client.get("/portal/account").status_code == 403
    assert admin_client.get("/portal/account/privacy").status_code == 403
    response = admin_client.post("/portal/account/delete", data={
        "password": ADMIN_PASSWORD, "confirm_delete": "yes", "_csrf": CSRF})
    assert response.status_code == 403
    html = admin_client.get("/admin/").get_data(as_text=True)
    assert "Delete account" not in html


def test_account_page_shows_only_own_information(app, client):
    _uid, email, _pw = _customer(app, client)
    html = client.get("/portal/account").get_data(as_text=True)
    assert email in html
    assert ADMIN_EMAIL not in html
    assert "Profile" in html and "Security" in html
    assert "Data &amp; Privacy" in html
    # password management routes through the existing reset flow
    assert "/auth/forgot" in html


def test_privacy_page_has_a_danger_zone(app, client):
    _customer(app, client)
    html = client.get("/portal/account/privacy").get_data(as_text=True)
    assert "Danger Zone" in html
    assert "Delete account" in html
    assert "permanent" in html


def test_unauthenticated_users_reach_nothing(client):
    assert client.get("/portal/account").status_code == 302
    assert client.get("/portal/account/privacy").status_code == 302
    seed_csrf(client)
    assert _delete(client).status_code == 302


# --- deletion guards ---------------------------------------------------------

def test_delete_requires_csrf(app, client):
    _uid, email, password = _customer(app, client)
    response = client.post("/portal/account/delete", data={
        "password": password, "confirm_delete": "yes"})
    assert response.status_code == 400
    seed_csrf(client)
    assert login(client, email=email, password=password).status_code == 302


def test_wrong_password_fails_and_changes_nothing(app, client):
    uid, email, _pw = _customer(app, client)
    response = _delete(client, password="wrong-password-x")
    assert response.status_code == 400
    assert "not correct" in response.get_data(as_text=True)
    db = _db(app)
    try:
        user = db.get(User, uid)
        assert user.status == "active" and user.email == email
    finally:
        db.close()


def test_missing_confirmation_fails(app, client):
    _customer(app, client)
    response = _delete(client, confirm=None)
    assert response.status_code == 400
    assert "confirmation" in response.get_data(as_text=True)


def test_cannot_target_another_account(app, client):
    other_uid, other_email, _ = make_end_user(app, email="victim@x.test",
                                              password="victim-pass-123")
    uid, email, password = _customer(app, client)
    # injected identifiers are ignored: only g.current_user is deletable
    _delete(client, user_id=other_uid, email=other_email,
            public_id="forged", target=other_email)
    db = _db(app)
    try:
        victim = db.get(User, other_uid)
        assert victim.status == "active" and victim.email == "victim@x.test"
        me = db.get(User, uid)
        assert me.status == "disabled"  # only the requester was deleted
    finally:
        db.close()


# --- the successful deletion -------------------------------------------------

def test_full_deletion_flow(app, client):
    uid, email, password = _customer(app, client)
    # give the account business context that MUST survive
    db = _db(app)
    try:
        db.add(Job(public_id="keep-job", name="Kept job", site_zip="97201",
                   owner_user_id=uid))
        db.add(Message(user_id=uid, kind="custom", subject="Kept message",
                       body="audit trail"))
        db.commit()
    finally:
        db.close()
    # a live reset token that must die with the account
    with client.application.test_request_context():
        db = _db(app)
        try:
            raw_reset = security.issue_token(db, db.get(User, uid), "reset")
            db.commit()
        finally:
            db.close()

    response = _delete(client, password=password)
    assert response.status_code == 200
    assert "Account deleted" in response.get_data(as_text=True)

    # session revoked: the very next portal request is unauthenticated
    assert client.get("/portal/").status_code == 302
    # login with the old credentials fails, generically
    login_response = login(client, email=email, password=password)
    assert login_response.status_code == 401
    assert "did not work" in login_response.get_data(as_text=True)

    db = _db(app)
    try:
        user = db.get(User, uid)
        # identity anonymized and closed
        assert user.status == "disabled"
        assert user.password_hash is None
        assert user.email == f"deleted-{user.public_id}@account.invalid"
        assert email not in user.email
        # tokens revoked
        live = [t for t in db.query(AuthToken).filter_by(user_id=uid)
                if t.consumed_at is None and t.revoked_at is None]
        assert live == []
        assert security.consume_token(db, raw_reset, "reset") is None
        # business records retained and still linked
        job = db.query(Job).filter_by(public_id="keep-job").one()
        assert job.owner_user_id == uid
        message = db.query(Message).filter_by(subject="Kept message").one()
        assert message.user_id == uid
        # confirmation email went to the REAL address through the provider
        event = (db.query(EmailEvent).filter_by(template="account_deleted")
                 .order_by(EmailEvent.id.desc()).first())
        assert event is not None
        assert event.to_email == email
        assert event.provider == "outbox"  # TESTING stays outbox-only
        assert password not in event.body
    finally:
        db.close()


def test_deleted_account_cannot_use_recovery(app, client):
    uid, email, password = _customer(app, client)
    _delete(client, password=password)
    seed_csrf(client)
    # forgot-password for the old address: same generic page, no token
    response = client.post("/auth/forgot", data={"email": email,
                                                 "_csrf": CSRF})
    assert response.status_code == 200
    db = _db(app)
    try:
        live = [t for t in db.query(AuthToken).filter_by(user_id=uid)
                if t.consumed_at is None and t.revoked_at is None]
        assert live == []
    finally:
        db.close()


def test_deletion_frees_nothing_for_enumeration(app, client):
    """The old email can sign up again as a brand-new account; the
    tombstone never collides and never leaks."""
    uid, email, password = _customer(app, client)
    _delete(client, password=password)
    seed_csrf(client)
    response = client.post("/auth/signup", data={
        "email": email, "password": "brand-new-pass-1",
        "confirm": "brand-new-pass-1", "_csrf": CSRF})
    assert response.status_code == 200
    assert "Check your email" in response.get_data(as_text=True)
    db = _db(app)
    try:
        fresh = (db.query(User).filter_by(email=email).one_or_none())
        assert fresh is not None and fresh.id != uid
        assert fresh.role == "end_user" and fresh.status == "invited"
    finally:
        db.close()
