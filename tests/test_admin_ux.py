"""Admin screens for a rate-card contractor (design review of the live journey, 2026-10-15).

REQ-AU1 A job priced only from the rate card shows "Rate-card work" with tax and total, not the cost, overhead,
        break-even, and margin lines (which all read $0.00 and look broken); mixed jobs keep the full breakdown.
REQ-AU2 Settings shows the business identity first and folds the estimating, labor, burden, and staleness settings
        under "Advanced estimating (not needed for rate-card work)", opened when one of them was just saved.
REQ-AU3 The other ways to measure sit in a compact card with no "Start here" label.
REQ-AU4 With AI drafting off, the draft page shows only the off message and the way to add work by hand.
REQ-AU5 Billing a unit offers 15 days until due by default and shows amounts with a dollar sign.
REQ-AU6 The job sheet leaves out zero-quantity lines and calls rate-card lists a work list.
REQ-AU7 Crew trade examples say painter; customer accounts read "Property manager", not end_user.
"""
from __future__ import annotations

from tests.test_invoices import turnover  # noqa: F401  (fixture)


def test_rate_card_job_shows_rate_card_totals(app, admin_client, turnover):
    html = admin_client.get(f"/jobs/{turnover['slug']}").get_data(as_text=True)
    assert "Rate-card work" in html and "Break even" not in html and "Labor (burdened)" not in html


def test_mixed_or_estimated_job_keeps_the_breakdown(app, admin_client):
    html = admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
    assert "Labor (burdened)" in html


def test_settings_fold_the_advanced_estimating(app, admin_client):
    html = admin_client.get("/settings").get_data(as_text=True)
    assert html.index("Business identity") < html.index("Advanced estimating (not needed for rate-card work)") < html.index("Estimating defaults")
    assert "<details" in html
    opened = admin_client.get("/settings?saved=estimating").get_data(as_text=True)
    assert '<details class="card advanced" open' in opened


def test_other_measuring_ways_are_compact(app, admin_client):
    html = admin_client.get("/jobs/kitchen-smith/measure/?state=capability").get_data(as_text=True)
    assert "stage stage-compact" in html and "Start here" not in html


def test_draft_page_when_ai_is_off(app, admin_client):
    app.extensions.pop("request_drafter", None)
    app.config["ANTHROPIC_API_KEY"] = ""
    html = admin_client.get("/jobs/kitchen-smith/draft-from-request").get_data(as_text=True)
    assert "turned off" in html and 'name="request_text"' not in html and "+ Add work" in html


def test_bill_a_unit_defaults_and_money(app, admin_client, turnover):
    html = admin_client.get(f"/jobs/{turnover['slug']}/invoices/new").get_data(as_text=True)
    assert 'name="due_days" min="0" max="120" required value="15"' in html and "$725.00" in html


def test_job_sheet_hides_zero_lines_and_names_the_work_list(app, admin_client, turnover):
    html = admin_client.get(f"/jobs/{turnover['slug']}/job-sheet").get_data(as_text=True)
    assert "Work list" in html and "0 door" not in html and "0 wall" not in html
    assert "Follow the manufacturer" not in html


def test_crews_and_customers_wording(app, admin_client):
    assert 'placeholder="painter"' in admin_client.get("/admin/crews").get_data(as_text=True)
    from tests.conftest import make_end_user
    make_end_user(app)
    html = admin_client.get("/admin/users").get_data(as_text=True)
    assert "Property manager" in html and ">end_user<" not in html
