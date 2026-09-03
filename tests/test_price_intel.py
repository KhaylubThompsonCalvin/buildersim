"""Price intelligence: observation model, honest comparison rules,
explicit acceptance, provider boundary, authorization, and durability.
All provider data in these tests is unmistakably synthetic; no network
is ever touched."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp import create_app
from webapp.db import utcnow
from webapp.models import (
    BidRevision, MaterialPriceObservation, PriceBookEntry, PriceBookHistory,
    User,
)
from webapp.services import price_intel, pricebook
from webapp.services.price_providers import (
    LowesProvider, OneBuildProvider, BenchmarkProvider,
    ProviderNotConfigured, provider_panel,
)


def _db(app):
    return app.extensions["session_factory"]()


def _seed_entry(app, sku="TEST-2X4", cost="4.10"):
    db = _db(app)
    try:
        pricebook.create_entry(
            db, sku=sku, item="Synthetic test stud", unit="ea", cost=cost,
            supplier="test-supplier", quoted_on=utcnow().date().isoformat(),
            confidence="confirmed")
        db.commit()
    finally:
        db.close()
    return sku


def _observe(app, sku="TEST-2X4", price="3.68", uom="ea", **kwargs):
    db = _db(app)
    try:
        observation = price_intel.record_observation(
            db, item="Synthetic test stud", unit_price=price, uom=uom,
            provider=kwargs.pop("provider", "synthetic-test"),
            sku=sku or "", **kwargs)
        db.commit()
        return observation.public_id
    finally:
        db.close()


# --- comparison rules --------------------------------------------------------

def test_unit_mismatch_is_not_comparable(app):
    _seed_entry(app)
    _observe(app, price="3.68", uom="bundle")
    db = _db(app)
    try:
        entry = db.query(PriceBookEntry).filter_by(sku="TEST-2X4").one()
        rows = db.query(MaterialPriceObservation).all()
        result = price_intel.compare(entry, rows, today=utcnow().date())
        assert result["rows"][0]["level"] == price_intel.NOT_COMPARABLE
        assert "no verified conversion" in result["rows"][0]["reasons"][0]
        assert result["lowest_unit"] is None
    finally:
        db.close()


def test_stale_observation_is_not_comparable(app):
    _seed_entry(app)
    _observe(app, observed_at=utcnow() - timedelta(days=120))
    db = _db(app)
    try:
        entry = db.query(PriceBookEntry).filter_by(sku="TEST-2X4").one()
        rows = db.query(MaterialPriceObservation).all()
        result = price_intel.compare(entry, rows, today=utcnow().date())
        assert result["rows"][0]["level"] == price_intel.NOT_COMPARABLE
        assert "stale" in result["rows"][0]["reasons"][0]
    finally:
        db.close()


def test_missing_delivery_yields_unit_claim_and_named_gap_only(app):
    """The Lowe's example from the spec: $3.68 with unknown delivery may
    be the lowest observed unit price but NEVER a landed-cost winner."""
    _seed_entry(app, cost="4.10")
    _observe(app, price="3.68", availability="in stock")
    db = _db(app)
    try:
        entry = db.query(PriceBookEntry).filter_by(sku="TEST-2X4").one()
        rows = db.query(MaterialPriceObservation).all()
        result = price_intel.compare(entry, rows, today=utcnow().date(),
                                     quantity=Decimal("10"))
        row = result["rows"][0]
        assert row["level"] == price_intel.UNIT_COMPARABLE
        assert "delivery unresolved" in row["gaps"]
        assert result["lowest_unit"]["observation"].unit_price == "3.68"
        assert result["landed_ranking"] is None
        assert "unresolved" in result["landed_blocker"] \
            or "no candidate" in result["landed_blocker"]
    finally:
        db.close()


def test_landed_ranking_requires_quantity(app):
    _seed_entry(app)
    _observe(app, price="3.68", delivery_cost="25.00", fees="0.00")
    db = _db(app)
    try:
        entry = db.query(PriceBookEntry).filter_by(sku="TEST-2X4").one()
        rows = db.query(MaterialPriceObservation).all()
        result = price_intel.compare(entry, rows, today=utcnow().date())
        assert result["landed_ranking"] is None
        assert "no quantity" in result["landed_blocker"]
    finally:
        db.close()


def test_true_landed_comparison_ranks_correctly(app):
    """Cheaper unit price loses on landed cost when its delivery is
    expensive: exactly the trap the trust rule exists to prevent."""
    _seed_entry(app)
    _observe(app, price="3.68", delivery_cost="80.00", fees="0.00",
             provider="synthetic-a")
    _observe(app, price="4.00", delivery_cost="10.00", fees="0.00",
             provider="synthetic-b")
    db = _db(app)
    try:
        entry = db.query(PriceBookEntry).filter_by(sku="TEST-2X4").one()
        rows = db.query(MaterialPriceObservation).all()
        result = price_intel.compare(entry, rows, today=utcnow().date(),
                                     quantity=Decimal("10"))
        ranking = result["landed_ranking"]
        assert ranking is not None
        # a: 36.80 + 80 = 116.80; b: 40.00 + 10 = 50.00
        assert ranking[0]["observation"].provider == "synthetic-b"
        assert str(ranking[0]["landed_total"]) == "50.00"
        # the unit-price winner is still a, honestly labeled as unit-only
        assert result["lowest_unit"]["observation"].provider == "synthetic-a"
    finally:
        db.close()


def test_mixed_known_and_unknown_delivery_blocks_landed_claim(app):
    _seed_entry(app)
    _observe(app, price="3.68", provider="synthetic-a")  # delivery unknown
    _observe(app, price="4.00", delivery_cost="10.00", fees="0.00",
             provider="synthetic-b")
    db = _db(app)
    try:
        entry = db.query(PriceBookEntry).filter_by(sku="TEST-2X4").one()
        rows = db.query(MaterialPriceObservation).all()
        result = price_intel.compare(entry, rows, today=utcnow().date(),
                                     quantity=Decimal("10"))
        assert result["landed_ranking"] is None
        assert "unresolved delivery or fees" in result["landed_blocker"]
    finally:
        db.close()


def test_delta_analytics_only_from_real_values(app):
    _seed_entry(app, cost="4.00")
    _observe(app, price="3.68")
    db = _db(app)
    try:
        entry = db.query(PriceBookEntry).filter_by(sku="TEST-2X4").one()
        rows = db.query(MaterialPriceObservation).all()
        result = price_intel.compare(entry, rows, today=utcnow().date())
        assert str(result["delta_vs_book"]) == "-8.0"
        assert result["source_count"] == 1
    finally:
        db.close()


# --- observation validation --------------------------------------------------

def test_observation_never_zero_fills_and_validates(app):
    db = _db(app)
    try:
        with pytest.raises(price_intel.PriceIntelError):
            price_intel.record_observation(db, item="x", unit_price="",
                                           uom="ea")
        with pytest.raises(price_intel.PriceIntelError):
            price_intel.record_observation(db, item="x", unit_price="-1",
                                           uom="ea")
        with pytest.raises(price_intel.PriceIntelError):
            price_intel.record_observation(
                db, item="x", unit_price="1", uom="ea",
                source_url="javascript:alert(1)")
        observation = price_intel.record_observation(
            db, item="x", unit_price="1.00", uom="ea")
        assert observation.delivery_cost is None  # gap, not zero
        assert observation.fees is None
        assert observation.availability is None
    finally:
        db.close()


# --- providers ---------------------------------------------------------------

def test_external_providers_refuse_without_credentials(monkeypatch):
    for var in (LowesProvider.ENV_KEYS + OneBuildProvider.ENV_KEYS
                + BenchmarkProvider.ENV_KEYS):
        monkeypatch.delenv(var, raising=False)
    for provider in (LowesProvider(), OneBuildProvider(),
                     BenchmarkProvider()):
        assert provider.info.configured is False
        with pytest.raises(ProviderNotConfigured):
            provider.search("stud", "97201")
        with pytest.raises(ProviderNotConfigured):
            provider.quote("ref-1")


def test_provider_panel_is_honest(monkeypatch):
    for var in (LowesProvider.ENV_KEYS + OneBuildProvider.ENV_KEYS
                + BenchmarkProvider.ENV_KEYS):
        monkeypatch.delenv(var, raising=False)
    panel = {p.id: p for p in provider_panel()}
    assert panel["internal"].status == "Active"
    assert panel["supplier_csv"].status == "Active"
    assert "Not configured" in panel["lowes"].status
    assert "Owner decision required" in panel["onebuild"].status
    assert "never a purchase price" in panel["benchmark"].status


# --- acceptance --------------------------------------------------------------

def test_accept_updates_book_with_history_and_lineage(app, admin_client):
    sku = _seed_entry(app, cost="4.10")
    public_id = _observe(app, price="3.68", provider="synthetic-test")
    response = admin_client.post(
        f"/price-intelligence/observations/{public_id}/accept",
        data={"_csrf": CSRF})
    assert response.status_code == 302
    db = _db(app)
    try:
        entry = db.query(PriceBookEntry).filter_by(sku=sku).one()
        assert entry.cost == "3.68"
        assert entry.supplier == "synthetic-test"
        assert entry.confidence == "confirmed"
        history = db.query(PriceBookHistory).filter_by(sku=sku).all()
        assert any(h.cost == "4.10" for h in history)  # prior preserved
        observation = db.query(MaterialPriceObservation).one()
        assert observation.accepted_at is not None
        # replay refused
    finally:
        db.close()
    replay = admin_client.post(
        f"/price-intelligence/observations/{public_id}/accept",
        data={"_csrf": CSRF})
    assert replay.status_code == 400


def test_accept_never_touches_sealed_revisions(app, admin_client):
    db = _db(app)
    try:
        before = [(r.id, r.total) for r in db.query(BidRevision).all()]
    finally:
        db.close()
    sku = _seed_entry(app)
    public_id = _observe(app)
    admin_client.post(
        f"/price-intelligence/observations/{public_id}/accept",
        data={"_csrf": CSRF})
    db = _db(app)
    try:
        after = [(r.id, r.total) for r in db.query(BidRevision).all()]
        assert after == before  # no auto-reprice, ever
    finally:
        db.close()


def test_accept_requires_sku_link(app, admin_client):
    public_id = _observe(app, sku=None)
    response = admin_client.post(
        f"/price-intelligence/observations/{public_id}/accept",
        data={"_csrf": CSRF})
    assert response.status_code == 400


# --- CSV integration ---------------------------------------------------------

def test_csv_import_records_accepted_observations(app, admin_client):
    csv_text = ("sku,item,unit,cost,supplier,quoted_on,confidence\n"
                "CSV-1,Test item,ea,2.50,acme,2026-09-01,confirmed\n"
                "CSV-2,Seed only,ea,,,,seed\n")
    db = _db(app)
    try:
        result = pricebook.import_csv(db, csv_text)
        db.commit()
        assert result["created"] == 2 and not result["errors"]
        observations = db.query(MaterialPriceObservation).all()
        assert len(observations) == 1  # cost-less row records nothing
        observation = observations[0]
        assert observation.provider == "supplier_csv"
        assert observation.sku == "CSV-1"
        assert observation.accepted_at is not None  # it DID enter the book
        # book behavior preserved: both rows landed as before
        assert db.query(PriceBookEntry).filter_by(sku="CSV-1").one().cost \
            == "2.50"
        assert db.query(PriceBookEntry).filter_by(sku="CSV-2").one() \
            .confidence == "seed"
    finally:
        db.close()


# --- authorization and safety ------------------------------------------------

def test_end_user_locked_out_everywhere(app):
    sku = _seed_entry(app)
    public_id = _observe(app)
    client = app.test_client()
    _uid, email, password = make_end_user(app)
    login(client, email=email, password=password)
    seed_csrf(client)
    assert client.get("/price-intelligence/").status_code == 403
    assert client.get(f"/price-intelligence/{sku}").status_code == 403
    assert client.post("/price-intelligence/observations",
                       data={"item": "x", "unit_price": "1", "uom": "ea",
                             "_csrf": CSRF}).status_code == 403
    assert client.post(
        f"/price-intelligence/observations/{public_id}/accept",
        data={"_csrf": CSRF}).status_code == 403


def test_unauthenticated_redirected_and_csrf_enforced(app, admin_client):
    client = app.test_client()
    assert client.get("/price-intelligence/").status_code == 302
    response = admin_client.post(
        "/price-intelligence/observations",
        data={"item": "x", "unit_price": "1", "uom": "ea"})  # no CSRF
    assert response.status_code == 400


def test_observation_content_renders_escaped(app, admin_client):
    sku = _seed_entry(app)
    _observe(app, provider="<script>alert(1)</script>",
             note="<img src=x onerror=alert(1)>")
    page = admin_client.get(f"/price-intelligence/{sku}")
    html = page.get_data(as_text=True)
    # live tags absent; the text is present only in escaped, inert form
    assert "<script>alert" not in html
    assert "<img src=x" not in html
    assert "&lt;script&gt;" in html


def test_admin_page_renders_with_gaps_and_labels(app, admin_client):
    sku = _seed_entry(app, cost="4.10")
    _observe(app, price="3.68", availability="in stock")
    html = admin_client.get(
        f"/price-intelligence/{sku}?qty=10").get_data(as_text=True)
    assert "Lowest observed comparable unit price" in html
    assert "3.68" in html
    assert "delivery unresolved" in html
    assert "landed" in html.lower()
    assert "Accept into Price Book" in html
    html = admin_client.get("/price-intelligence/").get_data(as_text=True)
    assert "Not configured" in html and "Owner decision required" in html


# --- durability --------------------------------------------------------------

def test_observations_survive_restart(app, db_path):
    _seed_entry(app)
    _observe(app, price="3.68")
    app.extensions["db_engine"].dispose()
    fresh = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "DEMO_MODE": True, "SECRET_KEY": "test",
        "TESTING": True})
    try:
        db = fresh.extensions["session_factory"]()
        try:
            observation = db.query(MaterialPriceObservation).one()
            assert observation.unit_price == "3.68"
            assert observation.delivery_cost is None  # gap survived as gap
        finally:
            db.close()
    finally:
        fresh.extensions["db_engine"].dispose()
