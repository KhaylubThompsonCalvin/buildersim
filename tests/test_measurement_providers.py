"""Measurement provider subsystem: registry, providers, validation,
capture sessions, ingestion API (with adversarial cases), and the
preserved trust gate."""
from __future__ import annotations

import json
from decimal import Decimal

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.models import CaptureSession, Measurement
from webapp.services import measurement as m
from webapp.services.jobs import DbStore

API_HEADERS = {"X-CSRF-Token": CSRF, "Content-Type": "application/json"}


def _store(app):
    return DbStore(app.extensions["session_factory"](),
                   app.extensions["packs"], app.extensions["crosswalk"])


# --- registry / capabilities -------------------------------------------------

def test_registry_lists_the_builtin_providers():
    ids = {info.id for info, _p in m.all_providers()}
    assert {"manual", "sim-roomplan", "import-json",
            "external-fixture"} <= ids


def test_simulated_providers_unavailable_in_production():
    by_id = {info.id: info for info, _p in m.all_providers(production=True)}
    assert by_id["sim-roomplan"].available is False
    assert by_id["external-fixture"].available is False
    assert by_id["manual"].available is True
    assert by_id["import-json"].available is True


def test_provider_capabilities_are_declared():
    for info, _p in m.all_providers():
        assert info.type in ("manual", "laser", "lidar_roomplan",
                             "arcore_depth", "rgb_metric_depth",
                             "imported_plan", "external_device", "simulated",
                             "photo_plane")
        assert info.supported_units and info.supported_methods
        assert isinstance(info.requires_confirmation, bool)
        # only a human source may skip the confirmation gate
        if not info.requires_confirmation:
            assert info.type == "manual"


# --- validator ---------------------------------------------------------------

@pytest.mark.parametrize("bad,match", [
    ({"label": "x", "value": "12", "unit": "ft", "hacker": 1}, "unknown"),
    ({"label": "", "value": "12", "unit": "ft"}, "label"),
    ({"label": "x", "value": "abc", "unit": "ft"}, "decimal"),
    ({"label": "x", "value": "-4", "unit": "ft"}, "positive"),
    ({"label": "x", "value": "12", "unit": "furlongs"}, "unit"),
    ({"label": "x", "value": "12", "unit": "ft", "method": "psychic"}, "method"),
    ({"label": "x", "value": "12", "unit": "ft", "confidence": "certain"},
     "confidence"),
])
def test_validator_rejects_bad_items(bad, match):
    with pytest.raises(m.MeasurementError, match=match):
        m.validate_item(bad, default_method="imported_plan",
                        default_confidence="medium", source="test")


# --- providers through the store --------------------------------------------

def test_simulated_scan_records_a_capture_session(app):
    store = _store(app)
    view = store.create_job("Provider scan", "QA", "97201")
    store.simulate_scan(view)
    store.db.commit()
    session = (store.db.query(CaptureSession)
               .filter_by(job_id=view.row.id).one())
    assert session.provider_id == "sim-roomplan"
    assert session.provider_type == "simulated"
    assert session.status == "completed"
    assert session.accepted_count == 3
    rows = store.db.query(Measurement).filter_by(job_id=view.row.id).all()
    assert all(r.capture_session_id == session.id for r in rows)
    assert all(r.verification_status == "unverified" for r in rows)
    store.db.close()


def test_import_provider_lands_unverified_and_confirmable(app):
    store = _store(app)
    view = store.create_job("Import job", "QA", "97201")
    payload = json.dumps([
        {"key": "porch.length", "label": "Porch length", "value": "16.5",
         "unit": "ft"},
        {"label": "Porch width", "value": "8", "unit": "ft",
         "method": "laser", "confidence": "high"},
    ])
    m.ingest(store.db, store, view, provider_id="import-json",
             payload={"json": payload}, operator=None)
    store.db.commit()
    refs = {r.key: r for r in view.row.measurements}
    assert refs["porch.length"].verification_status == "unverified"
    assert refs["porch.length"].source == "import:json"
    # confirm gate still applies
    store.confirm_measurement(view, "porch.length")
    assert refs["porch.length"].verification_status == "confirmed"
    store.db.close()


def test_failed_capture_records_a_failed_session(app):
    store = _store(app)
    view = store.create_job("Fail capture", "QA", "97201")
    with pytest.raises(m.MeasurementError):
        m.ingest(store.db, store, view, provider_id="import-json",
                 payload={"json": "not json"}, operator=None)
    session = (store.db.query(CaptureSession)
               .filter_by(job_id=view.row.id).one())
    assert session.status == "failed"
    assert "JSON" in session.error
    assert not view.row.measurements
    store.db.close()


def test_rescan_still_preserves_verified_rows_via_provider_path(app):
    store = _store(app)
    view = store.create_job("Preserve", "QA", "97201")
    store.simulate_scan(view)
    store.confirm_measurement(view, "wall_a.length")
    store.add_manual_measurement(view, label="Beam", value=Decimal("7.5"),
                                 unit="ft")
    store.simulate_scan(view)
    by_key = {r.key: r for r in view.row.measurements}
    assert by_key["wall_a.length"].verification_status == "confirmed"
    assert any(k.startswith("manual.") for k in by_key)
    assert by_key["wall_b.length"].verification_status == "unverified"
    store.db.close()


def test_unknown_provider_is_a_named_error(app):
    store = _store(app)
    view = store.create_job("Unknown provider", "QA", "97201")
    with pytest.raises(m.MeasurementError, match="Unknown provider"):
        m.ingest(store.db, store, view, provider_id="tricorder",
                 payload={}, operator=None)
    store.db.close()


# --- ingestion API -----------------------------------------------------------

def _submit(client, slug, body):
    return client.post(f"/api/jobs/{slug}/measurements",
                       data=json.dumps(body), headers=API_HEADERS)


def test_api_submission_happy_path_and_idempotency(app, admin_client):
    store = _store(app)
    view = store.create_job("API job", "QA", "97201")
    store.db.commit()
    slug = view.slug
    store.db.close()
    body = {
        "provider_id": "external-fixture",
        "client_ref": "bridge-session-001",
        "device_info": "test bridge 1.0",
        "measurements": [
            {"key": "room.width", "label": "Room width", "value": "11.5",
             "unit": "ft", "method": "lidar_roomplan", "confidence": "high"},
        ],
    }
    first = _submit(admin_client, slug, body)
    assert first.status_code == 201, first.get_data(as_text=True)
    assert first.get_json()["accepted"] == 1
    assert first.get_json()["idempotent_replay"] is False
    # duplicate submission replays, does not duplicate
    second = _submit(admin_client, slug, body)
    assert second.status_code == 200
    assert second.get_json()["idempotent_replay"] is True
    store = _store(app)
    rows = store.db.query(Measurement).filter_by(
        job_id=store.get(slug).row.id, key="room.width").all()
    assert len(rows) == 1
    assert rows[0].verification_status == "unverified"
    assert rows[0].source == "api:external-fixture"
    store.db.close()


def test_api_rejects_mass_assignment_and_bad_input(admin_client, app):
    store = _store(app)
    view = store.create_job("API adversarial", "QA", "97201")
    store.db.commit()
    slug = view.slug
    store.db.close()
    cases = [
        ({"provider_id": "external-fixture", "verification_status": "confirmed",
          "measurements": [{"label": "x", "value": "1", "unit": "ft"}]},
         "Unknown fields"),
        ({"provider_id": "external-fixture",
          "measurements": [{"label": "x", "value": "1", "unit": "ft",
                            "verification_status": "confirmed"}]},
         "unknown fields"),
        ({"provider_id": "external-fixture", "measurements": []},
         "non-empty"),
        ({"provider_id": "manual",
          "measurements": [{"label": "x", "value": "1", "unit": "ft"}]},
         "measure page"),
        ({"provider_id": "nope",
          "measurements": [{"label": "x", "value": "1", "unit": "ft"}]},
         "Unknown provider"),
        ({"provider_id": "external-fixture",
          "measurements": [{"label": "x", "value": "1", "unit": "parsec"}]},
         "unit"),
    ]
    for body, match in cases:
        response = _submit(admin_client, slug, body)
        assert response.status_code == 400, body
        assert match.lower() in response.get_json()["error"].lower(), body
    # oversize batch
    big = {"provider_id": "external-fixture", "measurements": [
        {"label": f"m{i}", "value": "1", "unit": "ft"} for i in range(51)]}
    assert _submit(admin_client, slug, big).status_code == 400


def test_api_requires_admin_and_csrf(app, admin_client):
    store = _store(app)
    view = store.create_job("API auth", "QA", "97201")
    store.db.commit()
    slug = view.slug
    store.db.close()
    body = {"provider_id": "external-fixture",
            "measurements": [{"label": "x", "value": "1", "unit": "ft"}]}
    # no CSRF header
    response = admin_client.post(
        f"/api/jobs/{slug}/measurements", data=json.dumps(body),
        headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    # anonymous
    anon = app.test_client()
    seed_csrf(anon)
    response = anon.post(f"/api/jobs/{slug}/measurements",
                         data=json.dumps(body), headers=API_HEADERS)
    assert response.status_code == 302  # redirected to login
    # end user
    _, email, password = make_end_user(app, email="apideny@test.local")
    end_user = app.test_client()
    login(end_user, email=email, password=password)
    seed_csrf(end_user)
    response = end_user.post(f"/api/jobs/{slug}/measurements",
                             data=json.dumps(body), headers=API_HEADERS)
    assert response.status_code == 403
    # unknown job
    response = _submit(admin_client, "no-such-job", body)
    assert response.status_code == 404


def test_import_flow_via_http_and_review(admin_client, app):
    store = _store(app)
    view = store.create_job("HTTP import", "QA", "97201")
    store.db.commit()
    slug = view.slug
    store.db.close()
    response = admin_client.post(
        f"/jobs/{slug}/measure/import",
        data={"json": json.dumps([{"label": "Deck edge", "value": "22",
                                   "unit": "ft"}]), "_csrf": CSRF},
        headers={"HX-Request": "true", "X-CSRF-Token": CSRF})
    assert response.status_code == 200
    assert "Deck edge" in response.get_data(as_text=True)
    bad = admin_client.post(
        f"/jobs/{slug}/measure/import",
        data={"json": "nonsense", "_csrf": CSRF},
        headers={"HX-Request": "true", "X-CSRF-Token": CSRF})
    assert "valid JSON" in bad.get_data(as_text=True)


def test_providers_admin_page(admin_client, app):
    store = _store(app)
    view = store.create_job("Provider page", "QA", "97201")
    store.simulate_scan(view)
    store.db.commit()
    store.db.close()
    html = admin_client.get("/admin/measurement-providers").get_data(as_text=True)
    assert "Simulated room scan" in html
    assert "SIMULATED" in html
    assert "Import measurements" in html
    assert "session" in html


def test_end_user_denied_provider_admin(app):
    _, email, password = make_end_user(app, email="provdeny@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    assert c.get("/admin/measurement-providers").status_code == 403


def test_measurements_persist_with_session_linkage_across_restart(
        app, db_path):
    store = _store(app)
    view = store.create_job("Session restart", "QA", "97201")
    store.simulate_scan(view)
    store.confirm_measurement(view, "wall_a.length")
    slug = view.slug
    store.db.commit()
    store.db.close()
    app.extensions["db_engine"].dispose()
    from webapp import create_app
    app2 = create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
                       "SEED_DEMO": False, "SECRET_KEY": "test",
                       "TESTING": True})
    store2 = DbStore(app2.extensions["session_factory"](),
                     app2.extensions["packs"], app2.extensions["crosswalk"])
    fresh = store2.get(slug)
    by_key = {r.key: r for r in fresh.row.measurements}
    assert by_key["wall_a.length"].verification_status == "confirmed"
    assert by_key["wall_a.length"].capture_session_id is not None
    session = store2.db.query(CaptureSession).filter_by(
        job_id=fresh.row.id).one()
    assert session.provider_id == "sim-roomplan"
    store2.db.close()
    app2.extensions["db_engine"].dispose()


def test_simulated_providers_blocked_from_production_ingestion(app):
    """Security: a production app must reject simulated/dev provider
    submissions even if requested explicitly."""
    store = _store(app)
    view = store.create_job("Prod block", "QA", "97201")
    with pytest.raises(m.MeasurementError, match="not available"):
        m.ingest_submitted(
            store.db, view, provider_id="external-fixture",
            items=[{"label": "x", "value": "1", "unit": "ft"}],
            operator=None, production=True)
    with pytest.raises(m.MeasurementError, match="not available"):
        m.ingest(store.db, store, view, provider_id="sim-roomplan",
                 payload={}, operator=None, production=True)
    store.db.rollback()
    store.db.close()
