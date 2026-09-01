"""Frontend-phase tests: routes render, the demo adapter stays honest, and
the client proposal cannot leak internal economics."""
from __future__ import annotations

from decimal import Decimal

import pytest

from webapp import create_app
from webapp.demo import DemoStore
from webapp.viewmodels import (
    FORBIDDEN_PROPOSAL_KEY_SUBSTRINGS,
    MeasurementRef,
    ProposalBlocked,
    client_proposal,
)


@pytest.fixture(scope="module")
def store() -> DemoStore:
    return DemoStore()


@pytest.fixture(scope="module")
def app(store):
    app = create_app(store)
    app.config["TESTING"] = True
    return app


@pytest.fixture()
def client(app):
    return app.test_client()


# --- routes render -----------------------------------------------------------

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
]


@pytest.mark.parametrize("path", PAGES)
def test_page_renders(client, path):
    response = client.get(path)
    assert response.status_code == 200


@pytest.mark.parametrize("path", PAGES)
def test_every_page_carries_the_demo_notice(client, path):
    html = client.get(path).get_data(as_text=True)
    assert "Demo workspace" in html


def test_unknown_job_is_404(client):
    assert client.get("/jobs/nope").status_code == 404


HTMX = {"HX-Request": "true"}

MEASURE_STATES = ("capability", "permission", "ready", "scanning",
                  "detected", "review", "unsupported", "manual")


def test_measure_states_render(client):
    for state in MEASURE_STATES:
        response = client.get(
            f"/jobs/kitchen-smith/measure/state/{state}", headers=HTMX)
        assert response.status_code == 200, state
    assert client.get(
        "/jobs/kitchen-smith/measure/state/bogus", headers=HTMX,
    ).status_code == 404


def test_non_htmx_state_request_gets_full_page_not_a_fragment(client):
    """A plain browser hitting a fragment URL is redirected to the full
    measure page: the user is never stranded without the app shell."""
    response = client.get("/jobs/kitchen-smith/measure/state/capability")
    assert response.status_code == 302
    followed = client.get(
        "/jobs/kitchen-smith/measure/state/capability", follow_redirects=True)
    html = followed.get_data(as_text=True)
    assert "Demo workspace" in html          # the shell's ribbon is present
    assert 'class="tabbar"' in html


def test_get_routes_never_mutate_measurements(client, store):
    """Regression for the audit finding: a GET sweep must not alter scan
    state. Mutation belongs to POST actions only."""
    demo_job = store.create_job("Get sweep", "QA", "97201")
    store.simulate_scan(demo_job)
    before = list(demo_job.measurements)
    for state in MEASURE_STATES:
        client.get(f"/jobs/{demo_job.slug}/measure/state/{state}", headers=HTMX)
        client.get(f"/jobs/{demo_job.slug}/measure/state/{state}")
    client.get(f"/jobs/{demo_job.slug}/measure/")
    assert demo_job.measurements == before


def test_rescan_preserves_human_verified_measurements(store):
    """Regression for the audit finding: a rescan refreshes provisional
    values only; confirmed and corrected measurements survive."""
    demo_job = store.create_job("Rescan safety", "QA", "97201")
    store.simulate_scan(demo_job)
    store.confirm_measurement(demo_job, "wall_a.length")
    store.confirm_measurement(
        demo_job, "wall_b.length", corrected_value=Decimal("10.75"))
    store.simulate_scan(demo_job)
    by_key = {m.key: m for m in demo_job.measurements}
    assert by_key["wall_a.length"].verification_status == "confirmed"
    assert by_key["wall_b.length"].verification_status == "corrected"
    assert by_key["wall_b.length"].value == Decimal("10.75")
    # The unconfirmed one was refreshed as provisional.
    assert by_key["wall_a.height"].verification_status == "unverified"


def test_corrected_measurement_confidence_is_high(store):
    """A human correction is the value of record; it does not keep wearing
    the camera's low-confidence badge."""
    demo_job = store.create_job("Correction confidence", "QA", "97201")
    store.simulate_scan(demo_job)
    store.confirm_measurement(
        demo_job, "wall_b.length", corrected_value=Decimal("11"))
    m = next(m for m in demo_job.measurements if m.key == "wall_b.length")
    assert m.confidence == "high"
    assert m.method == "manual"


def test_scan_is_a_post_action(client, store):
    demo_job = store.create_job("Scan post", "QA", "97201")
    assert demo_job.measurements == []
    response = client.post(f"/jobs/{demo_job.slug}/measure/scan", headers=HTMX)
    assert response.status_code == 200
    assert len(demo_job.measurements) == 3


def test_non_htmx_confirm_redirects_to_full_page(client, store):
    demo_job = store.create_job("Fallback confirm", "QA", "97201")
    store.simulate_scan(demo_job)
    response = client.post(
        f"/jobs/{demo_job.slug}/measure/confirm/wall_a.length")
    assert response.status_code == 302
    m = next(m for m in demo_job.measurements if m.key == "wall_a.length")
    assert m.verification_status == "confirmed"


def test_favicon_is_served(client):
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/favicon.svg").status_code == 200


# --- the demo adapter stays honest ------------------------------------------

def test_demo_numbers_come_from_the_engine(store):
    """The kitchen job's totals are engine output, not template literals."""
    kitchen = store.get("kitchen-smith")
    r = kitchen.rollup
    assert not r.cost_only
    assert r.price is not None and r.price > 0
    # Unresolved labor (cement mason has no recorded wage) is excluded and
    # named, exactly as in the CLI.
    assert any(g.kind == "unresolved" for g in kitchen.report.gaps)


def test_unsourced_lines_stay_excluded_through_the_adapter(store):
    """The exclusion invariant survives the demo adapter: an unresolved
    line's extended is None and the totals ignore it."""
    kitchen = store.get("kitchen-smith")
    unresolved = [
        line
        for item in kitchen.job.work_items
        for line in item.labor_lines
        if line.base_wage.confidence == "unresolved"
    ]
    assert unresolved, "demo should contain an honest unresolved wage"
    assert all(line.extended is None for line in unresolved)


def test_cost_only_job_shows_no_price(client, store):
    deck = store.get("deck-ngo")
    assert deck.rollup.cost_only
    html = client.get("/jobs/deck-ngo").get_data(as_text=True)
    assert "COST ONLY" in html


def test_revisions_show_delta_between_sample_books(store):
    kitchen = store.get("kitchen-smith")
    assert len(kitchen.revisions) == 2
    first, second = kitchen.revisions
    assert first.rollup.price != second.rollup.price


# --- measurement trust rule --------------------------------------------------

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


def test_apply_refuses_unconfirmed_measurements(client, store):
    """A fresh scan's values must not reach the engine before confirmation.
    The refusal redirects to the full measure page (shell intact) with the
    reason displayed."""
    demo_job = store.create_job("Trust check", "QA", "97201")
    store.simulate_scan(demo_job)
    items_before = len(demo_job.spec["work_items"])
    response = client.post(
        f"/jobs/{demo_job.slug}/measure/apply", follow_redirects=True)
    html = response.get_data(as_text=True)
    assert "never feed the estimate" in html
    assert 'class="tabbar"' in html          # full page, not a bare fragment
    assert len(demo_job.spec["work_items"]) == items_before


def test_confirmed_measurements_build_a_real_engine_estimate(client, store):
    demo_job = store.create_job("Walkthrough", "QA", "97201")
    store.simulate_scan(demo_job)
    store.confirm_measurement(demo_job, "wall_a.length")
    store.confirm_measurement(demo_job, "wall_a.height")
    response = client.post(
        f"/jobs/{demo_job.slug}/measure/apply", follow_redirects=False,
    )
    assert response.status_code == 302
    assert len(demo_job.spec["work_items"]) == 1
    # The revision was priced by the engine from the confirmed values.
    assert demo_job.rollup.material_cost > 0


# --- proposal safety (criterion 8, frontend enforcement) ---------------------

def _walk_keys(value, found: set[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            found.add(k)
            _walk_keys(v, found)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _walk_keys(v, found)


def test_proposal_serializer_has_no_forbidden_keys(store):
    kitchen = store.get("kitchen-smith")
    p = client_proposal(kitchen, store, "Sample Trades Co. (demo)", "terms")
    keys: set[str] = set()
    _walk_keys(p.model_dump(), keys)
    for key in keys:
        for banned in FORBIDDEN_PROPOSAL_KEY_SUBSTRINGS:
            assert banned not in key.lower(), (key, banned)


def test_proposal_serializer_key_allowlist_is_exact(store):
    kitchen = store.get("kitchen-smith")
    p = client_proposal(kitchen, store, "Sample Trades Co. (demo)", "terms")
    keys: set[str] = set()
    _walk_keys(p.model_dump(), keys)
    assert keys == {
        "business_name", "client", "site", "proposal_date", "proposal_number",
        "scope", "exclusions", "price", "tax", "total", "terms",
        "name", "description", "quantity",
    }


def test_rendered_proposal_leaks_no_internal_figures(client, store):
    """The rendered client document must not contain internal-only dollar
    amounts anywhere on the page, nor internal vocabulary in the client
    sheet's visible text (the internal preview banner and CSS are chrome,
    not part of the client document)."""
    import re

    kitchen = store.get("kitchen-smith")
    r = kitchen.rollup
    html = client.get("/jobs/kitchen-smith/proposal").get_data(as_text=True)
    internal_only = [
        r.material_cost, r.labor_cost, r.direct_cost,
        r.overhead, r.break_even, r.contingency,
    ]
    for figure in internal_only:
        assert figure is not None
        assert f"{figure:,.2f}" not in html, figure

    sheet = html.split('class="proposal-sheet"', 1)[1]
    sheet_text = re.sub(r"<[^>]+>", " ", sheet).lower()
    for word in ("margin", "markup", "overhead", "burden", "break even",
                 "direct cost", "wage"):
        assert word not in sheet_text, word
    # And the client-facing price IS there.
    assert f"{r.price:,.2f}" in html


def test_cost_only_proposal_is_refused(client, store):
    deck = store.get("deck-ngo")
    with pytest.raises(ProposalBlocked):
        client_proposal(deck, store, "Sample Trades Co. (demo)", "terms")
    html = client.get("/jobs/deck-ngo/proposal").get_data(as_text=True)
    assert "can" in html and "be proposed" in html
    assert "invented price" in html
