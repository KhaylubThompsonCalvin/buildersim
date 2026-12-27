"""Material identity, cautious cross-source matching, explainability,
and the action dashboard. Every fixture is unmistakably synthetic;
false comparisons must be blocked."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.db import utcnow
from webapp.models import MaterialPriceObservation, PriceBookEntry
from webapp.services import price_intel, pricebook


def _db(app):
    return app.extensions["session_factory"]()


def _entry(db, sku="SYN-STUD", item="Synthetic stud 2x4x96 KD SPF",
           unit="ea", cost="4.10"):
    return pricebook.create_entry(
        db, sku=sku, item=item, unit=unit, cost=cost, supplier="syn",
        quoted_on=utcnow().date().isoformat(), confidence="confirmed")


def _obs(db, **kwargs):
    defaults = dict(item="Synthetic stud 2x4x96 KD SPF", unit_price="3.68",
                    uom="ea", provider="synthetic-test")
    defaults.update(kwargs)
    return price_intel.record_observation(db, **defaults)


# --- identity metadata and matching ------------------------------------------

def test_exact_match_via_supplier_reference(app):
    db = _db(app)
    try:
        _entry(db)
        observation = _obs(db, provider_ref="SYN-STUD")
        suggestions = price_intel.suggest_matches(db, observation)
        assert suggestions and suggestions[0]["level"] == "EXACT"
        assert "supplier reference" in suggestions[0]["basis"]
    finally:
        db.close()


def test_exact_match_via_upc_of_confirmed_observation(app):
    db = _db(app)
    try:
        _entry(db)
        _obs(db, sku="SYN-STUD", upc="000000000001")  # confirmed identity
        candidate = _obs(db, upc="000000000001",
                         provider="synthetic-lowes-shaped")
        suggestions = price_intel.suggest_matches(db, candidate)
        assert suggestions[0]["level"] == "EXACT"
        assert "UPC" in suggestions[0]["basis"]
    finally:
        db.close()


def test_strong_match_needs_brand_uom_and_pack(app):
    db = _db(app)
    try:
        _entry(db)
        _obs(db, sku="SYN-STUD", brand="SynBrand", pack_quantity="1")
        candidate = _obs(db, brand="SynBrand", pack_quantity="1",
                         item="different words entirely")
        suggestions = price_intel.suggest_matches(db, candidate)
        assert suggestions[0]["level"] == "STRONG"
    finally:
        db.close()


def test_similar_description_is_only_possible(app):
    db = _db(app)
    try:
        _entry(db)
        candidate = _obs(db, item="Synthetic stud 2x4x96 KD")
        suggestions = price_intel.suggest_matches(db, candidate)
        assert suggestions and suggestions[0]["level"] == "POSSIBLE"
        assert "human review" in suggestions[0]["basis"]
    finally:
        db.close()


def test_different_grade_or_length_is_not_falsely_matched(app):
    """'2x4' alone must not match a different grade/length/pack item."""
    db = _db(app)
    try:
        _entry(db)  # 2x4x96 KD SPF
        candidate = _obs(
            db, item="Synthetic beam 4x12x240 structural select doug fir")
        assert price_intel.suggest_matches(db, candidate) == []
        pack = _obs(db, item="Synthetic stud 2x4x96 KD SPF bundle of 294",
                    uom="bundle")
        # description overlaps but the unit differs: no POSSIBLE match
        assert price_intel.suggest_matches(db, pack) == []
    finally:
        db.close()


def test_unlinked_observations_never_enter_comparison(app):
    db = _db(app)
    try:
        entry = _entry(db)
        _obs(db)  # unlinked (no sku)
        linked_rows = (db.query(MaterialPriceObservation)
                       .filter_by(sku=entry.sku).all())
        assert linked_rows == []
        result = price_intel.compare(entry, linked_rows,
                                     today=utcnow().date())
        assert result["lowest_unit"] is None
    finally:
        db.close()


def test_link_is_explicit_and_single_shot(app, admin_client):
    db = _db(app)
    try:
        _entry(db)
        observation = _obs(db)
        public_id = observation.public_id
        db.commit()
    finally:
        db.close()
    response = admin_client.post(
        f"/price-intelligence/observations/{public_id}/link",
        data={"sku": "SYN-STUD", "_csrf": CSRF})
    assert response.status_code == 302
    db = _db(app)
    try:
        observation = (db.query(MaterialPriceObservation)
                       .filter_by(public_id=public_id).one())
        assert observation.sku == "SYN-STUD"
    finally:
        db.close()
    # relink refused; unknown sku refused
    assert admin_client.post(
        f"/price-intelligence/observations/{public_id}/link",
        data={"sku": "SYN-STUD", "_csrf": CSRF}).status_code == 400


def test_link_rejects_unknown_sku_and_end_user(app, admin_client):
    db = _db(app)
    try:
        observation = _obs(db)
        public_id = observation.public_id
        db.commit()
    finally:
        db.close()
    assert admin_client.post(
        f"/price-intelligence/observations/{public_id}/link",
        data={"sku": "NO-SUCH", "_csrf": CSRF}).status_code == 400
    client = app.test_client()
    _uid, email, password = make_end_user(app)
    login(client, email=email, password=password)
    seed_csrf(client)
    assert client.post(
        f"/price-intelligence/observations/{public_id}/link",
        data={"sku": "SYN-STUD", "_csrf": CSRF}).status_code == 403


# --- explainability ----------------------------------------------------------

def test_why_this_price_is_deterministic_and_names_gaps(app):
    db = _db(app)
    try:
        entry = _entry(db)
        _obs(db, sku="SYN-STUD", provider="supplier_csv",
             provider_ref="SYN-STUD", availability="in stock")
        rows = (db.query(MaterialPriceObservation)
                .filter_by(sku="SYN-STUD").all())
        result = price_intel.compare(entry, rows, today=utcnow().date())
        why = " ".join(result["rows"][0]["why"])
        assert "supplier CSV import" in why
        assert "supplier's own SKU" in why
        assert "Delivery is unknown" in why
        assert "cannot declare the cheapest delivered cost" in why
    finally:
        db.close()


def test_why_renders_on_the_detail_page(app, admin_client):
    db = _db(app)
    try:
        _entry(db)
        _obs(db, sku="SYN-STUD")
        db.commit()
    finally:
        db.close()
    html = admin_client.get(
        "/price-intelligence/SYN-STUD").get_data(as_text=True)
    assert "Why this price?" in html
    assert "Delivery is unknown" in html


def test_future_provider_shaped_fixtures_flow_through(app):
    """Synthetic Lowe's-shaped and 1build-shaped observations exercise
    the same honest pipeline; nothing about them is real."""
    db = _db(app)
    try:
        entry = _entry(db)
        _obs(db, sku="SYN-STUD", provider="synthetic-lowes-shaped",
             provider_ref="SYNTH-ITEM-1", location_zip="97201",
             availability="in stock at synthetic store",
             brand="SynBrand", model_number="SYN-96")
        _obs(db, sku="SYN-STUD", provider="synthetic-1build-shaped",
             unit_price="4.02", location_zip="97201")
        rows = (db.query(MaterialPriceObservation)
                .filter_by(sku="SYN-STUD").all())
        result = price_intel.compare(entry, rows, today=utcnow().date())
        assert result["source_count"] == 2
        assert result["lowest_unit"]["observation"].provider \
            == "synthetic-lowes-shaped"
        assert result["landed_ranking"] is None  # freight unknown
    finally:
        db.close()


def test_expired_quote_fixture_blocked(app):
    db = _db(app)
    try:
        entry = _entry(db)
        _obs(db, sku="SYN-STUD", observed_at=utcnow())
        expired = _obs(db, sku="SYN-STUD", unit_price="3.00")
        expired.valid_until = (utcnow() - timedelta(days=1)).date()
        db.flush()
        rows = (db.query(MaterialPriceObservation)
                .filter_by(sku="SYN-STUD").all())
        result = price_intel.compare(entry, rows, today=utcnow().date())
        expired_row = next(r for r in result["rows"]
                           if r["observation"].unit_price == "3.00")
        assert expired_row["level"] == price_intel.NOT_COMPARABLE
        assert any("expired" in reason
                   for reason in expired_row["reasons"])
        # the cheap-but-expired quote cannot become the winner
        assert result["lowest_unit"]["observation"].unit_price != "3.00"
    finally:
        db.close()


# --- action dashboard --------------------------------------------------------

def test_dashboard_signals_from_real_data_only(app, admin_client):
    db = _db(app)                 # the seeded quotes carry a fixed date: make them fresh on any calendar day
    from webapp.db import local_date
    from webapp.models import PriceBookEntry
    for entry in db.query(PriceBookEntry).all():
        entry.quoted_on = local_date()
    db.commit()
    db.close()
    html = admin_client.get("/").get_data(as_text=True)
    # nothing scheduled, no messages, fresh prices: no fabricated counts
    assert "scheduled today" not in html
    assert "awaiting your reply" not in html
    assert "old enough to check again" not in html
    db = _db(app)
    try:
        from webapp.models import Message, ScheduleBlock, Job, User
        customer = User(email="dash@x.test", role="end_user",
                        status="active")
        db.add(customer)
        db.flush()
        db.add(Message(user_id=customer.id, kind="custom", subject="",
                       body="ping", created_by_id=customer.id))
        job = db.query(Job).first()
        db.add(ScheduleBlock(job_id=job.id, work_date=__import__("webapp.db", fromlist=["local_date"]).local_date(),  # the business day, not UTC (2026-10-20)
                             status="planned"))
        db.commit()
    finally:
        db.close()
    html = admin_client.get("/").get_data(as_text=True)
    assert "1 work block scheduled today" in html
    assert "1 customer message awaiting your reply" in html
    assert "Next actions" in html


def test_dashboard_stale_price_signal(app, admin_client):
    db = _db(app)
    try:
        pricebook.create_entry(
            db, sku="OLD-1", item="Old synthetic", unit="ea", cost="1.00",
            supplier="syn",
            quoted_on=(utcnow().date() - timedelta(days=200)).isoformat(),
            confidence="confirmed")
        db.commit()
    finally:
        db.close()
    html = admin_client.get("/").get_data(as_text=True)
    assert "old enough to check again" in html
    assert "Review prices" in html


def test_admin_reply_clears_awaiting_signal(app, admin_client):
    db = _db(app)
    try:
        from webapp.models import Message, User
        customer = User(email="dash2@x.test", role="end_user",
                        status="active")
        db.add(customer)
        db.flush()
        admin = db.query(User).filter_by(role="admin").first()
        db.add(Message(user_id=customer.id, kind="custom", subject="",
                       body="q", created_by_id=customer.id))
        db.add(Message(user_id=customer.id, kind="custom", subject="re",
                       body="a", created_by_id=admin.id))
        db.commit()
    finally:
        db.close()
    html = admin_client.get("/").get_data(as_text=True)
    assert "awaiting your reply" not in html
