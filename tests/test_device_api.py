"""Device credentials and the device capture API v1.

Covers the full adversarial matrix: valid, missing, malformed, unknown,
bad-secret, revoked, expired, wrong job, replayed, oversized, unexpected
fields, production simulated-provider block, and the never-a-login rule.
"""
from __future__ import annotations

import json
import pathlib
from datetime import timedelta

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.db import utcnow
from webapp.models import DeviceCredential, Measurement, User
from webapp.services import devices
from webapp.services.jobs import DbStore

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "device_contract"


def _db(app):
    return app.extensions["session_factory"]()


def _store(app):
    return DbStore(_db(app), app.extensions["packs"],
                   app.extensions["crosswalk"])


@pytest.fixture()
def device_token(app):
    db = _db(app)
    admin = db.query(User).filter_by(role="admin").first()
    credential, raw = devices.create_credential(
        db, label="Test capture device", created_by=admin)
    db.commit()
    db.close()
    return raw


@pytest.fixture()
def job_slug(app):
    store = _store(app)
    view = store.create_job("Device job", "QA", "97201")
    store.db.commit()
    slug = view.slug
    store.db.close()
    return slug


def _submit(client, slug, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return client.post(f"/api/device/v1/jobs/{slug}/measurements",
                       data=json.dumps(body), headers=headers)


GOOD_BODY = {
    "provider_id": "external-fixture",
    "device_info": "pytest device",
    "measurements": [
        {"key": "wall_a.length", "label": "Wall A - length",
         "value": "12.5", "unit": "ft", "method": "lidar_roomplan"},
    ],
}


# --- credential lifecycle ----------------------------------------------------

def test_secret_is_never_stored_raw(app, device_token):
    db = _db(app)
    secret = device_token.split(".", 1)[1]
    for credential in db.query(DeviceCredential).all():
        assert secret not in credential.secret_hash
        assert len(credential.secret_hash) == 64  # sha256 hex digest
    db.close()


def test_valid_credential_submits_and_audits(app, client, device_token,
                                             job_slug):
    response = _submit(client, job_slug, GOOD_BODY, device_token)
    assert response.status_code == 201, response.get_data(as_text=True)
    payload = response.get_json()
    assert payload["contract"] == "device-capture/v1"
    assert payload["accepted"] == 1
    db = _db(app)
    credential = db.query(DeviceCredential).one()
    assert credential.use_count == 1
    assert credential.last_used_at is not None
    row = db.query(Measurement).filter_by(key="wall_a.length").join(
        Measurement.job).filter_by(public_id=job_slug).one()
    assert row.verification_status == "unverified"
    assert "device:" not in (row.source or "")  # source is api:provider
    db.close()


@pytest.mark.parametrize("token_maker", [
    lambda t: None,                              # missing
    lambda t: "not-a-token",                     # malformed
    lambda t: "bsd_deadbeef.wrongsecret",        # unknown id
    lambda t: t[:-4] + "XXXX",                   # bad secret
])
def test_bad_credentials_are_generic_401(client, job_slug, device_token,
                                         token_maker):
    response = _submit(client, job_slug, GOOD_BODY,
                       token_maker(device_token))
    assert response.status_code == 401
    assert response.get_json()["error"] == "Invalid device credential."


def test_revoked_credential_is_401(app, client, device_token, job_slug):
    db = _db(app)
    devices.revoke_credential(db, db.query(DeviceCredential).one())
    db.commit()
    db.close()
    assert _submit(client, job_slug, GOOD_BODY,
                   device_token).status_code == 401


def test_expired_credential_is_401(app, client, job_slug):
    db = _db(app)
    admin = db.query(User).filter_by(role="admin").first()
    credential, raw = devices.create_credential(
        db, label="Expiring", created_by=admin, expires_days=1)
    credential.expires_at = utcnow() - timedelta(hours=1)
    db.commit()
    db.close()
    assert _submit(app.test_client(), job_slug, GOOD_BODY,
                   raw).status_code == 401


def test_wrong_job_is_404_with_valid_credential(client, device_token):
    assert _submit(client, "no-such-job", GOOD_BODY,
                   device_token).status_code == 404


def test_idempotent_replay(client, device_token, job_slug):
    body = dict(GOOD_BODY, client_ref="device-replay-1")
    first = _submit(client, job_slug, body, device_token)
    second = _submit(client, job_slug, body, device_token)
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.get_json()["idempotent_replay"] is True


def test_mass_assignment_and_validation_rejected(client, device_token,
                                                 job_slug):
    cases = [
        dict(GOOD_BODY, admin=True),
        {"provider_id": "external-fixture",
         "measurements": [{"label": "x", "value": "1", "unit": "ft",
                           "verification_status": "confirmed"}]},
        {"provider_id": "external-fixture",
         "measurements": [{"label": "x", "value": "1", "unit": "parsec"}]},
        {"provider_id": "external-fixture", "measurements": []},
        {"provider_id": "nope",
         "measurements": [{"label": "x", "value": "1", "unit": "ft"}]},
    ]
    for body in cases:
        assert _submit(client, job_slug, body,
                       device_token).status_code == 400, body
    oversized = {"provider_id": "external-fixture", "measurements": [
        {"label": f"m{i}", "value": "1", "unit": "ft"} for i in range(51)]}
    assert _submit(client, job_slug, oversized,
                   device_token).status_code == 400


def test_simulated_provider_blocked_in_production(app, client,
                                                  device_token, job_slug):
    app.config["PRODUCTION"] = True
    try:
        response = _submit(client, job_slug, GOOD_BODY, device_token)
        assert response.status_code == 400
        assert "not available" in response.get_json()["error"]
    finally:
        app.config["PRODUCTION"] = False


def test_device_credential_is_never_a_login(client, device_token):
    """A bearer token must not authenticate any session surface."""
    home = client.get("/", headers={"Authorization": f"Bearer {device_token}"})
    assert "One unit, from text to paid" in home.get_data(as_text=True)   # public landing, not Today
    for path in ("/admin/", "/jobs/", "/admin/devices"):
        response = client.get(
            path, headers={"Authorization": f"Bearer {device_token}"})
        assert response.status_code in (302, 403), path
        if response.status_code == 302:
            assert "/auth/login" in response.headers["Location"]


def test_rate_limit_returns_429(app, client, job_slug):
    db = _db(app)
    admin = db.query(User).filter_by(role="admin").first()
    credential, raw = devices.create_credential(
        db, label="Rate limited", created_by=admin)
    db.commit()
    credential_id = credential.id
    db.close()
    import time
    devices._windows[credential_id] = [time.monotonic()] * devices.RATE_LIMIT
    try:
        assert _submit(client, job_slug, GOOD_BODY, raw).status_code == 429
    finally:
        devices._windows.pop(credential_id, None)


# --- admin surface -----------------------------------------------------------

def test_admin_creates_and_revokes_via_ui(admin_client, app):
    response = admin_client.post("/admin/devices/create", data={
        "label": "UI device", "expires_days": "365", "_csrf": CSRF})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "bsd_" in html and "copy it NOW" in html
    listing = admin_client.get("/admin/devices").get_data(as_text=True)
    assert "UI device" in listing
    secret_part = html.split("bsd_", 1)[1].split("<", 1)[0].split(".", 1)[1]
    assert secret_part not in listing  # raw secret never shown again
    db = _db(app)
    public_id = db.query(DeviceCredential).filter_by(
        label="UI device").one().public_id
    db.close()
    response = admin_client.post(f"/admin/devices/{public_id}/revoke",
                                 data={"_csrf": CSRF})
    assert response.status_code == 302
    listing = admin_client.get("/admin/devices").get_data(as_text=True)
    assert "revoked" in listing


def test_end_user_denied_device_admin(app):
    _, email, password = make_end_user(app, email="devdeny@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    form = seed_csrf(c)
    assert c.get("/admin/devices").status_code == 403
    assert c.post("/admin/devices/create", data={
        "label": "evil", **form}).status_code == 403


# --- contract fixtures -------------------------------------------------------

@pytest.mark.parametrize("fixture", ["roomplan", "arcore", "laser",
                                     "rgb_depth"])
def test_contract_fixtures_ingest_cleanly(client, device_token, job_slug,
                                          fixture, app):
    body = json.loads((FIXTURES / f"{fixture}.json").read_text())
    body["client_ref"] = f"{fixture}-{job_slug}"  # unique per test db
    response = _submit(client, job_slug, body, device_token)
    assert response.status_code == 201, response.get_data(as_text=True)
    payload = response.get_json()
    assert payload["accepted"] == len(body["measurements"])
    db = _db(app)
    rows = (db.query(Measurement).join(Measurement.job)
            .filter_by(public_id=job_slug).all())
    assert all(r.verification_status == "unverified" for r in rows)
    db.close()
