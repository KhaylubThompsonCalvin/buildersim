"""Preliminary index values (2026-10-14, from research run manors-20261014-c4b399, recommendation R1).

REQ-P1 The four most recent observations of an imported series are preliminary; older ones are final.
       Evidence: BLS, "PPI data are subject to monthly revisions up to 4 months after initial
       publication"; "the version published 4 months after its initial publication is considered final"
       (Price Adjustment Guide for Contracting Parties, read 2026-10-14). Computed from the data alone.
REQ-P2 A drift whose latest month is preliminary says so in its label.
REQ-P3 The estimate's market note and the market index page name the preliminary months and the rule.
REQ-P4 Re-importing a revised file updates the value; the labels follow the data.
REQ-P5 Display only: totals and the customer proposal do not change.
"""
from __future__ import annotations

import io
import json
from datetime import date
from decimal import Decimal

from engine.market_index import IndexPoint, drift, preliminary_months
from tests.conftest import CSRF
from tests.test_market_index import FIXTURE, SERIES, _load, _store


def _pts(*months_values):
    return [IndexPoint(date(2026, m, 1), Decimal(v)) for m, v in months_values]


def test_the_four_most_recent_months_are_preliminary():
    pts = _pts((1, "347.872"), (2, "352.767"), (3, "355.488"), (4, "359.534"), (5, "363.933"), (6, "368.959"), (7, "374.866"), (8, "375.908"))
    assert preliminary_months(pts) == {date(2026, 5, 1), date(2026, 6, 1), date(2026, 7, 1), date(2026, 8, 1)}


def test_a_short_series_is_all_preliminary_and_an_empty_one_has_none():
    assert preliminary_months(_pts((7, "1"), (8, "2"))) == {date(2026, 7, 1), date(2026, 8, 1)}
    assert preliminary_months([]) == set()


def test_drift_to_a_preliminary_month_says_so():
    pts = _pts((1, "100"), (2, "100"), (3, "100"), (4, "100"), (5, "100"), (6, "110"))
    d = drift(pts, date(2026, 1, 15))
    assert d.preliminary is True
    assert d.label == "+10.0% since Jan 2026, preliminary"


def test_estimate_note_names_the_preliminary_months_and_the_rule(app, admin_client):
    _load(app, admin_client)
    html = admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert "preliminary" in html and "May 2026 to Aug 2026" in html
    assert "4 months" in html


def test_lineage_cells_carry_the_preliminary_label(app, admin_client):
    from webapp.models import PriceBookEntry
    _load(app, admin_client)
    db = _store(app).db
    entry = db.query(PriceBookEntry).filter_by(sku="NAILS-16D").one()
    entry.quoted_on = date(2026, 6, 15)
    db.commit()
    from webapp.services import market_index
    ctx = market_index.job_context(db, _store(app).get("deck-ngo"))
    labels = [l.text for l in ctx.lines if l.drift is not None]
    assert labels and all(t.endswith(", preliminary") for t in labels)


def test_market_index_page_lists_the_preliminary_months(app, admin_client):
    _load(app, admin_client)
    html = admin_client.get("/price-book/market-index").get_data(as_text=True)
    assert "Preliminary" in html and "May 2026 to Aug 2026" in html


def test_a_revised_import_updates_the_value_and_the_labels_follow(app, admin_client):
    _load(app, admin_client)
    revised = FIXTURE.read_text(encoding="utf-8").replace("2026-08-01,375.908", "2026-08-01,376.100") + "2026-09-01,377.000\n"
    r = admin_client.post("/price-book/market-index/import", data={"_csrf": CSRF, "file": (io.BytesIO(revised.encode()), "fred-revised.csv")},
                          content_type="multipart/form-data")
    assert r.status_code == 200
    from webapp.services import market_index
    s = market_index.status(_store(app).db, SERIES)
    assert s["latest_value"] == Decimal("377.000") or str(s["latest_value"]) == "377.000"
    assert s["preliminary"] == [date(2026, 6, 1), date(2026, 7, 1), date(2026, 8, 1), date(2026, 9, 1)]


def test_totals_and_the_proposal_do_not_change(app, admin_client):
    store = _store(app)
    before = store.get("kitchen-smith").rollup.total
    _load(app, admin_client)
    after = _store(app).get("kitchen-smith")
    assert after.rollup.total == before
    from webapp.viewmodels import client_proposal
    text = json.dumps(client_proposal(after, _store(app), "Biz", "terms").model_dump(), default=str).lower()
    assert "preliminary" not in text and "index" not in text
