"""Native iOS RoomPlan client contract binding.

Posts the EXACT example payload the Swift client's own tests encode
(native/ios/BuilderSimCapture/fixtures/normalized_upload_example.json)
against the live endpoint, and covers the branch's two backend
additions: the real (non-simulated) ios-roomplan provider and the
device-scoped job list."""
from __future__ import annotations

import json
import pathlib

import pytest

from webapp.models import Measurement, User
from webapp.services import devices
from webapp.services.jobs import DbStore
from webapp.services.measurement import get_provider

NATIVE_FIXTURE = (pathlib.Path(__file__).parent.parent / "native" / "ios"
                  / "BuilderSimCapture" / "fixtures"
                  / "normalized_upload_example.json")


def _db(app):
    return app.extensions["session_factory"]()


@pytest.fixture()
def device_token(app):
    db = _db(app)
    admin = db.query(User).filter_by(role="admin").first()
    _credential, raw = devices.create_credential(
        db, label="iOS RoomPlan test device", created_by=admin)
    db.commit()
    db.close()
    return raw


@pytest.fixture()
def job_slug(app):
    db = _db(app)
    store = DbStore(db, app.extensions["packs"],
                    app.extensions["crosswalk"])
    view = store.create_job("RoomPlan target", "QA", "97201")
    slug = view.slug
    db.commit()
    db.close()
    return slug


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


# --- the real provider -------------------------------------------------------

def test_ios_roomplan_provider_is_real_and_ingestion_only():
    provider = get_provider("ios-roomplan")
    assert provider is not None
    assert provider.info.simulated is False       # survives production
    assert provider.info.available is True
    assert provider.info.requires_confirmation is True
    from webapp.services.measurement import MeasurementError
    with pytest.raises(MeasurementError):
        provider.capture({})                      # server cannot run it


def test_ios_roomplan_available_in_production_registry():
    from webapp.services.measurement import all_providers
    listed = {info.id: info for info, _p in all_providers(production=True)}
    assert listed["ios-roomplan"].available is True
    assert listed["sim-roomplan"].available is False  # dev-only stays dev


# --- the exact native payload ------------------------------------------------

def test_native_example_payload_is_accepted_and_idempotent(
        app, client, device_token, job_slug):
    payload = json.loads(NATIVE_FIXTURE.read_text(encoding="utf-8"))
    response = client.post(
        f"/api/device/v1/jobs/{job_slug}/measurements",
        json=payload, headers=_headers(device_token))
    assert response.status_code == 201, response.get_json()
    body = response.get_json()
    assert body["contract"] == "device-capture/v1"
    assert body["accepted"] == 4
    replay = client.post(
        f"/api/device/v1/jobs/{job_slug}/measurements",
        json=payload, headers=_headers(device_token))
    assert replay.status_code == 200
    assert replay.get_json()["idempotent_replay"] is True
    db = _db(app)
    try:
        rows = (db.query(Measurement)
                .filter(Measurement.method == "lidar_roomplan").all())
        assert len(rows) == 4                      # no duplicates
        assert all(r.verification_status == "unverified" for r in rows)
        by_key = {r.key: r for r in rows}
        assert by_key["wall_1.height"].value == "9.003"  # precision kept
        assert by_key["door_1.width"].confidence == "medium"
    finally:
        db.close()


def test_native_payload_accepted_under_production_flag(
        app, client, device_token, job_slug, monkeypatch):
    """The whole point of the real provider id: production must accept
    it (the fixture provider would be refused)."""
    app.config["PRODUCTION"] = True
    try:
        payload = json.loads(NATIVE_FIXTURE.read_text(encoding="utf-8"))
        response = client.post(
            f"/api/device/v1/jobs/{job_slug}/measurements",
            json=payload, headers=_headers(device_token))
        assert response.status_code == 201, response.get_json()
        bad = dict(payload, provider_id="external-fixture",
                   client_ref="other-ref-1")
        refused = client.post(
            f"/api/device/v1/jobs/{job_slug}/measurements",
            json=bad, headers=_headers(device_token))
        assert refused.status_code == 400
        assert "not available in production" in refused.get_json()["error"]
    finally:
        app.config["PRODUCTION"] = False


def test_malformed_native_payloads_rejected(client, device_token, job_slug):
    base = json.loads(NATIVE_FIXTURE.read_text(encoding="utf-8"))
    for mutate in (
            lambda p: p.update(extra_field=1),
            lambda p: p["measurements"][0].update(unit="furlong"),
            lambda p: p["measurements"][0].update(value="0"),
            lambda p: p["measurements"][0].update(value="12.0.6"),
            lambda p: p.update(measurements=[])):
        payload = json.loads(json.dumps(base))
        payload["client_ref"] = None
        mutate(payload)
        response = client.post(
            f"/api/device/v1/jobs/{job_slug}/measurements",
            json=payload, headers=_headers(device_token))
        assert response.status_code == 400, payload


# --- device job list ---------------------------------------------------------

def test_device_job_list_requires_credential(client, job_slug):
    assert client.get("/api/device/v1/jobs").status_code == 401
    assert client.get("/api/device/v1/jobs", headers=_headers(
        "bsd_bogus.bogus")).status_code == 401


def test_device_job_list_returns_slugs_only(app, client, device_token,
                                            job_slug):
    response = client.get("/api/device/v1/jobs",
                          headers=_headers(device_token))
    assert response.status_code == 200
    body = response.get_json()
    assert body["contract"] == "device-capture/v1"
    slugs = {job["slug"] for job in body["jobs"]}
    assert job_slug in slugs
    # nothing but slug/name/status: no customers, prices, measurements
    assert set(body["jobs"][0].keys()) == {"slug", "name", "status"}


def test_revoked_credential_cannot_list_jobs(app, client, device_token,
                                             job_slug):
    db = _db(app)
    try:
        from webapp.models import DeviceCredential
        credential = db.query(DeviceCredential).one()
        devices.revoke_credential(db, credential)
        db.commit()
    finally:
        db.close()
    assert client.get("/api/device/v1/jobs", headers=_headers(
        device_token)).status_code == 401
