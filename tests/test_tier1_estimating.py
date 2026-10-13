"""Tier 1 estimating (2026-10-12), from the contractor software benchmark study.

R4 The contractor can see and change a job's status.
R1 The contractor can add any available assembly to a job and see priced lines with sources.
R2 A confirmed measurement can fill any assembly input of the same unit; the work item
   records which measurement each input came from.
R3 The customer can approve a proposal in the portal with a typed signature; the approval
   records who, when, and which price version; the job becomes Won.
Traceability: owner vault, "Product Study - Contractor Software Benchmark (2026-10-12)", P4.
"""
from __future__ import annotations

from tests.conftest import CSRF
from webapp.services.jobs import DbStore


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


# --- R4 job status ---------------------------------------------------------------

def test_contractor_changes_job_status(app, admin_client):
    r = admin_client.post("/jobs/basement-chen/status", data={"_csrf": CSRF, "status": "bid"})
    assert r.status_code == 302
    store = _store(app)
    assert store.get("basement-chen").row.status == "bid"
    html = admin_client.get("/jobs/basement-chen").get_data(as_text=True)
    assert '<option value="bid" selected>' in html


def test_unknown_status_is_refused_and_nothing_changes(app, admin_client):
    before = _store(app).get("basement-chen").row.status
    r = admin_client.post("/jobs/basement-chen/status", data={"_csrf": CSRF, "status": "maybe"})
    assert r.status_code == 400
    assert _store(app).get("basement-chen").row.status == before


def test_status_change_never_reprices(app, admin_client):
    store = _store(app)
    revisions = len(store.get("kitchen-smith").row.revisions)
    admin_client.post("/jobs/kitchen-smith/status", data={"_csrf": CSRF, "status": "won"})
    fresh = _store(app).get("kitchen-smith")
    assert len(fresh.row.revisions) == revisions
    assert fresh.row.status == "won"


def test_jobs_list_filters_every_status(admin_client):
    html = admin_client.get("/jobs/?status=lost").get_data(as_text=True)
    for s in ("draft", "bid", "won", "lost", "complete"):
        assert f'<option value="{s}"' in html
