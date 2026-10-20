"""Phone capture link (2026-10-12): a phone's own camera, no app install.

REQ-P1 The contractor makes a link for one job; it shows once (QR and text) and only
       its digest is stored.
REQ-P2 The phone page needs no login and shows the job name only (no prices, no customer).
REQ-P3 Sizes from the phone land unverified in feet (feet plus inches combined) and never
       replace a confirmed value; once confirmed they suggest work like any other source.
REQ-P4 Photos must be JPEG and small (the phone shrinks them); the office sees them.
REQ-P5 Revoked, expired, wrong, and used-up links all show the same closed page and
       change nothing.
Pattern: the contractor-sends-a-capture-link flow seen on public pages of contractor
capture products, rebuilt on Manors Bid's own measurement contract.
"""
from __future__ import annotations

import re
from datetime import timedelta

from tests.conftest import CSRF
from webapp.db import utcnow
from webapp.models import JobPhoto, PhoneLink
from webapp.services import phone as phone_service
from webapp.services import suggest
from webapp.services.jobs import DbStore

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def _link(admin_client, slug="basement-chen"):
    html = admin_client.post(f"/jobs/{slug}/measure/phone-link",
                             data={"_csrf": CSRF}).get_data(as_text=True)
    token = re.search(r"/phone/([0-9a-f]{32}\.[A-Za-z0-9_\-]+)", html).group(1)
    return token, html


def _phone(app):
    phone = app.test_client()
    with phone.session_transaction() as s:
        s["_csrf"] = CSRF
    return phone


def _send(phone, token, **form):
    data = {"_csrf": CSRF, "kind": "wall", "number": "1", "part": "length",
            "feet": "12", "inches": "6", "method": "manual"}
    data.update(form)
    return phone.post(f"/phone/{token}/measure", data=data)


def test_link_shows_once_with_a_qr_code_and_stores_only_a_digest(app, admin_client):
    token, html = _link(admin_client)
    assert "<svg" in html and "Scan with the phone" in html and "Shown once" in html
    public_id, secret = token.split(".")
    store = _store(app)
    row = store.db.query(PhoneLink).filter_by(public_id=public_id).one()
    assert secret not in row.secret_hash and len(row.secret_hash) == 64
    later = admin_client.get("/jobs/basement-chen/measure/").get_data(as_text=True)
    assert secret not in later and "Turn off" in later


def test_phone_page_needs_no_login_and_shows_no_prices(app, admin_client):
    token, _ = _link(admin_client)
    html = _phone(app).get(f"/phone/{token}").get_data(as_text=True)
    assert "Open the camera" in html and 'capture="environment"' in html
    assert "$" not in html and "Log out" not in html


def test_size_from_phone_lands_unverified_in_feet(app, admin_client):
    token, _ = _link(admin_client)
    r = _send(_phone(app), token)
    assert r.status_code == 302 and "sent=" in r.headers["Location"]
    view = _store(app).get("basement-chen")
    m = {x.key: x for x in view.measurements}["wall_1.length"]
    assert m.label == "Wall 1 - length" and str(m.value) == "12.50" and m.unit == "ft"
    assert m.verification_status == "unverified" and m.source == "api:phone-link"


def test_phone_sizes_suggest_work_only_after_confirmation(app, admin_client):
    token, _ = _link(admin_client)
    phone = _phone(app)
    _send(phone, token)
    _send(phone, token, part="height", feet="8", inches="0")
    store = _store(app)
    view = store.get("basement-chen")
    assert "wall_1:drywall" not in suggest.by_id(view, store)
    store.confirm_measurement(view, "wall_1.length")
    store.confirm_measurement(view, "wall_1.height")
    store.db.commit()
    found = suggest.by_id(store.get("basement-chen"), store)
    assert found["wall_1:drywall"].inputs == {"wall_sf": "100"}


def test_phone_never_replaces_a_confirmed_value(app, admin_client):
    token, _ = _link(admin_client)
    phone = _phone(app)
    _send(phone, token)
    store = _store(app)
    store.confirm_measurement(store.get("basement-chen"), "wall_1.length")
    store.db.commit()
    r = _send(phone, token, feet="30")
    assert "already+confirmed" in r.headers["Location"] or "already%20confirmed" in r.headers["Location"]
    store.db.expire_all()
    m = {x.key: x for x in store.get("basement-chen").measurements}["wall_1.length"]
    assert str(m.value) == "12.50"


def test_bad_sizes_are_refused(app, admin_client):
    token, _ = _link(admin_client)
    phone = _phone(app)
    for bad in ({"kind": "roof"}, {"part": "depth"}, {"inches": "12"}, {"feet": "0", "inches": "0"},
                {"number": "99"}, {"feet": "abc"}):
        assert "error=" in _send(phone, token, **bad).headers["Location"]
    assert not [m for m in _store(app).get("basement-chen").measurements
                if m.source == "api:phone-link"]


def test_photo_is_stored_and_shown_to_the_office(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    r = _phone(app).post(f"/phone/{token}/photo", headers={"Accept": "application/json"},
                         data={"_csrf": CSRF, "caption": "north wall",
                               "photo": (__import__("io").BytesIO(JPEG), "p.jpg")})
    assert r.get_json() == {"ok": True}
    row = _store(app).db.query(JobPhoto).one()
    html = admin_client.get("/jobs/basement-chen/measure/").get_data(as_text=True)
    assert "Site photos (1)" in html and "north wall" in html
    img = admin_client.get(f"/jobs/basement-chen/measure/photo/{row.public_id}")
    assert img.status_code == 200 and img.data == JPEG and img.mimetype == "image/jpeg"


def test_photo_that_is_not_jpeg_or_too_large_is_refused(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    phone = _phone(app)
    for data in (b"<svg onload=alert(1)>", b"\xff\xd8\xff" + b"0" * phone_service.MAX_PHOTO_BYTES):
        r = phone.post(f"/phone/{token}/photo", headers={"Accept": "application/json"},
                       data={"_csrf": CSRF, "photo": (__import__("io").BytesIO(data), "p.jpg")})
        assert r.status_code in (400, 413)
    assert _store(app).db.query(JobPhoto).count() == 0


def test_photos_are_only_served_to_the_office(app, admin_client, client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    token, _ = _link(admin_client)
    _phone(app).post(f"/phone/{token}/photo", headers={"Accept": "application/json"},
                     data={"_csrf": CSRF, "photo": (__import__("io").BytesIO(JPEG), "p.jpg")})
    row = _store(app).db.query(JobPhoto).one()
    r = client.get(f"/jobs/basement-chen/measure/photo/{row.public_id}")
    assert r.status_code in (302, 401, 403)
    assert admin_client.get(f"/jobs/kitchen-smith/measure/photo/{row.public_id}").status_code == 404


def test_revoked_expired_wrong_and_used_up_links_are_closed(app, admin_client):
    token, _ = _link(admin_client)
    public_id = token.split(".")[0]
    phone = _phone(app)
    assert phone.get(f"/phone/{public_id}.wrong").status_code == 404
    assert phone.get("/phone/nothing").status_code == 404

    store = _store(app)
    link = store.db.query(PhoneLink).filter_by(public_id=public_id).one()
    admin_client.post(f"/jobs/basement-chen/measure/phone-link/{public_id}/revoke", data={"_csrf": CSRF})
    r = phone.get(f"/phone/{token}")
    assert r.status_code == 404 and "This link is closed" in r.get_data(as_text=True)
    assert _send(phone, token).status_code == 404

    token2, _ = _link(admin_client)
    store.db.expire_all()
    link2 = store.db.query(PhoneLink).filter_by(public_id=token2.split(".")[0]).one()
    link2.expires_at = utcnow() - timedelta(minutes=1)
    store.db.commit()
    assert phone.get(f"/phone/{token2}").status_code == 404

    token3, _ = _link(admin_client)
    link3 = store.db.query(PhoneLink).filter_by(public_id=token3.split(".")[0]).one()
    link3.use_count = phone_service.MAX_USES
    store.db.commit()
    assert phone.get(f"/phone/{token3}").status_code == 404
    assert link.job_id == link3.job_id
    assert not [m for m in _store(app).get("basement-chen").measurements
                if m.source == "api:phone-link"]


def test_link_reaches_only_its_own_job(app, admin_client):
    token, _ = _link(admin_client, "basement-chen")
    _send(_phone(app), token)
    store = _store(app)
    assert not [m for m in store.get("kitchen-smith").measurements if m.source == "api:phone-link"]
    r = admin_client.post(f"/jobs/kitchen-smith/measure/phone-link/{token.split('.')[0]}/revoke",
                          data={"_csrf": CSRF})
    assert r.status_code == 404


def test_phone_link_is_listed_as_a_real_capture_path(admin_client):
    html = admin_client.get("/jobs/basement-chen/measure/").get_data(as_text=True)
    assert "Phone link (any phone)" in html and "Make a phone link" in html
