"""No stored wage in production (owner decision 2026-10-15: "yes remove the fallback").

REQ-LG1 In production a trade with no labor rate is a named gap, never the wage file stored
        in webapp/demo_data: no dollar amount, no confidence, no BLS source on that line, and
        the totals say the estimate is incomplete (the existing gap path).
REQ-LG2 The gap says what to do in plain words: "Needs a labor rate: set the carpenter rate in
        Settings".
REQ-LG3 The contractor's own rate still prices the line, and rate-card work prices exactly as before.
REQ-LG4 Demo mode (the local practice copy) keeps its sample carpenter wage with its SAMPLE tag.
REQ-LG5 The Settings help text in production says only that an unset rate shows as a gap.
REQ-LG6 A DbStore built without saying otherwise never reads the stored wage file.
"""
from __future__ import annotations

from decimal import Decimal

from tests.conftest import CSRF
from tests.test_production_wording import prod_admin, prod_app  # noqa: F401 (fixtures)
from webapp.services.jobs import DbStore

GAP_TEXT = "Needs a labor rate: set the carpenter rate in Settings"
WALL = {"_csrf": CSRF, "length_ft": "12", "height_ft": "8", "spacing_in": "16"}


def _store(app):
    return DbStore(app.extensions["session_factory"](), app.extensions["packs"],
                   app.extensions["crosswalk"])


def _job_with_wall(app, client) -> str:
    store = _store(app)
    view = store.create_job("Pantry wall", "QA", "97201")
    store.db.commit()
    slug = view.slug
    store.db.close()
    assert client.post(f"/jobs/{slug}/work/new/framing.wall.interior", data=WALL).status_code == 302
    return slug


def _carpenter(app, slug):
    view = _store(app).get(slug)
    return [line for item in view.job.work_items for line in item.labor_lines
            if line.soc_code == "47-2031"][0], view


# --- REQ-LG1 / REQ-LG2 ----------------------------------------------------------------------

def test_production_unset_carpenter_rate_is_a_named_gap(prod_app, prod_admin):
    slug = _job_with_wall(prod_app, prod_admin)
    line, view = _carpenter(prod_app, slug)
    wage = line.base_wage
    assert not wage.included and wage.value is None and wage.confidence == "unresolved"
    assert not wage.source.startswith("bls:")
    assert wage.rule == GAP_TEXT
    assert line.burdened_rate is None and line.extended is None
    assert view.rollup.labor_cost == Decimal("0")
    assert any(g.kind == "unresolved" and g.detail.startswith(GAP_TEXT) for g in view.report.gaps)


def test_production_estimate_and_lineage_show_the_gap_not_the_stored_wage(prod_app, prod_admin):
    slug = _job_with_wall(prod_app, prod_admin)
    estimate = prod_admin.get(f"/jobs/{slug}").get_data(as_text=True)
    assert GAP_TEXT in estimate
    assert "1 still needs a source (left out of the total)" in estimate
    assert "32.14" not in estimate and "bls:oews" not in estimate
    lineage = prod_admin.get(f"/jobs/{slug}/lineage").get_data(as_text=True)
    assert GAP_TEXT in lineage
    assert "32.14" not in lineage and "bls:oews" not in lineage and "BLS OEWS" not in lineage


def test_production_proposal_and_job_sheet_never_carry_the_stored_wage(prod_app, prod_admin):
    slug = _job_with_wall(prod_app, prod_admin)
    proposal = prod_admin.get(f"/jobs/{slug}/proposal").get_data(as_text=True)
    assert "carpenter work priced separately" in proposal
    sheet = prod_admin.get(f"/jobs/{slug}/job-sheet").get_data(as_text=True)
    for html in (proposal, sheet):
        assert "32.14" not in html and "bls:" not in html and "BLS OEWS" not in html


# --- REQ-LG3 ----------------------------------------------------------------------------------

def test_production_contractor_rate_prices_the_carpenter(prod_app, prod_admin):
    assert prod_admin.post("/settings/labor-rates",
                           data={"_csrf": CSRF, "wage_47-2031": "38.50"}).status_code == 302
    slug = _job_with_wall(prod_app, prod_admin)
    wage = _carpenter(prod_app, slug)[0].base_wage
    assert wage.included and wage.value == Decimal("38.50")
    assert wage.source == "rate:contractor:47-2031"


def test_rate_card_work_prices_the_same_in_production_and_demo(app, prod_app):
    from tests.test_rate_packs import CARD
    from webapp.services import pricebook
    totals = []
    for a in (app, prod_app):
        store = _store(a)
        pricebook.import_csv(store.db, CARD.read_text(encoding="utf-8"), user=None)
        store.db.commit()
        view = store.create_job("Turnover unit 204", "Oak Ridge PM", "97006")
        store.add_work_item(view, "turnover.apartment_paint", "Unit 204 paint",
                            {"unit_type": "2x1", "package": "walls-trim", "units": 1})
        store.db.commit()
        v = store.get(view.slug)
        totals.append((v.rollup.flat_rate, v.rollup.total))
        store.db.close()
    assert totals[0] == totals[1] and totals[0][1] is not None


# --- REQ-LG4 ----------------------------------------------------------------------------------

def test_demo_mode_keeps_the_sample_carpenter_wage(app, admin_client):
    slug = _job_with_wall(app, admin_client)
    wage = _carpenter(app, slug)[0].base_wage
    assert wage.included and wage.source.startswith("bls:oews:47-2031")
    html = admin_client.get(f"/jobs/{slug}").get_data(as_text=True)
    assert "Stored sample wage file, not a live BLS lookup" in html


# --- REQ-LG5 ----------------------------------------------------------------------------------

def test_production_settings_say_an_unset_rate_is_a_gap(prod_admin):
    html = prod_admin.get("/settings").get_data(as_text=True)
    assert "A blank trade shows as a named gap on the estimate until you enter its rate." in html
    assert "falls back" not in html and "stored with the" not in html
    new_job = prod_admin.get("/jobs/new").get_data(as_text=True)
    assert "a trade without a rate shows as a named gap" in new_job
    assert "labor market" not in new_job and "Settings first" not in new_job


# --- REQ-LG6 ----------------------------------------------------------------------------------

def test_a_plain_store_never_reads_the_stored_wage(app):
    store = _store(app)
    view = store.create_job("Plain store", "QA", "97201")
    store.add_work_item(view, "framing.wall.interior", "Wall",
                        {"length_ft": 12, "height_ft": 8, "spacing_in": 16})
    store.db.commit()
    wage = [line for item in store.get(view.slug).job.work_items
            for line in item.labor_lines][0].base_wage
    assert not wage.included and wage.rule == GAP_TEXT
