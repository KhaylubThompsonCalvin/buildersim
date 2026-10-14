"""Manors Bid demonstration environment (2026-10-14).

REQ-D1 The demo business is clearly fictional, and every proposal carries a demo notice that it is
       not an offer.
REQ-D2 Market context is loaded from a FRED file with its provenance and is labelled preliminary.
REQ-D3 Enrichment is idempotent and never touches a database other than the one it is given.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from scripts import manors_demo
from webapp.services import market_index
from webapp.services import settings as settings_service

FIXTURE = Path(__file__).parent / "fixtures" / "fred_WPUSI012011_2026.csv"


def _db(app):
    return app.extensions["session_factory"]()


def test_enrich_marks_the_business_and_proposal_terms_as_fictional_demo(app):
    db = _db(app)
    manors_demo.enrich(db, index_csv=FIXTURE)
    biz = settings_service.get_group(db, "business")
    assert "fictional" in biz["name"].lower()
    assert "demo" in biz["proposal_terms"].lower() and "not an offer" in biz["proposal_terms"].lower()


def test_enrich_loads_the_market_index_with_provenance_and_preliminary_months(app):
    db = _db(app)
    out = manors_demo.enrich(db, index_csv=FIXTURE)
    s = market_index.status(db, "WPUSI012011")
    assert s["count"] == 8 and s["file_name"] == FIXTURE.name and s["preliminary"]
    assert out["index"]["created"] == 8


def test_enrich_is_idempotent(app):
    db = _db(app)
    manors_demo.enrich(db, index_csv=FIXTURE)
    again = manors_demo.enrich(db, index_csv=FIXTURE)
    assert again["index"]["created"] == 0 and again["index"]["unchanged"] == 8


def test_enrich_without_an_index_file_says_so(app, tmp_path):
    db = _db(app)
    out = manors_demo.enrich(db, index_csv=tmp_path / "missing.csv")
    assert out["index"] is None and "not loaded" in out["notes"][0]
