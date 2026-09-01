"""Self-service end-user signup: public account creation with email
verification, server-fixed role, enumeration-safe responses, and no
possible effect on existing accounts."""
from __future__ import annotations

import re

import pytest

from tests.conftest import (
    ADMIN_EMAIL, ADMIN_PASSWORD, CSRF, login, make_end_user, seed_csrf,
)
from webapp import security
from webapp.db import utcnow
from webapp.models import AuthToken, EmailEvent, User

EMAIL = "self@customer.test"
PASSWORD = "self-signup-pass-1"


def _db(app):
    return app.extensions["session_factory"]()


def _signup(client, email=EMAIL, password=PASSWORD, confirm=None, **extra):
    form = seed_csrf(client)
    return client.post("/auth/signup", data={
        "email": email, "password": password,
        "confirm": confirm if confirm is not None else password,
        **extra, **form})


def _verify_link(app) -> str:
    db = _db(app)
    try:
        event = (db.query(EmailEvent).filter_by(template="verification")
                 .order_by(EmailEvent.id.desc()).first())
        assert event is not None, "no verification email was recorded"
        match = re.search(r"/auth/verify/([A-Za-z0-9_\-]+)", event.body)
        assert match, event.body
        return match.group(0)
    finally:
        db.close()


# --- the happy path ----------------------------------------------------------

def test_full_self_signup_flow(app, client):
    page = client.get("/auth/login").get_data(as_text=True)
    assert "Create account" in page
    assert client.get("/auth/signup").status_code == 200

    response = _signup(client)
    assert response.status_code == 200
    assert "Check your email" in response.get_data(as_text=True)

    # pending: no portal access, login refused with the generic error
    assert login(client, email=EMAIL, password=PASSWORD).status_code == 401

    link = _verify_link(app)
    verified = client.get(link)
    assert verified.status_code == 200
    assert "Email verified" in verified.get_data(as_text=True)

    assert login(client, email=EMAIL, password=PASSWORD).status_code == 302
    home = client.get("/portal/")
    assert home.status_code == 200
    assert "No jobs yet" in home.get_data(as_text=True)

    db = _db(app)
    try:
        user = db.query(User).filter_by(email=EMAIL).one()
        assert user.role == "end_user"
        assert user.status == "active"
        assert user.verified_at is not None
        assert user.password_hash.startswith("$argon2id$")
        assert PASSWORD not in user.password_hash
    finally:
        db.close()


def test_verification_link_is_single_use(app, client):
    _signup(client)
    link = _verify_link(app)
    assert client.get(link).status_code == 200
    replay = client.get(link)
    assert replay.status_code == 400
    assert "not valid" in replay.get_data(as_text=True)


def test_logout_and_relogin_work(app, client):
    _signup(client)
    client.get(_verify_link(app))
    assert login(client, email=EMAIL, password=PASSWORD).status_code == 302
    seed_csrf(client)  # login rotated the session; plant a fresh token
    client.post("/auth/logout", data={"_csrf": CSRF})
    assert client.get("/portal/").status_code == 302
    assert login(client, email=EMAIL, password=PASSWORD).status_code == 302
    assert client.get("/portal/").status_code == 200


# --- role safety -------------------------------------------------------------

def test_injected_role_fields_do_nothing(app, client):
    _signup(client, role="admin", is_admin="1", status="active",
            user_role="admin")
    db = _db(app)
    try:
        user = db.query(User).filter_by(email=EMAIL).one()
        assert user.role == "end_user"
        assert user.status == "invited"  # still pending verification too
    finally:
        db.close()
    client.get(_verify_link(app))
    db = _db(app)
    try:
        assert db.query(User).filter_by(email=EMAIL).one().role == "end_user"
    finally:
        db.close()


def test_signup_never_alters_the_admin_account(app, client):
    db = _db(app)
    try:
        before = db.query(User).filter_by(email=ADMIN_EMAIL).one()
        before_hash, before_role = before.password_hash, before.role
    finally:
        db.close()
    response = _signup(client, email=ADMIN_EMAIL, password="attacker-pass-1")
    # same generic page, no error, no information
    assert response.status_code == 200
    assert "Check your email" in response.get_data(as_text=True)
    db = _db(app)
    try:
        after = db.query(User).filter_by(email=ADMIN_EMAIL).one()
        assert after.password_hash == before_hash
        assert after.role == before_role == "admin"
        assert db.query(User).filter_by(email=ADMIN_EMAIL).count() == 1
        # and no verification token was minted for the admin
        assert (db.query(AuthToken)
                .filter_by(user_id=after.id, purpose="verify").count()) == 0
    finally:
        db.close()
    # the admin still logs in exactly as before
    assert login(client).status_code == 302


def test_signup_never_alters_an_active_end_user(app, client):
    _uid, email, password = make_end_user(app)
    response = _signup(client, email=email, password="squatter-pass-99")
    assert response.status_code == 200
    assert "Check your email" in response.get_data(as_text=True)
    # original password still works; attacker password never does
    assert login(client, email=email, password=password).status_code == 302
    seed_csrf(client)
    client.post("/auth/logout", data={"_csrf": CSRF})
    assert login(client, email=email,
                 password="squatter-pass-99").status_code == 401


def test_admin_invited_pending_account_is_untouched(app, admin_client, client):
    invited = "invited@customer.test"
    admin_client.post("/admin/users/invite",
                      data={"email": invited, "_csrf": CSRF})
    response = _signup(client, email=invited, password="hijack-pass-123")
    assert response.status_code == 200  # same generic response
    db = _db(app)
    try:
        user = db.query(User).filter_by(email=invited).one()
        assert user.password_hash is None  # invite flow still owns it
        assert (db.query(AuthToken)
                .filter_by(user_id=user.id, purpose="verify").count()) == 0
    finally:
        db.close()


def test_unverified_self_signup_can_retry_and_newest_wins(app, client):
    _signup(client, password="first-choice-123")
    first_link = _verify_link(app)
    _signup(client, password="second-choice-456")
    second_link = _verify_link(app)
    assert first_link != second_link
    # the older link was revoked by the retry
    assert client.get(first_link).status_code == 400
    assert client.get(second_link).status_code == 200
    assert login(client, email=EMAIL,
                 password="first-choice-123").status_code == 401
    seed_csrf(client)
    assert login(client, email=EMAIL,
                 password="second-choice-456").status_code == 302
    db = _db(app)
    try:
        assert db.query(User).filter_by(email=EMAIL).count() == 1
    finally:
        db.close()


# --- validation and abuse ----------------------------------------------------

def test_password_rules_enforced(client):
    assert _signup(client, password="short", confirm="short").status_code == 400
    response = _signup(client, password=PASSWORD, confirm="different-123")
    assert response.status_code == 400
    assert "do not match" in response.get_data(as_text=True)
    assert _signup(client, email="not-an-email").status_code == 400


def test_signup_requires_csrf(app, client):
    response = client.post("/auth/signup", data={
        "email": EMAIL, "password": PASSWORD, "confirm": PASSWORD})
    assert response.status_code == 400
    db = _db(app)
    try:
        assert db.query(User).filter_by(email=EMAIL).count() == 0
    finally:
        db.close()


def test_signup_is_rate_limited_per_address(app, client, monkeypatch):
    monkeypatch.setattr(security, "_ip_window", {})
    for i in range(security._IP_LIMIT):
        _signup(client, email=f"bulk{i}@x.test")
    response = _signup(client, email="one-too-many@x.test")
    assert response.status_code == 429
    assert "Too many attempts" in response.get_data(as_text=True)


def test_expired_verification_token_is_rejected(app, client):
    _signup(client)
    link = _verify_link(app)
    db = _db(app)
    try:
        token = (db.query(AuthToken).filter_by(purpose="verify")
                 .order_by(AuthToken.id.desc()).first())
        token.expires_at = utcnow()
        db.commit()
    finally:
        db.close()
    assert client.get(link).status_code == 400


def test_invite_token_cannot_verify_and_verify_cannot_accept(app,
                                                             admin_client,
                                                             client):
    # purpose binding both directions
    _signup(client)
    verify_token = _verify_link(app).rsplit("/", 1)[1]
    assert client.get(f"/auth/accept/{verify_token}").status_code == 400
    admin_client.post("/admin/users/invite",
                      data={"email": "x@y.test", "_csrf": CSRF})
    db = _db(app)
    try:
        event = (db.query(EmailEvent).filter_by(template="invitation")
                 .order_by(EmailEvent.id.desc()).first())
        invite_token = re.search(r"/auth/accept/([A-Za-z0-9_\-]+)",
                                 event.body).group(1)
    finally:
        db.close()
    assert client.get(f"/auth/verify/{invite_token}").status_code == 400


# --- authorization after signup ----------------------------------------------

INTERNAL_SURFACES = (
    "/admin/", "/admin/database", "/admin/users", "/admin/communications",
    "/admin/analytics", "/admin/crews", "/admin/devices",
    "/admin/measurement-providers", "/price-book/", "/settings/",
    "/schedule/", "/jobs/",
)


def test_self_registered_user_is_locked_out_of_everything_internal(
        app, client):
    _signup(client)
    client.get(_verify_link(app))
    login(client, email=EMAIL, password=PASSWORD)
    for path in INTERNAL_SURFACES:
        response = client.get(path, follow_redirects=False)
        assert response.status_code in (403, 404), (path,
                                                    response.status_code)


def test_self_registered_user_cannot_see_another_users_job(app, client):
    make_end_user(app)  # someone else
    db = _db(app)
    try:
        from webapp.models import Job
        other = db.query(Job).first()
        other_slug = other.public_id if other else None
    finally:
        db.close()
    _signup(client)
    client.get(_verify_link(app))
    login(client, email=EMAIL, password=PASSWORD)
    if other_slug:
        assert client.get(f"/portal/jobs/{other_slug}").status_code == 404
        assert client.get(f"/jobs/{other_slug}").status_code in (403, 404)
    # and the device ingestion API stays closed without a device credential
    assert client.post("/api/device/v1/jobs/anything/measurements",
                       json={}).status_code == 401


def test_self_registered_account_owns_no_jobs(app, client):
    _signup(client)
    client.get(_verify_link(app))
    login(client, email=EMAIL, password=PASSWORD)
    home = client.get("/portal/").get_data(as_text=True)
    assert "No jobs yet" in home


def test_wrong_password_after_signup_is_generic(app, client):
    _signup(client)
    client.get(_verify_link(app))
    response = login(client, email=EMAIL, password="wrong-password-x")
    assert response.status_code == 401
    assert "did not work" in response.get_data(as_text=True)
