"""Two-way customer/contractor messaging: attribution, authorization,
input safety, honesty of the audit trail, and survival across restart
and account tombstoning."""
from __future__ import annotations

import pytest

from tests.conftest import (
    ADMIN_EMAIL, CSRF, login, make_end_user, seed_csrf,
)
from webapp import create_app
from webapp.models import EmailEvent, Job, Message, User

PASSWORD = "customer-pass-123"


def _db(app):
    return app.extensions["session_factory"]()


def _customer(app, client, email="customer@test.local"):
    uid, email, password = make_end_user(app, email=email)
    assert login(client, email=email, password=password).status_code == 302
    seed_csrf(client)
    return uid, email, password


def _admin_send(admin_client, public_id, body, subject="From the office"):
    return admin_client.post(f"/admin/users/{public_id}/message", data={
        "subject": subject, "body": body, "kind": "custom", "_csrf": CSRF})


def _public_id(app, uid):
    db = _db(app)
    try:
        return db.get(User, uid).public_id
    finally:
        db.close()


def _customer_send(client, body, slug=None):
    path = f"/portal/jobs/{slug}/messages" if slug else "/portal/messages"
    return client.post(path, data={"body": body, "_csrf": CSRF})


def _give_job(app, uid):
    """Create a job the way the application does (sealed revision 1
    included), owned by the given user; returns its public slug."""
    from webapp.services.jobs import DbStore
    db = _db(app)
    try:
        owner = db.get(User, uid)
        store = DbStore(db, app.extensions["packs"],
                        app.extensions["crosswalk"])
        view = store.create_job("Messaging job", "Client", "97201",
                                owner=owner)
        slug = view.row.public_id
        db.commit()
        return slug
    finally:
        db.close()


# --- the stakeholder conversation --------------------------------------------

def test_full_two_way_conversation_in_order(app, client, admin_client):
    uid, email, _pw = _customer(app, client)
    pid = _public_id(app, uid)
    _admin_send(admin_client, pid, "We'll arrive Tuesday at 9 AM.")
    page = client.get("/portal/messages").get_data(as_text=True)
    assert "We&#39;ll arrive Tuesday at 9 AM." in page \
        or "We'll arrive Tuesday at 9 AM." in page
    assert "Contractor" in page

    response = _customer_send(client, "Can we make it 10 AM instead?")
    assert response.status_code == 302

    # admin sees the reply, clearly attributed
    admin_page = admin_client.get(f"/admin/users/{pid}").get_data(as_text=True)
    assert "Can we make it 10 AM instead?" in admin_page
    assert "Customer" in admin_page
    comms = admin_client.get("/admin/communications").get_data(as_text=True)
    assert "from customer" in comms

    _admin_send(admin_client, pid, "Yes, 10 AM works.")
    page = client.get("/portal/messages").get_data(as_text=True)
    first = page.find("Tuesday at 9 AM")
    second = page.find("10 AM instead")
    third = page.find("Yes, 10 AM works")
    assert -1 < first < second < third  # chronological
    assert "You" in page and "Contractor" in page


def test_job_scoped_reply(app, client, admin_client):
    uid, _email, _pw = _customer(app, client)
    slug = _give_job(app, uid)
    response = _customer_send(client, "Gate code is 4321.", slug=slug)
    assert response.status_code == 302
    db = _db(app)
    try:
        message = db.query(Message).order_by(Message.id.desc()).first()
        job = db.query(Job).filter_by(public_id=slug).one()
        assert message.job_id == job.id
        assert message.from_customer
    finally:
        db.close()
    job_page = client.get(f"/portal/jobs/{slug}").get_data(as_text=True)
    assert "Gate code is 4321." in job_page and "You" in job_page


def test_cannot_reply_into_another_customers_job(app, client):
    other_uid, _e, _p = make_end_user(app, email="other@x.test",
                                      password="other-pass-1234")
    slug = _give_job(app, other_uid)
    _customer(app, client)
    response = _customer_send(client, "sneaky", slug=slug)
    assert response.status_code == 404
    db = _db(app)
    try:
        assert db.query(Message).count() == 0
    finally:
        db.close()


# --- attribution and authorization -------------------------------------------

def test_sender_attribution_is_server_side_only(app, client, admin_client):
    uid, _email, _pw = _customer(app, client)
    db = _db(app)
    try:
        admin_id = db.query(User).filter_by(email=ADMIN_EMAIL).one().id
    finally:
        db.close()
    client.post("/portal/messages", data={
        "body": "spoof attempt", "_csrf": CSRF,
        "user_id": admin_id, "created_by_id": admin_id,
        "sender_user_id": admin_id, "sender": "admin"})
    db = _db(app)
    try:
        message = db.query(Message).one()
        assert message.user_id == uid
        assert message.created_by_id == uid
        assert message.from_customer
    finally:
        db.close()


def test_admin_cannot_post_through_the_customer_route(app, admin_client):
    response = admin_client.post("/portal/messages", data={
        "body": "should fail", "_csrf": CSRF})
    assert response.status_code == 403


def test_unauthenticated_cannot_send(client):
    seed_csrf(client)
    assert _customer_send(client, "hello").status_code == 302  # to login


def test_csrf_required(app, client):
    _customer(app, client)
    response = client.post("/portal/messages", data={"body": "no token"})
    assert response.status_code == 400


def test_no_edit_or_delete_surface_exists(app, client):
    """Messages are append-only from the customer side by design."""
    _customer(app, client)
    _customer_send(client, "permanent")
    db = _db(app)
    try:
        mid = db.query(Message).one().public_id
    finally:
        db.close()
    for path in (f"/portal/messages/{mid}", f"/portal/messages/{mid}/delete"):
        assert client.post(path, data={"_csrf": CSRF}).status_code == 404


# --- input safety ------------------------------------------------------------

def test_empty_and_whitespace_rejected(app, client):
    _customer(app, client)
    assert _customer_send(client, "").status_code == 400
    assert _customer_send(client, "   \n\t  ").status_code == 400
    db = _db(app)
    try:
        assert db.query(Message).count() == 0
    finally:
        db.close()


def test_length_limit_enforced(app, client):
    _customer(app, client)
    response = _customer_send(client, "x" * 4001)
    assert response.status_code == 400
    assert "4,000" in response.get_data(as_text=True)
    assert _customer_send(client, "x" * 4000).status_code == 302


def test_html_renders_escaped(app, client, admin_client):
    uid, _email, _pw = _customer(app, client)
    _customer_send(client, "<script>alert('xss')</script>")
    page = client.get("/portal/messages").get_data(as_text=True)
    assert "<script>alert" not in page
    assert "&lt;script&gt;" in page
    pid = _public_id(app, uid)
    admin_page = admin_client.get(f"/admin/users/{pid}").get_data(as_text=True)
    assert "<script>alert" not in admin_page


def test_customer_message_generates_no_email(app, client):
    _customer(app, client)
    _customer_send(client, "no email for this")
    db = _db(app)
    try:
        assert db.query(EmailEvent).count() == 0
    finally:
        db.close()


# --- durability --------------------------------------------------------------

def test_conversation_survives_restart(app, db_path, client, admin_client):
    uid, _email, _pw = _customer(app, client)
    pid = _public_id(app, uid)
    _admin_send(admin_client, pid, "before restart")
    _customer_send(client, "also before restart")
    app.extensions["db_engine"].dispose()
    fresh = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "DEMO_MODE": True, "SECRET_KEY": "test",
        "TESTING": True})
    try:
        db = fresh.extensions["session_factory"]()
        try:
            bodies = [m.body for m in
                      db.query(Message).order_by(Message.id).all()]
            directions = [m.from_customer for m in
                          db.query(Message).order_by(Message.id).all()]
            assert bodies == ["before restart", "also before restart"]
            assert directions == [False, True]
        finally:
            db.close()
    finally:
        fresh.extensions["db_engine"].dispose()


def test_tombstoned_customer_history_remains_understandable(
        app, client, admin_client):
    uid, email, password = _customer(app, client)
    pid = _public_id(app, uid)
    _admin_send(admin_client, pid, "contractor note")
    _customer_send(client, "customer note")
    client.post("/portal/account/delete", data={
        "password": password, "confirm_delete": "yes", "_csrf": CSRF})
    db = _db(app)
    try:
        rows = db.query(Message).order_by(Message.id).all()
        assert [m.body for m in rows] == ["contractor note", "customer note"]
        assert [m.from_customer for m in rows] == [False, True]
    finally:
        db.close()
    admin_page = admin_client.get(f"/admin/users/{pid}").get_data(as_text=True)
    assert "customer note" in admin_page and "Customer" in admin_page
    assert "deleted-" in admin_page  # tombstone, but history readable