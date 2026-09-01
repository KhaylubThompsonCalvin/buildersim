"""Scheduling and crew workflow.

Planned time and actual time are distinct by construction: the plan
(work_date, start/end) never changes when work starts or completes; the
actual timestamps are recorded then, and actual labor HOURS only exist
when a human records them through the actuals boundary. Conflicts are
NAMED, never silently allowed and never hard-blocked (a job site
sometimes double-books deliberately; the human decides).
"""
from __future__ import annotations

import re
from datetime import date, datetime

from webapp.db import utcnow
from webapp.models import CrewMember, Job, ScheduleAssignment, ScheduleBlock

TIME_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


class SchedulingError(Exception):
    pass


# --- crew --------------------------------------------------------------------

def create_crew_member(db, *, name: str, trade: str, soc_code: str = "",
                       notes: str = "") -> CrewMember:
    name = name.strip()
    trade = trade.strip()
    if not name or len(name) > 128:
        raise SchedulingError("Crew member name is required (max 128).")
    if not trade or len(trade) > 64:
        raise SchedulingError("Trade is required (max 64).")
    member = CrewMember(name=name, trade=trade,
                        soc_code=soc_code.strip() or None,
                        notes=notes.strip() or None)
    db.add(member)
    db.flush()
    return member


def set_crew_active(db, member: CrewMember, active: bool) -> None:
    member.active = active
    db.flush()


# --- blocks ------------------------------------------------------------------

def _parse_times(start_raw: str, end_raw: str) -> tuple[str | None, str | None]:
    start = start_raw.strip() or None
    end = end_raw.strip() or None
    if (start is None) != (end is None):
        raise SchedulingError("Give both start and end times, or neither.")
    if start is not None:
        if not TIME_RE.match(start) or not TIME_RE.match(end):
            raise SchedulingError("Times must be HH:MM (24 hour).")
        if start >= end:
            raise SchedulingError("Start time must be before end time.")
    return start, end


def _overlaps(a: ScheduleBlock, date_: date, start: str | None,
              end: str | None) -> bool:
    if a.work_date != date_ or a.status == "cancelled":
        return False
    if a.start_time is None or start is None:
        return True  # an untimed block occupies the whole day
    return a.start_time < end and start < a.end_time


def conflicts_for(db, crew_ids: list[int], work_date: date,
                  start: str | None, end: str | None,
                  exclude_block_id: int | None = None) -> list[dict]:
    """Named conflicts: which crew member, which block, which job."""
    found = []
    if not crew_ids:
        return found
    rows = (db.query(ScheduleAssignment)
            .join(ScheduleAssignment.block)
            .filter(ScheduleAssignment.crew_member_id.in_(crew_ids),
                    ScheduleBlock.work_date == work_date).all())
    for assignment in rows:
        block = assignment.block
        if exclude_block_id is not None and block.id == exclude_block_id:
            continue
        if _overlaps(block, work_date, start, end):
            job = db.get(Job, block.job_id)
            found.append({
                "crew": assignment.crew_member.name,
                "job": job.name if job else "?",
                "block": block.public_id,
                "when": f"{block.work_date.isoformat()} "
                        f"{block.start_time or 'all day'}"
                        + (f"-{block.end_time}" if block.end_time else ""),
            })
    return found


def schedule_block(db, *, job: Job, date_raw: str, start_raw: str = "",
                   end_raw: str = "", crew_ids: list[int] | None = None,
                   work_item_uuid: str | None = None, notes: str = "",
                   ) -> tuple[ScheduleBlock, list[dict]]:
    """Create a planned block. Returns (block, named_conflicts)."""
    try:
        work_date = datetime.strptime(date_raw.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise SchedulingError("Work date must be YYYY-MM-DD.") from None
    start, end = _parse_times(start_raw, end_raw)
    crew_ids = crew_ids or []
    members = (db.query(CrewMember)
               .filter(CrewMember.id.in_(crew_ids)).all()) if crew_ids else []
    if len(members) != len(set(crew_ids)):
        raise SchedulingError("Unknown crew member selected.")
    if any(not member.active for member in members):
        raise SchedulingError("Inactive crew members cannot be scheduled.")
    named = conflicts_for(db, crew_ids, work_date, start, end)
    block = ScheduleBlock(
        job_id=job.id, work_item_uuid=work_item_uuid or None,
        work_date=work_date, start_time=start, end_time=end,
        notes=notes.strip() or None,
    )
    db.add(block)
    db.flush()
    for member in members:
        db.add(ScheduleAssignment(block_id=block.id,
                                  crew_member_id=member.id))
    db.flush()
    return block, named


def reschedule_block(db, block: ScheduleBlock, *, date_raw: str,
                     start_raw: str = "", end_raw: str = "",
                     ) -> tuple[ScheduleBlock, list[dict]]:
    if block.status in ("completed", "cancelled"):
        raise SchedulingError(
            f"A {block.status} block is history; schedule a new one.")
    try:
        work_date = datetime.strptime(date_raw.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise SchedulingError("Work date must be YYYY-MM-DD.") from None
    start, end = _parse_times(start_raw, end_raw)
    crew_ids = [a.crew_member_id for a in block.assignments]
    named = conflicts_for(db, crew_ids, work_date, start, end,
                          exclude_block_id=block.id)
    block.work_date = work_date
    block.start_time = start
    block.end_time = end
    db.flush()
    return block, named


_TRANSITIONS = {
    ("planned", "started"), ("started", "completed"),
    ("planned", "cancelled"), ("started", "cancelled"),
}


def set_block_status(db, block: ScheduleBlock, new_status: str) -> None:
    if (block.status, new_status) not in _TRANSITIONS:
        raise SchedulingError(
            f"Cannot move a {block.status} block to {new_status}.")
    block.status = new_status
    now = utcnow()
    if new_status == "started":
        block.actual_started_at = now
    elif new_status == "completed":
        block.actual_completed_at = now
    db.flush()


def week_of(anchor: date) -> list[date]:
    from datetime import timedelta
    monday = anchor - timedelta(days=anchor.weekday())
    return [monday + timedelta(days=i) for i in range(7)]


def blocks_for_week(db, days: list[date]) -> dict[date, list[ScheduleBlock]]:
    rows = (db.query(ScheduleBlock)
            .filter(ScheduleBlock.work_date.in_(days))
            .order_by(ScheduleBlock.work_date, ScheduleBlock.start_time)
            .all())
    by_day: dict[date, list[ScheduleBlock]] = {d: [] for d in days}
    for block in rows:
        by_day[block.work_date].append(block)
    return by_day
