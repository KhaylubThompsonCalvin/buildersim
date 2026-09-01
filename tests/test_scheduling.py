"""Scheduling and crew workflow: crews, blocks, conflicts, transitions,
planned-vs-actual separation, authorization, persistence."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from tests.conftest import CSRF, login, make_end_user, seed_csrf
from webapp.models import CrewMember, Job, ScheduleBlock
from webapp.services import scheduling
from webapp.services.jobs import DbStore


def _db(app):
    return app.extensions["session_factory"]()


def _job(db, slug="kitchen-smith") -> Job:
    return db.query(Job).filter_by(public_id=slug).one()


@pytest.fixture()
def crew(app):
    db = _db(app)
    a = scheduling.create_crew_member(db, name="Ana Frame",
                                      trade="carpenter", soc_code="47-2031")
    b = scheduling.create_crew_member(db, name="Bo Finish", trade="drywall")
    db.commit()
    ids = (a.id, b.id)
    db.close()
    return ids


# --- crew --------------------------------------------------------------------

def test_crew_validation_and_toggle(app):
    db = _db(app)
    with pytest.raises(scheduling.SchedulingError):
        scheduling.create_crew_member(db, name="", trade="x")
    member = scheduling.create_crew_member(db, name="Temp", trade="laborer")
    scheduling.set_crew_active(db, member, False)
    with pytest.raises(scheduling.SchedulingError, match="Inactive"):
        scheduling.schedule_block(db, job=_job(db), date_raw="2026-09-10",
                                  crew_ids=[member.id])
    db.rollback()
    db.close()


# --- blocks and conflicts ----------------------------------------------------

def test_block_validation(app, crew):
    db = _db(app)
    job = _job(db)
    with pytest.raises(scheduling.SchedulingError, match="YYYY-MM-DD"):
        scheduling.schedule_block(db, job=job, date_raw="tomorrow")
    with pytest.raises(scheduling.SchedulingError, match="both"):
        scheduling.schedule_block(db, job=job, date_raw="2026-09-10",
                                  start_raw="08:00")
    with pytest.raises(scheduling.SchedulingError, match="before"):
        scheduling.schedule_block(db, job=job, date_raw="2026-09-10",
                                  start_raw="10:00", end_raw="08:00")
    with pytest.raises(scheduling.SchedulingError, match="HH:MM"):
        scheduling.schedule_block(db, job=job, date_raw="2026-09-10",
                                  start_raw="8am", end_raw="4pm")
    db.rollback()
    db.close()


def test_conflicts_named_overlap_allday_and_negative(app, crew):
    db = _db(app)
    job = _job(db)
    ana, _bo = crew
    _b1, named = scheduling.schedule_block(
        db, job=job, date_raw="2026-09-10", start_raw="08:00",
        end_raw="12:00", crew_ids=[ana])
    assert named == []
    # overlapping time, same crew member: named conflict, still created
    b2, named = scheduling.schedule_block(
        db, job=_job(db, "basement-chen"), date_raw="2026-09-10",
        start_raw="11:00", end_raw="15:00", crew_ids=[ana])
    assert len(named) == 1
    assert named[0]["crew"] == "Ana Frame"
    assert "Kitchen remodel" in named[0]["job"]
    assert b2.id is not None
    # all-day block conflicts with anything that day
    _b3, named = scheduling.schedule_block(
        db, job=job, date_raw="2026-09-10", crew_ids=[ana])
    assert len(named) >= 2
    # different day: no conflict
    _b4, named = scheduling.schedule_block(
        db, job=job, date_raw="2026-09-11", start_raw="08:00",
        end_raw="12:00", crew_ids=[ana])
    assert named == []
    db.rollback()
    db.close()


def test_transitions_record_actuals_and_keep_plan(app, crew):
    db = _db(app)
    ana, _ = crew
    block, _n = scheduling.schedule_block(
        db, job=_job(db), date_raw="2026-09-12", start_raw="08:00",
        end_raw="16:00", crew_ids=[ana])
    plan = (block.work_date, block.start_time, block.end_time)
    with pytest.raises(scheduling.SchedulingError):
        scheduling.set_block_status(db, block, "completed")  # skip started
    scheduling.set_block_status(db, block, "started")
    assert block.actual_started_at is not None
    scheduling.set_block_status(db, block, "completed")
    assert block.actual_completed_at is not None
    # the PLAN is untouched by reality
    assert (block.work_date, block.start_time, block.end_time) == plan
    with pytest.raises(scheduling.SchedulingError, match="history"):
        scheduling.reschedule_block(db, block, date_raw="2026-09-13")
    db.rollback()
    db.close()


def test_reschedule_moves_plan_and_names_conflicts(app, crew):
    db = _db(app)
    ana, _ = crew
    b1, _n = scheduling.schedule_block(
        db, job=_job(db), date_raw="2026-09-15", start_raw="08:00",
        end_raw="12:00", crew_ids=[ana])
    b2, _n = scheduling.schedule_block(
        db, job=_job(db, "basement-chen"), date_raw="2026-09-16",
        start_raw="08:00", end_raw="12:00", crew_ids=[ana])
    _blk, named = scheduling.reschedule_block(
        db, b2, date_raw="2026-09-15", start_raw="09:00", end_raw="11:00")
    assert b2.work_date == date(2026, 9, 15)
    assert len(named) == 1 and named[0]["crew"] == "Ana Frame"
    db.rollback()
    db.close()


# --- HTTP surfaces -----------------------------------------------------------

def test_schedule_flow_via_http(admin_client, app, crew):
    ana, bo = crew
    response = admin_client.post("/admin/crews/create", data={
        "name": "Cy Deck", "trade": "carpenter", "_csrf": CSRF})
    assert response.status_code == 302
    response = admin_client.post("/jobs/kitchen-smith/schedule", data={
        "work_date": "2026-09-20", "start_time": "08:00",
        "end_time": "12:00", "crew": [str(ana), str(bo)],
        "notes": "frame north wall", "_csrf": CSRF})
    assert response.status_code == 302
    page = admin_client.get("/jobs/kitchen-smith/schedule")
    html = page.get_data(as_text=True)
    assert "2026-09-20" in html and "Ana Frame" in html \
        and "frame north wall" in html
    # week view shows it
    week = admin_client.get("/schedule?week=2026-09-20").get_data(as_text=True)
    assert "Kitchen remodel" in week and "Ana Frame" in week
    # conflict warning surfaces on double-booking
    response = admin_client.post("/jobs/basement-chen/schedule", data={
        "work_date": "2026-09-20", "start_time": "09:00",
        "end_time": "10:00", "crew": [str(ana)], "_csrf": CSRF},
        follow_redirects=True)
    assert "Conflict: Ana Frame" in response.get_data(as_text=True)
    # start -> complete via UI records actuals timestamps
    db = _db(app)
    block = db.query(ScheduleBlock).filter(
        ScheduleBlock.notes == "frame north wall").one()
    public_id = block.public_id
    db.close()
    admin_client.post(f"/schedule/{public_id}/status",
                      data={"status": "started", "_csrf": CSRF})
    admin_client.post(f"/schedule/{public_id}/status",
                      data={"status": "completed", "_csrf": CSRF})
    html = admin_client.get("/jobs/kitchen-smith/schedule").get_data(as_text=True)
    assert "actually started" in html and "completed" in html
    assert "Record actual hours" in html  # explicit human step, never invented


def test_completed_block_feeds_actuals_only_by_human_entry(app, admin_client,
                                                           crew):
    """Completing a block never creates an actual; recording hours is an
    explicit act through the existing actuals boundary."""
    from webapp.models import Actual
    db = _db(app)
    before = db.query(Actual).count()
    db.close()
    ana, _ = crew
    admin_client.post("/jobs/kitchen-smith/schedule", data={
        "work_date": "2026-09-21", "crew": [str(ana)], "_csrf": CSRF})
    db = _db(app)
    block = db.query(ScheduleBlock).filter_by(
        work_date=date(2026, 9, 21)).one()
    scheduling.set_block_status(db, block, "started")
    scheduling.set_block_status(db, block, "completed")
    db.commit()
    assert db.query(Actual).count() == before  # nothing invented
    db.close()
    # the human records the hours explicitly
    admin_client.post("/jobs/kitchen-smith/actuals", data={
        "kind": "labor_hours", "value": "7.5", "soc_code": "47-2031",
        "note": "block 2026-09-21", "_csrf": CSRF})
    db = _db(app)
    assert db.query(Actual).count() == before + 1
    db.close()


def test_end_user_denied_scheduling(app, crew):
    _, email, password = make_end_user(app, email="scheddeny@test.local")
    c = app.test_client()
    login(c, email=email, password=password)
    form = seed_csrf(c)
    assert c.get("/schedule").status_code == 403
    assert c.get("/admin/crews").status_code == 403
    assert c.get("/jobs/kitchen-smith/schedule").status_code == 403
    assert c.post("/jobs/kitchen-smith/schedule", data={
        "work_date": "2026-09-22", **form}).status_code == 403


def test_schedule_survives_restart(app, db_path, crew):
    ana, _ = crew
    db = _db(app)
    block, _n = scheduling.schedule_block(
        db, job=_job(db), date_raw="2026-09-25", start_raw="07:00",
        end_raw="15:00", crew_ids=[ana], notes="restart proof")
    db.commit()
    db.close()
    app.extensions["db_engine"].dispose()
    from webapp import create_app
    app2 = create_app({"DATABASE": str(db_path), "SKIP_MIGRATIONS": True,
                       "SEED_DEMO": False, "SECRET_KEY": "test",
                       "TESTING": True})
    db2 = app2.extensions["session_factory"]()
    fresh = db2.query(ScheduleBlock).filter_by(notes="restart proof").one()
    assert fresh.start_time == "07:00"
    assert len(fresh.assignments) == 1
    assert fresh.assignments[0].crew_member.name == "Ana Frame"
    db2.close()
    app2.extensions["db_engine"].dispose()
