"""Provider ingestion pipeline and validation harness: parsing honesty,
normalization safety, raw-evidence sanitization, failure categories,
health diagnostics, and authorization. No network is ever touched;
every payload is unmistakably synthetic."""
from __future__ import annotations

import json
import pathlib

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.db import utcnow
from webapp.models import (
    MaterialPriceObservation, PriceBookEntry, PriceBookHistory,
    ProviderEvent,
)
from webapp.services import provider_ingest as ingest

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "onebuild" / \
    "sample_response.json"


def _payload():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _db(app):
    return app.extensions["session_factory"]()


# --- parsing -----------------------------------------------------------------

def test_parse_covers_the_fixture_matrix():
    parsed, errors = ingest.parse_onebuild_response(_payload())
    # 8 items: labor filtered, missing rate skipped, duplicate skipped
    assert len(parsed) == 5
    joined = " ".join(errors)
    assert "filtered" in joined and "materials only" in joined
    assert "rate missing" in joined and "never zero-filled" in joined
    assert "duplicate provider item" in joined
    refs = [p.provider_ref for p in parsed]
    assert refs == ["SYN-1B-001", "SYN-1B-002", "SYN-1B-003",
                    "SYN-1B-004", "SYN-1B-007"]
    # unexpected fields never break parsing
    assert parsed[-1].description.startswith("SYNTHETIC board foot")


def test_parse_malformed_responses_are_named_never_crashes():
    for payload, expected in (
            ("not json object", "not a JSON object"),
            ({}, "no items collection"),
            ({"items": "nope"}, "items is not a list"),
            ({"items": [42]}, "not an object")):
        parsed, errors = ingest.parse_onebuild_response(payload)
        assert parsed == []or errors
        assert any(expected in e for e in errors), (payload, errors)


def test_uom_normalization_never_converts():
    assert ingest.normalize_uom("EA") == ("ea", [])
    assert ingest.normalize_uom("Each") == ("ea", [])
    kept, warnings = ingest.normalize_uom("BF")
    assert kept == "BF"
    assert "no conversion attempted" in warnings[0]


# --- ingestion ---------------------------------------------------------------

def test_ingest_creates_unlinked_observations_with_evidence(app):
    db = _db(app)
    try:
        parsed, _errors = ingest.parse_onebuild_response(_payload())
        observations, warnings = ingest.ingest_parsed_items(
            db, parsed, provider="onebuild-synthetic")
        db.commit()
        assert len(observations) == 5
        for o in observations:
            assert o.sku is None            # UNLINKED: not comparable
            assert o.provider == "onebuild-synthetic"
            assert o.delivery_cost is None  # gap, never zero
            assert o.raw_evidence_json and o.evidence_sha256
            snapshot = json.loads(o.raw_evidence_json)
            assert "unexpectedField" not in snapshot  # allowlist only
            assert "SYNTHETIC" in o.note
        assert any("no conversion attempted" in w for w in warnings)
        # book untouched by ingestion
        assert db.query(PriceBookHistory).count() == 0
    finally:
        db.close()


def test_evidence_is_sanitized_and_bounded():
    item = {"id": "X", "name": "SYNTHETIC", "rate": "1.23",
            "Authorization": "Bearer topsecret", "cookie": "nope",
            "apiKey": "secret-value", "name2": "x" * 100000}
    encoded, digest = ingest.sanitize_evidence(item)
    assert "topsecret" not in encoded
    assert "secret-value" not in encoded
    assert "cookie" not in encoded
    assert len(encoded) <= ingest.MAX_EVIDENCE_BYTES
    assert len(digest) == 64


# --- harness routes ----------------------------------------------------------

def test_validate_page_shows_honest_health(app, admin_client):
    html = admin_client.get(
        "/price-intelligence/providers/validate").get_data(as_text=True)
    assert "Provider health" in html
    assert "Not configured" in html            # lowes/1build honest
    assert "Owner decision required" in html
    assert "DEVELOPMENT ONLY" in html          # playback marked


def test_validate_unconfigured_provider_refuses_and_records(app,
                                                            admin_client):
    response = admin_client.post(
        "/price-intelligence/providers/validate",
        data={"provider": "onebuild", "query": "synthetic stud",
              "zip": "97201", "_csrf": CSRF})
    html = response.get_data(as_text=True)
    assert "not configured" in html.lower()
    assert "No live request was made" in html
    db = _db(app)
    try:
        event = db.query(ProviderEvent).order_by(
            ProviderEvent.id.desc()).first()
        assert event.provider == "onebuild"
        assert event.kind == "failure"
        assert event.category == "not_configured"
        assert db.query(MaterialPriceObservation).count() == 0
    finally:
        db.close()


def test_validate_rejects_unknown_provider(admin_client):
    assert admin_client.post(
        "/price-intelligence/providers/validate",
        data={"provider": "evil", "_csrf": CSRF}).status_code == 400


def test_playback_runs_pipeline_and_labels_synthetic(app, admin_client):
    response = admin_client.post(
        "/price-intelligence/providers/validate/playback",
        data={"_csrf": CSRF})
    html = response.get_data(as_text=True)
    assert "Synthetic playback complete" in html
    assert "not real prices" in html
    assert "SYNTHETIC" in html
    assert "Raw source evidence" in html
    assert "rejected with named reasons" in html
    db = _db(app)
    try:
        rows = db.query(MaterialPriceObservation).all()
        assert len(rows) == 5
        assert all(r.provider == "onebuild-synthetic" for r in rows)
        event = (db.query(ProviderEvent)
                 .filter_by(kind="success").one())
        assert event.category == "fixture_playback"
        # the book never moved
        assert db.query(PriceBookHistory).count() == 0
    finally:
        db.close()


def test_playback_hidden_in_production_mode(db_path, monkeypatch):
    monkeypatch.setenv("BUILDERSIM_ENV", "production")
    monkeypatch.setenv("BUILDERSIM_TRUSTED_HOSTS", "localhost")
    monkeypatch.setenv("BUILDERSIM_EMAIL_PROVIDER", "smtp")
    monkeypatch.setenv("BUILDERSIM_SMTP_HOST", "smtp.example")
    monkeypatch.setenv("BUILDERSIM_SMTP_SENDER", "a@b.example")
    from webapp import create_app
    app = create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
                      "SECRET_KEY": "t", "TESTING": True,
                      "EMAIL_PROVIDER": "smtp", "SERVER_NAME": None})
    try:
        client = app.test_client()
        login(client)
        seed_csrf(client)
        assert client.post(
            "/price-intelligence/providers/validate/playback",
            data={"_csrf": CSRF}).status_code == 404
        html = client.get(
            "/price-intelligence/providers/validate").get_data(as_text=True)
        assert "DEVELOPMENT ONLY" not in html
    finally:
        app.extensions["db_engine"].dispose()


def test_end_user_and_unauthenticated_blocked(app):
    client = app.test_client()
    assert client.get(
        "/price-intelligence/providers/validate").status_code == 302
    _uid, email, password = make_end_user(app)
    login(client, email=email, password=password)
    seed_csrf(client)
    assert client.get(
        "/price-intelligence/providers/validate").status_code == 403
    assert client.post(
        "/price-intelligence/providers/validate",
        data={"provider": "onebuild", "_csrf": CSRF}).status_code == 403
    assert client.post(
        "/price-intelligence/providers/validate/playback",
        data={"_csrf": CSRF}).status_code == 403


def test_health_never_leaks_environment_values(app, admin_client,
                                               monkeypatch):
    monkeypatch.setenv("BUILDERSIM_1BUILD_API_KEY", "sk-super-secret-123")
    html = admin_client.get(
        "/price-intelligence/providers/validate").get_data(as_text=True)
    assert "sk-super-secret-123" not in html


# --- disagreement explainer (cross-source) -----------------------------------

def test_disagreement_explainer_names_conflicts(app):
    from webapp.services import price_intel, pricebook
    db = _db(app)
    try:
        entry = pricebook.create_entry(
            db, sku="SYN-DIS", item="Synthetic disagreement item",
            unit="ea", cost="3.82", supplier="syn",
            quoted_on=utcnow().date().isoformat(), confidence="confirmed")
        price_intel.record_observation(
            db, item="Synthetic disagreement item", unit_price="3.74",
            uom="ea", provider="supplier_csv", sku="SYN-DIS",
            model_number="SYN-A")
        price_intel.record_observation(
            db, item="Synthetic disagreement item", unit_price="3.68",
            uom="ea", provider="onebuild-synthetic", sku="SYN-DIS",
            model_number="SYN-B")
        rows = (db.query(MaterialPriceObservation)
                .filter_by(sku="SYN-DIS").all())
        result = price_intel.compare(entry, rows, today=utcnow().date())
        text = " ".join(result["disagreement"])
        assert "These sources disagree." in text
        assert "difference of 0.06" in text
        assert "model numbers differ" in text
        assert "delivery is unresolved" in text
        assert "cannot call either the lowest landed cost" in text
    finally:
        db.close()


def test_no_disagreement_for_single_source(app):
    from webapp.services import price_intel, pricebook
    db = _db(app)
    try:
        entry = pricebook.create_entry(
            db, sku="SYN-ONE", item="Single source item", unit="ea",
            cost="1.00", supplier="syn",
            quoted_on=utcnow().date().isoformat(), confidence="confirmed")
        price_intel.record_observation(
            db, item="Single source item", unit_price="0.90", uom="ea",
            provider="supplier_csv", sku="SYN-ONE")
        rows = (db.query(MaterialPriceObservation)
                .filter_by(sku="SYN-ONE").all())
        result = price_intel.compare(entry, rows, today=utcnow().date())
        assert result["disagreement"] == []
    finally:
        db.close()
