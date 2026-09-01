"""Estimating history: reproducibility (criterion 6), explicit Reprice
(criterion 7), immutability, and the actuals boundary."""
from __future__ import annotations

import json
from decimal import Decimal

import pytest

from tests.conftest import CSRF
from webapp.models import Actual, BidRevision, PriceBookEntry
from webapp.services.jobs import DbStore


def _store(app) -> DbStore:
    return DbStore(app.extensions["session_factory"](),
                   app.extensions["packs"], app.extensions["crosswalk"])


def test_reopening_reproduces_the_original_total_exactly(app):
    """Criterion 6: after BOTH the price book and the packs change, the
    sealed revision still reports its original numbers."""
    store = _store(app)
    kitchen = store.get("kitchen-smith")
    original_price = kitchen.rollup.price
    original_total = kitchen.rollup.total
    original_first = kitchen.revisions[0].rollup.price

    # 1) mutate the price book violently
    for entry in store.db.query(PriceBookEntry).all():
        if entry.cost:
            entry.cost = str(Decimal(entry.cost) * 7)
    store.db.commit()

    # 2) simulate a pack change: swap the packs dict for a mutated copy
    packs = dict(app.extensions["packs"])
    wall = packs["framing.wall.interior"]
    packs["framing.wall.interior"] = wall.model_copy(
        update={"pack_hash": "changed", "name": "REWORKED wall"})

    # 3) reopen through a completely fresh store with mutated packs
    fresh = DbStore(app.extensions["session_factory"](), packs,
                    app.extensions["crosswalk"])
    reopened = fresh.get("kitchen-smith")
    assert reopened.rollup.price == original_price
    assert reopened.rollup.total == original_total
    assert reopened.revisions[0].rollup.price == original_first
    # and its lines still carry the frozen PriceRefs of bid time
    stud = next(l for item in reopened.job.work_items
                for l in item.material_lines if l.sku == "2X4-STUD")
    assert stud.unit_cost.value == Decimal("4.00")
    fresh.db.close()
    store.db.close()


def test_reprice_appends_a_revision_and_preserves_the_parent(app):
    """Criterion 7: explicit, parent preserved, quantities held, delta real."""
    store = _store(app)
    view = store.get("kitchen-smith")
    parent = view.current
    parent_price = parent.rollup.price
    parent_lines = [(l.sku, l.qty) for item in parent.job.work_items
                    for l in item.material_lines]

    # lumber moves 25%
    for entry in store.db.query(PriceBookEntry).all():
        if entry.cost:
            entry.cost = str((Decimal(entry.cost) * Decimal("1.25"))
                             .quantize(Decimal("0.01")))
    store.db.commit()

    new = store.reprice(view)
    store.db.commit()
    assert new.number == parent.number + 1
    assert new.reason == "repriced"
    assert new.rollup.price != parent_price
    # physical scope identical: same skus, same quantities, same hours
    new_lines = [(l.sku, l.qty) for item in new.job.work_items
                 for l in item.material_lines]
    assert new_lines == parent_lines
    # parent untouched in the database
    store.db.expire_all()
    reloaded = store.get("kitchen-smith")
    assert reloaded.revisions[parent.number - 1].rollup.price == parent_price
    # parent linkage recorded
    row = (store.db.query(BidRevision)
           .filter_by(revision_number=new.number)
           .join(BidRevision.job).filter_by(public_id="kitchen-smith").one())
    assert row.parent_revision_id is not None
    store.db.close()


def test_reprice_via_http_is_post_only_and_get_never_reprices(app, admin_client):
    before = len(_store(app).get("kitchen-smith").revisions)
    # opening pages must not add revisions
    for path in ("/jobs/kitchen-smith", "/jobs/kitchen-smith/revisions",
                 "/jobs/kitchen-smith/lineage"):
        admin_client.get(path)
    store = _store(app)
    assert len(store.get("kitchen-smith").revisions) == before
    store.db.close()
    # GET on the reprice URL is not allowed
    assert admin_client.get("/jobs/kitchen-smith/reprice").status_code == 405
    # explicit POST reprices
    response = admin_client.post("/jobs/kitchen-smith/reprice",
                                 data={"_csrf": CSRF})
    assert response.status_code == 302
    store = _store(app)
    assert len(store.get("kitchen-smith").revisions) == before + 1
    store.db.close()


def test_reprice_delta_is_visible_on_the_page(app, admin_client):
    admin_client.post("/jobs/kitchen-smith/reprice", data={"_csrf": CSRF})
    html = admin_client.get("/jobs/kitchen-smith/revisions").get_data(as_text=True)
    assert "repriced" in html.lower()
    assert " vs " in html


def test_unresolved_lines_stay_excluded_after_reprice(app):
    store = _store(app)
    view = store.get("kitchen-smith")
    new = store.reprice(view)
    mason = [l for item in new.job.work_items for l in item.labor_lines
             if l.soc_code == "47-2051"]
    assert mason and all(l.extended is None for l in mason)
    assert any(g.kind == "unresolved" for g in new.report.gaps)
    store.db.close()


def test_revision_snapshots_are_self_contained(app):
    """Snapshots parse into full engine objects with frozen PriceRefs."""
    store = _store(app)
    row = (store.db.query(BidRevision).join(BidRevision.job)
           .filter_by(public_id="kitchen-smith")
           .order_by(BidRevision.revision_number).first())
    snap = json.loads(row.snapshot_json)
    assert set(snap) == {"engine_schema_version", "job", "rollup", "report"}
    assert snap["engine_schema_version"] == 1
    # denormalized columns provably equal the snapshot's rollup
    assert row.price == str(snap["rollup"]["price"])
    assert row.direct_cost == str(snap["rollup"]["direct_cost"])
    store.db.close()


def test_store_exposes_no_revision_update_or_delete(app):
    store = _store(app)
    exposed = {name for name in dir(store) if not name.startswith("_")}
    assert not any(("delete" in n or "update" in n) and "revision" in n
                   for n in exposed)
    store.db.close()


def test_actuals_are_recorded_append_only(app):
    store = _store(app)
    view = store.get("kitchen-smith")
    store.record_actual(view, kind="labor_hours", value=Decimal("9.5"),
                        unit="hr", soc_code="47-2031", note="crew day one")
    store.db.commit()
    rows = store.db.query(Actual).all()
    assert len(rows) == 1
    assert rows[0].value == "9.5"
    # engine output is untouched by actuals (no feedback loop yet)
    assert store.get("kitchen-smith").rollup.price == view.rollup.price
    store.db.close()


def test_measurement_provenance_round_trips(app):
    store = _store(app)
    view = store.get("kitchen-smith")
    m = view.measurements[0]
    assert m.method == "laser"
    assert m.source == "laser:demo-glm50"
    assert m.verification_status == "confirmed"
    assert m.captured_at.year == 2026
    store.db.close()


def test_revisions_page_renders_after_repricing_a_zero_price_job(
        app, admin_client):
    """Regression: the delta percent divided by a prior price of $0.00
    (fresh empty job) and crashed the revisions page."""
    from tests.conftest import CSRF
    store = _store(app)
    view = store.create_job("Zero start", "QA", "97201")
    store.db.commit()
    slug = view.slug
    store.db.close()
    response = admin_client.post(f"/jobs/{slug}/reprice", data={"_csrf": CSRF})
    assert response.status_code == 302
    page = admin_client.get(f"/jobs/{slug}/revisions")
    assert page.status_code == 200
    assert "repriced" in page.get_data(as_text=True).lower()
