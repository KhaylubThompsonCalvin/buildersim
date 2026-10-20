"""Market index context (2026-10-14): how far the market moved since a price was quoted.

REQ-M1 A published price index (BLS PPI construction materials, series WPUSI012011, read as
       the FRED CSV) can be imported from a file; every observation keeps its series, date,
       value, source, the file's SHA-256, who imported it and when. Importing the same file
       twice changes nothing (idempotent); a bad header or a non-numeric value is refused.
REQ-M2 For a material line with a quote date, the estimate shows the index change from the
       quote month to the latest observation, with the series and both months named. When the
       index has no observation for the quote month, the line shows a named gap, never a number.
REQ-M3 The context is display only: no price, extended value, total, or sealed revision changes,
       and nothing about it reaches the customer proposal.
REQ-M4 The owner CLI can import the file (so a scheduled download can feed it without the UI).
Evidence: FRED series page and CSV read on 2026-10-14 (Aug 2026 = 375.908, index 1982=100, NSA,
source BLS); the repo's own rule that the engine never forecasts or mutates the book.
The fixture holds the eight 2026 observations copied from the FRED CSV on 2026-10-14.
"""
from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from engine.market_index import IndexPoint, drift, parse_fred_csv
from tests.conftest import CSRF
from webapp.models import MarketIndexObservation
from webapp.services import market_index
from webapp.services.jobs import DbStore

FIXTURE = Path(__file__).parent / "fixtures" / "fred_WPUSI012011_2026.csv"
SERIES = "WPUSI012011"


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def _points():
    return [IndexPoint(date(2026, 6, 1), Decimal("368.959")),
            IndexPoint(date(2026, 7, 1), Decimal("374.866")),
            IndexPoint(date(2026, 8, 1), Decimal("375.908"))]


# --- engine: pure arithmetic, no web, no database -------------------------------

def test_drift_from_the_quote_month_to_the_latest_observation():
    d = drift(_points(), quoted_on=date(2026, 6, 15))
    assert d.from_month == date(2026, 6, 1) and d.to_month == date(2026, 8, 1)
    assert d.from_value == Decimal("368.959") and d.to_value == Decimal("375.908")
    assert d.pct_change == Decimal("1.9")


def test_drift_is_zero_when_quoted_in_the_latest_month():
    assert drift(_points(), quoted_on=date(2026, 8, 20)).pct_change == Decimal("0.0")


def test_drift_is_a_named_gap_when_the_quote_month_has_no_observation():
    assert drift(_points(), quoted_on=date(2025, 12, 3)) is None
    assert drift([], quoted_on=date(2026, 6, 1)) is None


def test_parse_fred_csv_reads_dates_and_decimals_and_skips_missing_dots():
    text = "observation_date,WPUSI012011\n2026-07-01,374.866\n2026-08-01,.\n"
    points, skipped = parse_fred_csv(text, SERIES)
    assert points == [IndexPoint(date(2026, 7, 1), Decimal("374.866"))] and skipped == 1


@pytest.mark.parametrize("text", [
    "date,value\n2026-07-01,374.866\n",                 # wrong header
    "observation_date,WPUSI012011\n2026-07-01,abc\n",   # not a number
    "observation_date,WPUSI012011\n07/01/2026,374.866\n",  # not ISO
])
def test_parse_fred_csv_refuses_bad_input(text):
    with pytest.raises(ValueError):
        parse_fred_csv(text, SERIES)


# --- REQ-M1: import with provenance, idempotent ----------------------------------

def test_import_keeps_provenance_and_is_idempotent(app):
    store = _store(app)
    text = FIXTURE.read_text(encoding="utf-8")
    report = market_index.import_csv(store.db, text, series_id=SERIES,
                                     source_url="https://fred.stlouisfed.org/series/WPUSI012011",
                                     file_name="fred_WPUSI012011_2026.csv")
    store.db.commit()
    assert report["created"] == 8 and report["unchanged"] == 0
    row = store.db.query(MarketIndexObservation).filter_by(
        series_id=SERIES, observation_date=date(2026, 8, 1)).one()
    assert row.value == "375.908" and row.source == "fred:WPUSI012011"
    assert row.file_sha256 == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert row.imported_at is not None
    again = market_index.import_csv(store.db, text, series_id=SERIES, source_url=None, file_name="x.csv")
    store.db.commit()
    assert again["created"] == 0 and again["unchanged"] == 8
    assert store.db.query(MarketIndexObservation).count() == 8


def test_import_refuses_an_unknown_series(app):
    with pytest.raises(market_index.MarketIndexError):
        market_index.import_csv(_store(app).db, "observation_date,XYZ\n2026-01-01,1\n",
                                series_id="XYZ", source_url=None, file_name="x.csv")


def test_status_names_the_gap_before_any_import(app):
    s = market_index.status(_store(app).db, SERIES)
    assert s["count"] == 0 and s["latest"] is None and "no observations" in s["gap"]


# --- REQ-M2 and REQ-M3: the estimate shows context, changes nothing ---------------

def _load(app, admin_client):
    with FIXTURE.open("rb") as fh:
        response = admin_client.post("/price-book/market-index/import",
                                     data={"_csrf": CSRF, "file": (fh, "fred.csv")},
                                     content_type="multipart/form-data")
    assert response.status_code == 200, response.get_data(as_text=True)[:300]
    return response


def test_estimate_is_silent_before_the_index_is_loaded(admin_client):
    html = admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert "Market context" not in html


def test_estimate_shows_the_index_change_since_the_quote_month(app, admin_client):
    before = _store(app).get("deck-ngo")
    _load(app, admin_client)
    view = _store(app).get("deck-ngo")
    ctx = market_index.job_context(_store(app).db, view)
    assert ctx.series_label.startswith("Construction materials")
    quoted_aug = [l for l in ctx.lines if l.quoted_on == date(2026, 8, 1)]
    assert quoted_aug and quoted_aug[0].drift.pct_change == Decimal("0.0")  # demo quotes are Aug 2026
    assert view.rollup.total == before.rollup.total                      # REQ-M3: nothing repriced
    html = admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert "Market context" in html and "WPUSI012011" in html and "Aug 2026 = 375.908" in html
    assert "Prices on this estimate are not changed" in html
    # A June quote (same cost, older date) shows the index change since June on both pages.
    store = _store(app)
    from webapp.models import PriceBookEntry
    from webapp.services import pricebook
    e = store.db.query(PriceBookEntry).filter_by(sku="NAILS-16D").one()
    pricebook.update_entry(store.db, e.sku, item=e.item, unit=e.unit, cost=e.cost,
                           supplier=e.supplier, quoted_on="2026-06-15", confidence="confirmed")
    store.db.commit()
    admin_client.post("/jobs/deck-ngo/reprice", data={"_csrf": CSRF})
    html = admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert "+1.9%" in html and "(Jun 2026)" in html
    lineage = admin_client.get("/jobs/deck-ngo/lineage").get_data(as_text=True)
    assert "+1.9% since Jun 2026" in lineage and "Market since quote" in lineage


def test_a_quote_older_than_the_index_shows_a_gap_not_a_number(app, admin_client):
    _load(app, admin_client)
    store = _store(app)
    from webapp.models import PriceBookEntry
    from webapp.services import pricebook
    e = store.db.query(PriceBookEntry).filter_by(sku="NAILS-16D").one()
    pricebook.update_entry(store.db, e.sku, item=e.item, unit=e.unit, cost=e.cost,
                           supplier=e.supplier, quoted_on="2025-11-02", confidence="confirmed")
    store.db.commit()
    admin_client.post("/jobs/deck-ngo/reprice", data={"_csrf": CSRF})
    lineage = admin_client.get("/jobs/deck-ngo/lineage").get_data(as_text=True)
    assert "no index observation for Nov 2025" in lineage


def test_the_customer_proposal_never_mentions_the_index(app, admin_client):
    _load(app, admin_client)
    from webapp.viewmodels import client_proposal
    import json
    store = _store(app)
    p = client_proposal(store.get("kitchen-smith"), store, "Biz", "terms")
    text = json.dumps(p.model_dump(), default=str).lower()
    assert "index" not in text and "wpusi" not in text and "market" not in text


def test_import_refuses_a_bad_header_through_the_page(admin_client):
    import io
    response = admin_client.post("/price-book/market-index/import",
                                 data={"_csrf": CSRF, "file": (io.BytesIO(b"a,b\n1,2\n"), "bad.csv")},
                                 content_type="multipart/form-data")
    assert response.status_code == 400 and "observation_date" in response.get_data(as_text=True)


def test_market_index_page_shows_status(admin_client, app):
    html = admin_client.get("/price-book/market-index").get_data(as_text=True)
    assert "no observations" in html
    _load(app, admin_client)
    html = admin_client.get("/price-book/market-index").get_data(as_text=True)
    assert "375.908" in html and "Aug 2026" in html and "8 observations" in html


# --- REQ-M4: CLI import ------------------------------------------------------------

def test_cli_imports_the_file(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["market-index-import", "--series", SERIES, "--file", str(FIXTURE),
                                 "--source-url", "https://fred.stlouisfed.org/series/WPUSI012011"])
    assert result.exit_code == 0, result.output
    assert "8 created" in result.output
    assert market_index.status(_store(app).db, SERIES)["count"] == 8
