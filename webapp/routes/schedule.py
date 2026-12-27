"""Scheduling surfaces: crews, week view, per-job schedule (admin only)."""
from __future__ import annotations

from datetime import datetime

from flask import (
    Blueprint, abort, g, redirect, render_template, request, url_for,
)

from webapp.db import utcnow, local_date
from webapp.models import CrewMember, Job, ScheduleBlock
from webapp.security import admin_required
from webapp.services import scheduling

bp = Blueprint("schedule", __name__)


def crews_context() -> dict:
    from webapp.services import crew as crew_service
    rows = g.db.query(CrewMember).order_by(CrewMember.name).all()
    return {"rows": rows, "error": request.args.get("error"),
            "links": {m.id: crew_service.active_links(g.db, m) for m in rows}}


@bp.get("/admin/crews")
@admin_required
def crews():
    return render_template("admin/crews.html", new_link=None, **crews_context())


@bp.post("/admin/crews/create")
@admin_required
def crew_create():
    try:
        scheduling.create_crew_member(
            g.db, name=request.form.get("name", ""),
            trade=request.form.get("trade", ""),
            soc_code=request.form.get("soc_code", ""),
            notes=request.form.get("notes", ""))
    except scheduling.SchedulingError as exc:
        return redirect(url_for("schedule.crews", error=str(exc)))
    return redirect(url_for("schedule.crews"))


@bp.post("/admin/crews/<public_id>/toggle")
@admin_required
def crew_toggle(public_id: str):
    member = (g.db.query(CrewMember)
              .filter_by(public_id=public_id).one_or_none())
    if member is None:
        abort(404)
    scheduling.set_crew_active(g.db, member, not member.active)
    return redirect(url_for("schedule.crews"))


@bp.get("/schedule")
@admin_required
def week_view():
    anchor_raw = request.args.get("week", "")
    try:
        anchor = datetime.strptime(anchor_raw, "%Y-%m-%d").date() \
            if anchor_raw else local_date(utcnow())
    except ValueError:
        anchor = local_date(utcnow())
    days = scheduling.week_of(anchor)
    by_day = scheduling.blocks_for_week(g.db, days)
    jobs_by_id = {j.id: j for j in g.db.query(Job).all()}
    from datetime import timedelta
    return render_template(
        "schedule_week.html", days=days, by_day=by_day,
        jobs_by_id=jobs_by_id,
        prev_week=(days[0] - timedelta(days=7)).isoformat(),
        next_week=(days[0] + timedelta(days=7)).isoformat())


def _job_or_404(slug: str):
    view = g.store.get(slug)
    if view is None:
        abort(404)
    return view


@bp.get("/jobs/<slug>/schedule")
@admin_required
def job_schedule(slug: str):
    view = _job_or_404(slug)
    blocks = (g.db.query(ScheduleBlock).filter_by(job_id=view.row.id)
              .order_by(ScheduleBlock.work_date).all())
    crew = (g.db.query(CrewMember).filter_by(active=True)
            .order_by(CrewMember.name).all())
    return render_template(
        "job_schedule.html", j=view, blocks=blocks, crew=crew,
        error=request.args.get("error"),
        conflicts=request.args.getlist("conflict"))


@bp.post("/jobs/<slug>/schedule")
@admin_required
def job_schedule_create(slug: str):
    view = _job_or_404(slug)
    crew_ids = [int(v) for v in request.form.getlist("crew")
                if v.isdigit()]
    try:
        _block, named = scheduling.schedule_block(
            g.db, job=view.row,
            date_raw=request.form.get("work_date", ""),
            start_raw=request.form.get("start_time", ""),
            end_raw=request.form.get("end_time", ""),
            crew_ids=crew_ids,
            work_item_uuid=request.form.get("work_item") or None,
            notes=request.form.get("notes", ""))
    except scheduling.SchedulingError as exc:
        return redirect(url_for("schedule.job_schedule", slug=slug,
                                error=str(exc)))
    warnings = [f"{c['crew']} is already on {c['job']} ({c['when']})"
                for c in named]
    return redirect(url_for("schedule.job_schedule", slug=slug,
                            conflict=warnings))


def _block_or_404(public_id: str) -> ScheduleBlock:
    block = (g.db.query(ScheduleBlock)
             .filter_by(public_id=public_id).one_or_none())
    if block is None:
        abort(404)
    return block


@bp.post("/schedule/<public_id>/status")
@admin_required
def block_status(public_id: str):
    block = _block_or_404(public_id)
    job = g.db.get(Job, block.job_id)
    try:
        scheduling.set_block_status(
            g.db, block, request.form.get("status", ""))
    except scheduling.SchedulingError as exc:
        return redirect(url_for("schedule.job_schedule",
                                slug=job.public_id, error=str(exc)))
    return redirect(url_for("schedule.job_schedule", slug=job.public_id))


@bp.post("/schedule/<public_id>/reschedule")
@admin_required
def block_reschedule(public_id: str):
    block = _block_or_404(public_id)
    job = g.db.get(Job, block.job_id)
    try:
        _block, named = scheduling.reschedule_block(
            g.db, block,
            date_raw=request.form.get("work_date", ""),
            start_raw=request.form.get("start_time", ""),
            end_raw=request.form.get("end_time", ""))
    except scheduling.SchedulingError as exc:
        return redirect(url_for("schedule.job_schedule",
                                slug=job.public_id, error=str(exc)))
    warnings = [f"{c['crew']} is already on {c['job']} ({c['when']})"
                for c in named]
    return redirect(url_for("schedule.job_schedule", slug=job.public_id,
                            conflict=warnings))
