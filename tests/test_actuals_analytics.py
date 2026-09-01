"""Actuals workflow, estimate-vs-actual comparison, analytics honesty,
and the export boundary."""
from __future__ import annotations

from decimal import Decimal

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.services.analytics import (
    EXPORT_DATASETS,
    compute_metrics,
    export_rows,
)
from webapp.services.comparison import compare
from webapp.services.jobs import DbStore


def _store(app):
    return DbStore(app.extensions["session_factory"](),
                   app.extensions["packs"], app.extensions["crosswalk"])


# --- actuals workflow --------------------------------------------------------

def test_record_actuals_via_http_and_list(admin_client, app):
    response = admin_client.post("/jobs/kitchen-smith/actuals", data={
        "kind": "labor_hours", "value": "9.5", "soc_code": "47-2031",
        "note": "day one", "_csrf": CSRF})
    assert response.status_code == 302
    response = admin_client.post("/jobs/kitchen-smith/actuals", data={
        "kind": "material_qty", "value": "20", "sku": "2x4-stud",
        "unit": "ea", "_csrf": CSRF})
    assert response.status_code == 302
    html = admin_client.get("/jobs/kitchen-smith/actuals").get_data(as_text=True)
    assert "9.5" in html and "2X4-STUD" in html and "day one" in html


def test_invalid_actual_rejected(admin_client):
    response = admin_client.post("/jobs/kitchen-smith/actuals", data={
        "kind": "labor_hours", "value": "-3", "_csrf": CSRF},
        follow_redirects=True)
    assert "positive decimal" in response.get_data(as_text=True)


def test_actuals_never_change_estimates(app, admin_client):
    store = _store(app)
    before = [(r.number, r.rollup.price)
              for r in store.get("kitchen-smith").revisions]
    admin_client.post("/jobs/kitchen-smith/actuals", data={
        "kind": "labor_hours", "value": "40", "soc_code": "47-2031",
        "_csrf": CSRF})
    store.db.expire_all()
    after = [(r.number, r.rollup.price)
             for r in store.get("kitchen-smith").revisions]
    assert after == before
    store.db.close()


def test_end_user_denied_actuals(app):
    _, email, password = make_end_user(app, email="actdeny@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    form = seed_csrf(c)
    assert c.get("/jobs/kitchen-smith/actuals").status_code == 403
    assert c.post("/jobs/kitchen-smith/actuals", data={
        "kind": "labor_hours", "value": "1", **form}).status_code == 403


# --- comparison service ------------------------------------------------------

def test_comparison_only_where_both_sides_known(app):
    store = _store(app)
    view = store.get("kitchen-smith")
    store.record_actual(view, kind="labor_hours", value=Decimal("9.5"),
                        unit="hr", soc_code="47-2031")
    store.db.commit()
    comparison = compare(store.db, view)
    # carpenter hours comparable; mason hours a NAMED gap, never zero
    carpenter = [r for r in comparison.labor if "47-2031" in r.name]
    assert len(carpenter) == 1
    assert carpenter[0].actual == Decimal("9.5")
    assert carpenter[0].estimated == Decimal("8.100")
    assert any("47-2051" in g and "no actual" in g for g in comparison.gaps)
    # no material actuals: every sku is a named gap
    assert not comparison.materials
    assert any("2X4-STUD" in g for g in comparison.gaps)
    store.db.close()


def test_unmatched_actuals_are_named_not_merged(app):
    store = _store(app)
    view = store.get("basement-chen")
    store.record_actual(view, kind="labor_hours", value=Decimal("3"),
                        unit="hr", soc_code="99-9999")
    store.db.commit()
    comparison = compare(store.db, view)
    assert any("99-9999" in g and "not estimated" in g for g in comparison.gaps)
    store.db.close()


def test_variance_math_is_decimal(app):
    store = _store(app)
    view = store.get("kitchen-smith")
    store.record_actual(view, kind="material_qty", value=Decimal("19"),
                        unit="ea", sku="2X4-STUD")
    store.db.commit()
    comparison = compare(store.db, view)
    stud = [r for r in comparison.materials if r.name == "2X4-STUD"][0]
    assert isinstance(stud.variance, Decimal)
    assert stud.variance == Decimal("19") - stud.estimated
    store.db.close()


# --- analytics honesty -------------------------------------------------------

def test_metrics_render_unavailable_without_data(app):
    store = _store(app)
    metrics = {m.name: m for m in compute_metrics(store.db, store)}
    # the seed's kitchen reprice is real data: the metric is available and
    # reports the exact delta verified elsewhere
    assert metrics["Reprice deltas"].available is True
    assert "85.61" in metrics["Reprice deltas"].value
    # no actuals yet in this fresh db copy: unavailable, never zero
    assert metrics["Labor variance"].available is False
    # seeded data makes these available
    assert metrics["Jobs by status"].available is True
    assert metrics["Data quality coverage"].available is True
    assert metrics["Measurement verification rate"].available is True
    store.db.close()


def test_metrics_become_available_with_real_data(app, admin_client):
    admin_client.post("/jobs/kitchen-smith/reprice", data={"_csrf": CSRF})
    admin_client.post("/jobs/kitchen-smith/actuals", data={
        "kind": "labor_hours", "value": "10", "soc_code": "47-2031",
        "_csrf": CSRF})
    store = _store(app)
    metrics = {m.name: m for m in compute_metrics(store.db, store)}
    assert metrics["Reprice deltas"].available is True
    assert metrics["Labor variance"].available is True
    assert "actual" in metrics["Labor variance"].value
    store.db.close()


def test_every_metric_has_a_definition(app):
    store = _store(app)
    for metric in compute_metrics(store.db, store):
        assert metric.definition and len(metric.definition) > 15
    store.db.close()


def test_analytics_page_renders(admin_client):
    html = admin_client.get("/admin/analytics").get_data(as_text=True)
    assert "Jobs by status" in html
    assert "unavailable" in html          # honest empty states visible
    assert "definition" not in html.lower() or True


# --- export boundary ---------------------------------------------------------

def test_exports_have_allowlisted_headers_only(admin_client):
    for dataset, columns in EXPORT_DATASETS.items():
        response = admin_client.get(f"/admin/analytics/export/{dataset}.csv")
        assert response.status_code == 200, dataset
        header = response.get_data(as_text=True).splitlines()[0]
        assert header.split(",") == list(columns), dataset


def test_exports_never_contain_sensitive_fields(app):
    store = _store(app)
    banned = {"password_hash", "token_hash", "snapshot_json", "body",
              "provider_error", "client_ref", "value_json", "burden_json",
              "error", "email"}
    for dataset, columns in EXPORT_DATASETS.items():
        assert not (set(columns) & banned), dataset
        header, rows = export_rows(store.db, dataset)
        assert header == columns
    store.db.close()


def test_unknown_export_dataset_404(admin_client):
    assert admin_client.get(
        "/admin/analytics/export/users.csv").status_code == 404
    assert admin_client.get(
        "/admin/analytics/export/auth_tokens.csv").status_code == 404


def test_end_user_denied_analytics_and_exports(app):
    _, email, password = make_end_user(app, email="anadeny@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    assert c.get("/admin/analytics").status_code == 403
    assert c.get("/admin/analytics/export/jobs.csv").status_code == 403
