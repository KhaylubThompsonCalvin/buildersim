"""Source attribution for the market index (2026-10-14, from research run manors-20261014-51e7af).

REQ-A1 Wherever an imported index observation is displayed (estimate note, lineage page, market
       index page) one attribution line names FRED (Federal Reserve Bank of St. Louis), the
       original source (U.S. Bureau of Labor Statistics) and the series id. Evidence: FRED's
       legal notice (read 2026-10-14) asks that data shown in reports credit FRED and the source;
       BLS states its data are public domain.
REQ-A2 The attribution is a server-side constant per series: no form or setting can remove it.
REQ-A3 Nothing about it reaches the customer proposal, and it renders only when observations exist.
"""
from __future__ import annotations

from tests.test_market_index import SERIES, _load, _store
from webapp.services import market_index

ST_LOUIS = "Federal Reserve Bank of St. Louis"
BLS = "U.S. Bureau of Labor Statistics"


def test_attribution_is_a_constant_naming_fred_the_source_and_the_series():
    line = market_index.attribution(SERIES)
    assert "FRED" in line and ST_LOUIS in line and BLS in line and SERIES in line
    assert market_index.attribution(SERIES) == line   # a constant, not a setting


def test_estimate_and_lineage_show_the_attribution_only_once_observations_exist(app, admin_client):
    assert ST_LOUIS not in admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert ST_LOUIS not in admin_client.get("/jobs/deck-ngo/lineage").get_data(as_text=True)
    _load(app, admin_client)
    estimate = admin_client.get("/jobs/deck-ngo").get_data(as_text=True)
    lineage = admin_client.get("/jobs/deck-ngo/lineage").get_data(as_text=True)
    assert ST_LOUIS in estimate and BLS in estimate and SERIES in estimate
    assert ST_LOUIS in lineage and BLS in lineage


def test_market_index_page_shows_the_attribution_after_import(app, admin_client):
    assert ST_LOUIS not in admin_client.get("/price-book/market-index").get_data(as_text=True)
    _load(app, admin_client)
    html = admin_client.get("/price-book/market-index").get_data(as_text=True)
    assert ST_LOUIS in html and BLS in html


def test_the_customer_proposal_never_carries_the_attribution(app, admin_client):
    import json
    from webapp.viewmodels import client_proposal
    _load(app, admin_client)
    store = _store(app)
    p = client_proposal(store.get("kitchen-smith"), store, "Biz", "terms")   # deck-ngo is cost-only (proposal blocked)
    text = json.dumps(p.model_dump(), default=str).lower()
    assert "st. louis" not in text and "fred" not in text and "bureau of labor" not in text
