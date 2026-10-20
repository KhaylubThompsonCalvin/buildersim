"""Webapp surface tests: routes, trust rules, proposal privacy, CSRF.

The app is DB-backed now; the demo dataset is seeded through migrations in
conftest. All estimating surfaces require an admin session.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.services.jobs import DbStore
from webapp.viewmodels import (
    FORBIDDEN_PROPOSAL_KEY_SUBSTRINGS,
    MeasurementRef,
    ProposalBlocked,
    client_proposal,
)

HTMX = {"HX-Request": "true", "X-CSRF-Token": CSRF}

PAGES = [
    "/",
    "/jobs/",
    "/jobs/new",
    "/jobs/kitchen-smith",
    "/jobs/kitchen-smith/lineage",
    "/jobs/kitchen-smith/revisions",
    "/jobs/kitchen-smith/proposal",
    "/jobs/kitchen-smith/steps",
    "/jobs/kitchen-smith/measure/",
    "/jobs/basement-chen",
    "/jobs/deck-ngo",
    "/price-book",
    "/settings",
    "/admin/",
    "/admin/users",
    "/admin/database",
    "/admin/communications",
    "/admin/outbox",
]


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


# --- authentication gate -----------------------------------------------------

@pytest.mark.parametrize("path", [p for p in PAGES if p != "/"])
def test_anonymous_is_redirected_to_login(client, path):
    response = client.get(path)
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_root_shows_the_landing_page_to_anonymous_visitors(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "One unit, from text to paid" in html and 'href="/auth/login"' in html


@pytest.mark.parametrize("path", PAGES)
def test_admin_pages_render(admin_client, path):
    assert admin_client.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/", "/jobs/kitchen-smith", "/admin/database"])
def test_demo_ribbon_on_pages(admin_client, path):
    assert "Demo workspace" in admin_client.get(path).get_data(as_text=True)


def test_unknown_job_is_404(admin_client):
    assert admin_client.get("/jobs/nope").status_code == 404


def test_post_without_csrf_is_rejected(admin_client):
    response = admin_client.post(
        "/jobs/kitchen-smith/reprice", data={})
    assert response.status_code == 400


# --- measure flow ------------------------------------------------------------

MEASURE_STATES = ("capability", "permission", "ready", "scanning",
                  "detected", "review", "unsupported", "manual")


def test_measure_states_render(admin_client):
    for state in MEASURE_STATES:
        response = admin_client.get(
            f"/jobs/kitchen-smith/measure/state/{state}", headers=HTMX)
        assert response.status_code == 200, state
    assert admin_client.get(
        "/jobs/kitchen-smith/measure/state/bogus", headers=HTMX,
    ).status_code == 404


def test_get_routes_never_mutate_measurements(app, admin_client):
    store = _store(app)
    view = store.create_job("Get sweep", "QA", "97201")
    store.simulate_scan(view)
    store.db.commit()
    before = [(m.key, m.verification_status) for m in view.measurements]
    for state in MEASURE_STATES:
        admin_client.get(f"/jobs/{view.slug}/measure/state/{state}", headers=HTMX)
        admin_client.get(f"/jobs/{view.slug}/measure/state/{state}")
    store.db.expire_all()
    after = [(m.key, m.verification_status)
             for m in store.get(view.slug).measurements]
    assert after == before


def test_rescan_preserves_human_verified_measurements(app):
    store = _store(app)
    view = store.create_job("Rescan safety", "QA", "97201")
    store.simulate_scan(view)
    store.confirm_measurement(view, "wall_a.length")
    store.confirm_measurement(view, "wall_b.length",
                              corrected_value=Decimal("10.75"))
    store.simulate_scan(view)
    by_key = {m.key: m for m in store.get(view.slug).measurements}
    assert by_key["wall_a.length"].verification_status == "confirmed"
    assert by_key["wall_b.length"].verification_status == "corrected"
    assert by_key["wall_b.length"].value == Decimal("10.75")
    assert by_key["wall_b.length"].confidence == "high"
    assert by_key["wall_a.height"].verification_status == "unverified"


def test_unverified_measurement_is_not_usable():
    from datetime import datetime
    m = MeasurementRef(
        key="w.l", label="Wall - length", value=Decimal("10.4"), unit="ft",
        source="sim:rgb-depth:demo", method="rgb_metric_depth",
        captured_at=datetime(2026, 8, 30, 9, 30),
        confidence="low", verification_status="unverified",
    )
    assert not m.usable
    assert m.needs_attention


def test_apply_refuses_unconfirmed_measurements(app, admin_client):
    store = _store(app)
    view = store.create_job("Trust check", "QA", "97201")
    store.simulate_scan(view)
    store.db.commit()
    response = admin_client.post(
        f"/jobs/{view.slug}/measure/apply", data={"_csrf": CSRF},
        follow_redirects=True)
    html = response.get_data(as_text=True)
    assert "never feed the estimate" in html
    assert 'class="tabbar"' in html
    store.db.expire_all()
    assert len(store.get(view.slug).row.work_items) == 0


def test_confirmed_measurements_build_a_real_engine_estimate(app, admin_client):
    store = _store(app)
    view = store.create_job("Walkthrough", "QA", "97201")
    store.simulate_scan(view)
    store.confirm_measurement(view, "wall_a.length")
    store.confirm_measurement(view, "wall_a.height")
    store.db.commit()
    response = admin_client.post(
        f"/jobs/{view.slug}/measure/apply", data={"_csrf": CSRF})
    assert response.status_code == 302
    store.db.expire_all()
    fresh = store.get(view.slug)
    assert len(fresh.row.work_items) == 1
    assert fresh.rollup.material_cost > 0


# --- trust surfaces ----------------------------------------------------------

def test_demo_numbers_come_from_the_engine(app):
    kitchen = _store(app).get("kitchen-smith")
    assert not kitchen.rollup.cost_only
    assert kitchen.rollup.price is not None and kitchen.rollup.price > 0
    assert any(g.kind == "unresolved" for g in kitchen.report.gaps)


def test_unsourced_lines_stay_excluded_through_persistence(app):
    kitchen = _store(app).get("kitchen-smith")
    unresolved = [
        line for item in kitchen.job.work_items
        for line in item.labor_lines
        if line.base_wage.confidence == "unresolved"
    ]
    assert unresolved
    assert all(line.extended is None for line in unresolved)


def test_cost_only_job_shows_no_price(admin_client, app):
    deck = _store(app).get("deck-ngo")
    assert deck.rollup.cost_only
    assert "COST ONLY" in admin_client.get("/jobs/deck-ngo").get_data(as_text=True)


def test_revisions_show_delta_between_sample_books(app):
    kitchen = _store(app).get("kitchen-smith")
    assert len(kitchen.revisions) == 2
    assert kitchen.revisions[0].rollup.price != kitchen.revisions[1].rollup.price


# --- proposal privacy (criterion 8) ------------------------------------------

def _walk_keys(value, found: set[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            found.add(k)
            _walk_keys(v, found)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _walk_keys(v, found)


def test_proposal_serializer_has_no_forbidden_keys(app):
    store = _store(app)
    p = client_proposal(store.get("kitchen-smith"), store, "Biz", "terms")
    keys: set[str] = set()
    _walk_keys(p.model_dump(), keys)
    for key in keys:
        for banned in FORBIDDEN_PROPOSAL_KEY_SUBSTRINGS:
            assert banned not in key.lower(), (key, banned)


def test_proposal_serializer_key_allowlist_is_exact(app):
    store = _store(app)
    p = client_proposal(store.get("kitchen-smith"), store, "Biz", "terms")
    keys: set[str] = set()
    _walk_keys(p.model_dump(), keys)
    assert keys == {
        "business_name", "client", "site", "proposal_date", "proposal_number",
        "scope", "exclusions", "price", "tax", "total", "terms",
        "name", "description", "quantity", "amount",
    }


def test_rendered_proposal_leaks_no_internal_figures(admin_client, app):
    import re
    kitchen = _store(app).get("kitchen-smith")
    r = kitchen.rollup
    html = admin_client.get("/jobs/kitchen-smith/proposal").get_data(as_text=True)
    for figure in (r.material_cost, r.labor_cost, r.direct_cost,
                   r.overhead, r.break_even, r.contingency):
        assert figure is not None
        assert f"{figure:,.2f}" not in html, figure
    sheet = html.split('class="proposal-sheet"', 1)[1]
    sheet_text = re.sub(r"<[^>]+>", " ", sheet).lower()
    for word in ("margin", "markup", "overhead", "burden", "break even",
                 "direct cost", "wage"):
        assert word not in sheet_text, word
    assert f"{r.price:,.2f}" in html


def test_cost_only_proposal_is_refused(admin_client, app):
    store = _store(app)
    with pytest.raises(ProposalBlocked):
        client_proposal(store.get("deck-ngo"), store, "Biz", "terms")
    html = admin_client.get("/jobs/deck-ngo/proposal").get_data(as_text=True)
    assert "invented price" in html


def test_favicon_is_served(client):
    assert client.get("/favicon.ico").status_code == 200


def test_factory_resolves_a_secret_key_when_none_given(db_path, tmp_path,
                                                       monkeypatch):
    """Flask ships SECRET_KEY=None; the factory must still end with a real
    key (regression: setdefault never fired against the None default)."""
    from webapp import create_app
    monkeypatch.delenv("BUILDERSIM_SECRET_KEY", raising=False)
    app = create_app({
        "DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
        "SEED_DEMO": False, "TESTING": True,
    })
    assert app.config["SECRET_KEY"]
    app.extensions["db_engine"].dispose()
