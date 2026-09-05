"""Android ARCore client contract binding: posts the Kotlin client's
exact example payload
(native/android/BuilderSimCapture/fixtures/normalized_upload_example.json)
through the real endpoint and pins the android-arcore provider."""
from __future__ import annotations

import json
import pathlib

import pytest

from webapp.models import DeviceCredential, Measurement, User
from webapp.services import devices
from webapp.services.jobs import DbStore
from webapp.services.measurement import MeasurementError, get_provider

FIXTURE = (pathlib.Path(__file__).parent.parent / "native" / "android"
           / "BuilderSimCapture" / "fixtures"
           / "normalized_upload_example.json")


def _db(app):
    return app.extensions["session_factory"]()


@pytest.fixture()
def device_token(app):
    db = _db(app)
    admin = db.query(User).filter_by(role="admin").first()
    _credential, raw = devices.create_credential(
        db, label="Android ARCore test device", created_by=admin)
    db.commit()
    db.close()
    return raw


@pytest.fixture()
def job_slug(app):
    db = _db(app)
    store = DbStore(db, app.extensions["packs"],
                    app.extensions["crosswalk"])
    view = store.create_job("ARCore target", "QA", "97201")
    slug = view.slug
    db.commit()
    db.close()
    return slug


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_android_arcore_provider_is_real_and_ingestion_only():
    provider = get_provider("android-arcore")
    assert provider is not None
    assert provider.info.simulated is False
    assert provider.info.requires_confirmation is True
    assert provider.info.supported_methods == ("arcore_depth",)
    with pytest.raises(MeasurementError):
        provider.capture({})


def test_android_arcore_available_in_production_registry():
    from webapp.services.measurement import all_providers
    listed = {info.id: info for info, _p in all_providers(production=True)}
    assert listed["android-arcore"].available is True


def test_android_fixture_accepted_idempotent_and_unverified(
        app, client, device_token, job_slug):
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    response = client.post(
        f"/api/device/v1/jobs/{job_slug}/measurements",
        json=payload, headers=_headers(device_token))
    assert response.status_code == 201, response.get_json()
    assert response.get_json()["accepted"] == 3
    replay = client.post(
        f"/api/device/v1/jobs/{job_slug}/measurements",
        json=payload, headers=_headers(device_token))
    assert replay.status_code == 200
    assert replay.get_json()["idempotent_replay"] is True
    db = _db(app)
    try:
        rows = (db.query(Measurement)
                .filter(Measurement.method == "arcore_depth").all())
        assert len(rows) == 3                     # no duplicates
        assert all(r.verification_status == "unverified" for r in rows)
        by_key = {r.key: r for r in rows}
        assert by_key["span_1"].value == "12.382"  # precision preserved
        assert by_key["span_3"].confidence == "low"
    finally:
        db.close()


def test_android_fixture_accepted_under_production_flag(
        app, client, device_token, job_slug):
    app.config["PRODUCTION"] = True
    try:
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        response = client.post(
            f"/api/device/v1/jobs/{job_slug}/measurements",
            json=payload, headers=_headers(device_token))
        assert response.status_code == 201, response.get_json()
    finally:
        app.config["PRODUCTION"] = False


def test_foreign_job_and_revoked_device_rejected(app, client,
                                                 device_token, job_slug):
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["client_ref"] = "arcore-foreign-check-1"
    assert client.post(
        "/api/device/v1/jobs/no-such-job/measurements",
        json=payload, headers=_headers(device_token)).status_code == 404
    db = _db(app)
    try:
        credential = db.query(DeviceCredential).one()
        devices.revoke_credential(db, credential)
        db.commit()
    finally:
        db.close()
    assert client.post(
        f"/api/device/v1/jobs/{job_slug}/measurements",
        json=payload, headers=_headers(device_token)).status_code == 401
    assert client.get("/api/device/v1/jobs",
                      headers=_headers(device_token)).status_code == 401
