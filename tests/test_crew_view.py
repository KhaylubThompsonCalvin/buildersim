"""The crew's phone view (2026-10-12).

REQ-C1 Each crew member gets their own phone link (shown once, digest stored, expires,
       can be turned off); it shows only the jobs they are scheduled on.
REQ-C2 A job screen lists each work item's field steps as a checklist and its pick list
       (material quantities from the estimate, never prices).
REQ-C3 Start and Finish record the hours as a labor_hours actual for the member's trade.
REQ-C4 The crew can send photos and report a problem; the office sees it and resolves it.
REQ-C5 The office's job page shows steps done, hours logged against estimated, and problems.
Pattern: field-team apps (Jobber, Fieldwire public pages, 2026-10-12): one phone screen
with today's jobs, checklist, photos, and a timer that feeds job costing.
"""
from __future__ import annotations

import io
import re
from datetime import timedelta

from tests.conftest import CSRF
from webapp.db import utcnow
from webapp.models import Actual, CrewLink, JobIssue, JobPhoto, StepCheck, TimeEntry
from webapp.services import crew as crew_service
from webapp.services import scheduling
from webapp.services.jobs import DbStore

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def _setup(app, admin_client, slug="kitchen-smith", days=0):
    """A carpenter scheduled on one job; returns (member public id, token)."""
    store = _store(app)
    member = scheduling.create_crew_member(store.db, name="Sam Ortiz", trade="carpenter",
                                           soc_code="47-2031")
    job = store.get(slug).row
    scheduling.schedule_block(store.db, job=job,
                              date_raw=(utcnow().date() + timedelta(days=days)).isoformat(),
                              start_raw="08:00", end_raw="16:00", crew_ids=[member.id])
    store.db.commit()
    public_id = member.public_id
    html = admin_client.post(f"/admin/crews/{public_id}/link", data={"_csrf": CSRF}).get_data(as_text=True)
    token = re.search(r"/crew/([0-9a-f]{32}\.[A-Za-z0-9_\-]+)", html).group(1)
    return public_id, token, html


def _phone(app):
    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = CSRF
    return c


def _job_id(app, slug="kitchen-smith"):
    return _store(app).get(slug).row.public_id


# --- REQ-C1 -------------------------------------------------------------------

def test_link_shows_once_and_stores_only_a_digest(app, admin_client):
    _, token, html = _setup(app, admin_client)
    assert "<svg" in html and "Shown once" in html
    link = _store(app).db.query(CrewLink).filter_by(public_id=token.split(".")[0]).one()
    assert token.split(".")[1] not in link.secret_hash
    assert token.split(".")[1] not in admin_client.get("/admin/crews").get_data(as_text=True)


def test_my_day_lists_only_my_jobs_and_no_prices(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    html = _phone(app).get(f"/crew/{token}").get_data(as_text=True)
    assert "Hi Sam" in html and "Kitchen remodel - Smith" in html and "Today" in html
    assert "Basement drywall - Chen" not in html and "$" not in html


def test_a_job_i_am_not_scheduled_on_is_not_found(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    assert _phone(app).get(f"/crew/{token}/job/{_job_id(app, 'basement-chen')}").status_code == 404


def test_bad_and_turned_off_links_are_closed(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    phone = _phone(app)
    assert phone.get(f"/crew/{token.split('.')[0]}.nope").status_code == 404
    admin_client.post(f"/admin/crew-links/{token.split('.')[0]}/revoke", data={"_csrf": CSRF})
    r = phone.get(f"/crew/{token}")
    assert r.status_code == 404 and "This link is closed" in r.get_data(as_text=True)


def test_inactive_member_link_is_closed(app, admin_client):
    public_id, token, _ = _setup(app, admin_client)
    admin_client.post(f"/admin/crews/{public_id}/toggle", data={"_csrf": CSRF})
    assert _phone(app).get(f"/crew/{token}").status_code == 404


# --- REQ-C2 -------------------------------------------------------------------

def test_job_screen_has_steps_and_a_pick_list_without_prices(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    html = _phone(app).get(f"/crew/{token}/job/{_job_id(app)}").get_data(as_text=True)
    assert "Pick list" in html and "2x4x8 SPF stud" in html
    assert "Steps" in html and "Start" in html
    assert "$" not in html


def test_ticking_a_step_is_recorded_with_who(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    store = _store(app)
    item = store.get("kitchen-smith").row.work_items[0].item_uuid
    phone = _phone(app)
    phone.post(f"/crew/{token}/job/{_job_id(app)}/step",
               data={"_csrf": CSRF, "item": item, "index": "0"})
    check = _store(app).db.query(StepCheck).one()
    assert check.step_index == 0 and check.crew_member_id is not None
    html = phone.get(f"/crew/{token}/job/{_job_id(app)}").get_data(as_text=True)
    assert "Sam Ortiz" in html and "is-done" in html
    phone.post(f"/crew/{token}/job/{_job_id(app)}/step",
               data={"_csrf": CSRF, "item": item, "index": "0"})
    assert _store(app).db.query(StepCheck).count() == 0           # untick


def test_a_step_from_another_job_is_refused(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    other = _store(app).get("basement-chen").row.work_items[0].item_uuid
    r = _phone(app).post(f"/crew/{token}/job/{_job_id(app)}/step",
                         data={"_csrf": CSRF, "item": other, "index": "0"})
    assert "error=" in r.headers["Location"] and _store(app).db.query(StepCheck).count() == 0


# --- REQ-C3 -------------------------------------------------------------------

def test_start_and_finish_record_labor_hours(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    phone = _phone(app)
    phone.post(f"/crew/{token}/job/{_job_id(app)}/start", data={"_csrf": CSRF})
    store = _store(app)
    entry = store.db.query(TimeEntry).one()
    entry.started_at = utcnow() - timedelta(hours=2, minutes=15)     # as if 2h15m ago
    store.db.commit()
    r = phone.post(f"/crew/{token}/job/{_job_id(app)}/finish", data={"_csrf": CSRF})
    assert "2.25+hours" in r.headers["Location"] or "2.25%20hours" in r.headers["Location"]
    actual = _store(app).db.query(Actual).filter_by(kind="labor_hours").order_by(Actual.id.desc()).first()
    assert actual.value == "2.25" and actual.soc_code == "47-2031" and "Sam Ortiz" in actual.note


def test_only_one_timer_at_a_time(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    phone = _phone(app)
    phone.post(f"/crew/{token}/job/{_job_id(app)}/start", data={"_csrf": CSRF})
    r = phone.post(f"/crew/{token}/job/{_job_id(app)}/start", data={"_csrf": CSRF})
    assert "already+running" in r.headers["Location"] or "already%20running" in r.headers["Location"]
    assert _store(app).db.query(TimeEntry).count() == 1


# --- REQ-C4 and REQ-C5 -----------------------------------------------------------

def test_problem_with_photo_reaches_the_office_and_is_resolved(app, admin_client, tmp_path):
    app.config["PHOTO_DIR"] = str(tmp_path / "photos")
    _, token, _ = _setup(app, admin_client)
    r = _phone(app).post(f"/crew/{token}/job/{_job_id(app)}/photo",
                         headers={"Accept": "application/json"},
                         data={"_csrf": CSRF, "kind": "issue", "issue": "Water damage behind the north wall",
                               "photo": (io.BytesIO(JPEG), "p.jpg")})
    assert r.get_json()["ok"] is True
    store = _store(app)
    issue = store.db.query(JobIssue).one()
    assert issue.photo_id is not None and store.db.query(JobPhoto).one().crew_link_id is not None
    html = admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
    assert "From the crew" in html and "Water damage behind the north wall" in html
    admin_client.post(f"/jobs/kitchen-smith/issues/{issue.public_id}/resolve", data={"_csrf": CSRF})
    assert "Water damage" not in admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)


def test_problem_needs_words(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    r = _phone(app).post(f"/crew/{token}/job/{_job_id(app)}/photo",
                         data={"_csrf": CSRF, "kind": "issue", "issue": "  "})
    assert "error=" in r.headers["Location"] and _store(app).db.query(JobIssue).count() == 0


def test_office_card_shows_steps_and_hours_against_the_estimate(app, admin_client):
    _, token, _ = _setup(app, admin_client)
    item = _store(app).get("kitchen-smith").row.work_items[0].item_uuid
    _phone(app).post(f"/crew/{token}/job/{_job_id(app)}/step",
                     data={"_csrf": CSRF, "item": item, "index": "0"})
    html = admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
    assert re.search(r"<strong>1 of \d+</strong> steps done", html)
    assert "h estimated" in html


def test_office_card_is_silent_when_the_crew_has_done_nothing(admin_client):
    assert "From the crew" not in admin_client.get("/jobs/kitchen-smith").get_data(as_text=True)
