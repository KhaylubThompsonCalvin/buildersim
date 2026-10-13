"""The contractor journeys the UX audit measures (used by scripts/ux_audit.py).

Each journey starts on the signed-in dashboard and performs the actions a
contractor would take, using what the screen shows (link and button text),
so the counts reflect the interface rather than shortcuts. Selectors try the
new labels first and fall back to the old ones, so the same file measures
both the "before" and the "after" build.
"""
from __future__ import annotations

import re

SEEDED_JOB = "Kitchen remodel - Smith"


def any_of(run, *selectors: str) -> str:
    """The first selector that is visible on the page (old or new label)."""
    import time
    deadline = time.monotonic() + 3.0   # HTMX swaps can land just after networkidle
    while True:
        for s in selectors:
            loc = run.page.locator(s)
            if loc.count() and loc.first.is_visible():
                return s
        if time.monotonic() > deadline:
            raise AssertionError("none visible: " + " | ".join(selectors))
        run.page.wait_for_timeout(150)


def open_seeded_job(run) -> None:
    run.click(any_of(run, "nav a:has-text('Jobs')"))
    run.click(f"a.joblink:has-text('{SEEDED_JOB}')")


def j1_dashboard(run) -> None:
    """Understand the dashboard: open the job that most needs attention."""
    run.click(any_of(run, "section:has-text('Needs attention') a", "a.joblink"))


def j2_customer(run) -> None:
    """Add a customer (portal invitation) and find them again."""
    run.click(any_of(run, "nav a:has-text('Customers')", "nav a:has-text('Admin')"))
    if run.page.locator("h1:has-text('Admin')").count():
        run.click("a.joblink:has-text('Users')")
    run.fill("input[name=email]", "new.customer@example.com")
    run.click("form button:has-text('Invite')")
    assert run.page.locator("text=new.customer@example.com").count(), "invited customer not listed"


def j3_new_job(run) -> None:
    """Create a job for a customer."""
    run.click(any_of(run, "nav a.new-job", "a:has-text('New job')"))
    run.fill("input[name=name]", "Bathroom wall - Rivera")
    run.fill("input[name=client]", "Rivera")
    run.fill("input[name=site_zip]", "97202")
    run.click("main form button[type=submit]")
    assert "/measure" in run.page.url, "did not land on Measure"


def _new_job_quick(run, name: str) -> None:
    run.click(any_of(run, "nav a.new-job", "a:has-text('New job')"))
    run.fill("input[name=name]", name)
    run.fill("input[name=site_zip]", "97202")
    run.click("main form button[type=submit]")
    run.reset()   # measure only the measuring itself


def _add_by_hand(run, what: str, value: str) -> None:
    sel = run.page.locator("select[name=key]")
    if sel.count():
        run.select("select[name=key]", what)
    else:
        run.fill("input[name=label]", {"wall_a.length": "Wall A - length",
                                       "wall_a.height": "Wall A - height"}[what])
    run.fill("input[name=value]", value)
    run.click("form button:has-text('Add measurement')")


def j4_measure_by_hand(run) -> None:
    """Enter Wall A by tape measure and get it into the estimate."""
    _new_job_quick(run, "Hand-measured wall - Ortiz")
    run.click(any_of(run, "button:has-text('Enter measurements by hand')",
                     "button:has-text('Simulate: no scan hardware')"))
    if run.page.locator("button:has-text('Enter measurements by hand')").count():
        run.click("button:has-text('Enter measurements by hand')")
    _add_by_hand(run, "wall_a.length", "12")
    run.click(any_of(run, "button:has-text('Add another')", "button:has-text('Add by hand')"))
    _add_by_hand(run, "wall_a.height", "8")
    run.click("button:has-text('to estimate')")
    assert re.search(r"/jobs/[^/]+$", run.page.url.split("?")[0]), "not on the estimate"
    assert run.page.locator("h2:has-text('Wall A')").count(), "no Wall A work item on the estimate"


def j5_estimate(run) -> None:
    """Open an existing job's estimate."""
    open_seeded_job(run)
    assert run.page.locator("text=Direct cost").count()


def j6_assumptions(run) -> None:
    """See where the numbers came from."""
    open_seeded_job(run)
    run.click(any_of(run, "a:has-text('Where the numbers come from')", "a.btn:has-text('Lineage')"))


def j7_proposal(run) -> None:
    """Review the customer proposal."""
    open_seeded_job(run)
    run.click(any_of(run, "a:has-text('Proposal')", "a:has-text('Client proposal')"))


def j8_schedule(run) -> None:
    """See this week's schedule."""
    run.click(any_of(run, "nav a:has-text('Schedule')", "nav a:has-text('Admin')"))
    if run.page.locator("h1:has-text('Admin')").count():
        run.click("a.joblink:has-text('Schedule')")
    assert run.page.locator("h1").count()


def j9_actuals(run) -> None:
    """Find the job's actual costs, then the business reports."""
    open_seeded_job(run)
    run.click(any_of(run, "a:has-text('Actual costs')", "a.btn:has-text('Actuals')"))
    run.click(any_of(run, "nav a:has-text('Reports')", "nav a:has-text('Admin')"))
    if run.page.locator("h1:has-text('Admin')").count():
        run.click("a.joblink:has-text('Analytics')")


JOURNEYS = [
    dict(id="J1", title="Dashboard: open the job needing attention", steps=j1_dashboard),
    dict(id="J2", title="Add a customer", steps=j2_customer),
    dict(id="J3", title="Create a job", steps=j3_new_job),
    dict(id="J4", title="Measure Wall A by hand into the estimate", steps=j4_measure_by_hand),
    dict(id="J5", title="Open an estimate", steps=j5_estimate),
    dict(id="J6", title="See where the numbers come from", steps=j6_assumptions),
    dict(id="J7", title="Review the proposal", steps=j7_proposal),
    dict(id="J8", title="See the schedule", steps=j8_schedule),
    dict(id="J9", title="Find actual costs and reports", steps=j9_actuals),
]
