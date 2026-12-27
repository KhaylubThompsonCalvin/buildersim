"""The crew's own phone view (2026-10-12).

Pattern from public pages of field-team apps (Jobber, Fieldwire, 2026-10-12):
the worker opens one screen on the phone and finds today's jobs, the
instructions and checklist, photos, and a timer whose hours feed timesheets
and job costing, so nothing is retyped at the office. Rebuilt on Manors Bid's
own data:
- "My day" comes from the schedule (blocks the member is assigned to)
- the checklist is the assembly's field steps, the same packs that priced
  the work; the pick list is the estimate's material quantities (no prices)
- Finish turns the timer into a labor_hours actual for the member's trade
- a problem report (note, optional photo) stays open until the office
  resolves it
A crew link reaches only jobs its member is scheduled on, and never shows
prices, margins, or the customer's contact details.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from webapp.db import utcnow, local_date
from webapp.models import (
    CrewLink, CrewMember, Job, JobIssue, ScheduleAssignment, ScheduleBlock,
    StepCheck, TimeEntry,
)

LINK_DAYS = 30
MAX_USES = 5000
DAYS_BACK, DAYS_AHEAD = 1, 7


class CrewError(Exception):
    pass


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def create_link(db, member: CrewMember, user) -> tuple[CrewLink, str]:
    secret = secrets.token_urlsafe(24)
    link = CrewLink(crew_member_id=member.id, secret_hash=_digest(secret),
                    created_by_id=user.id if user else None,
                    expires_at=utcnow() + timedelta(days=LINK_DAYS))
    db.add(link)
    db.flush()
    return link, f"{link.public_id}.{secret}"


def resolve(db, token: str) -> tuple[CrewLink, CrewMember] | tuple[None, None]:
    public_id, _, secret = (token or "").partition(".")
    link = db.query(CrewLink).filter_by(public_id=public_id).one_or_none()
    digest = _digest(secret)
    if link is None:
        hmac.compare_digest("x" * 64, digest)
        return None, None
    if not hmac.compare_digest(link.secret_hash, digest):
        return None, None
    member = db.get(CrewMember, link.crew_member_id)
    if (link.revoked_at is not None or link.expires_at <= utcnow()
            or link.use_count >= MAX_USES or member is None or not member.active):
        return None, None
    link.use_count += 1
    link.last_used_at = utcnow()
    db.flush()
    return link, member


def revoke(db, link: CrewLink) -> None:
    if link.revoked_at is None:
        link.revoked_at = utcnow()
        db.flush()


def active_links(db, member: CrewMember) -> list[CrewLink]:
    now = utcnow()
    return [x for x in db.query(CrewLink).filter_by(crew_member_id=member.id)
            .order_by(CrewLink.id.desc()).all()
            if x.revoked_at is None and x.expires_at > now]


def my_blocks(db, member: CrewMember) -> list[ScheduleBlock]:
    today = local_date(utcnow())
    return (db.query(ScheduleBlock)
            .join(ScheduleAssignment, ScheduleAssignment.block_id == ScheduleBlock.id)
            .filter(ScheduleAssignment.crew_member_id == member.id,
                    ScheduleBlock.status != "cancelled",
                    ScheduleBlock.work_date >= today - timedelta(days=DAYS_BACK),
                    ScheduleBlock.work_date <= today + timedelta(days=DAYS_AHEAD))
            .order_by(ScheduleBlock.work_date, ScheduleBlock.start_time).all())


def job_for(db, member: CrewMember, job_public_id: str) -> Job | None:
    """The job, only when the member is scheduled on it in the window."""
    for block in my_blocks(db, member):
        if block.job.public_id == job_public_id:
            return block.job
    return None


# --- the job screen ------------------------------------------------------------

@dataclass(frozen=True)
class Step:
    work_item_uuid: str
    index: int
    text: str
    done: bool
    done_by: str | None


@dataclass(frozen=True)
class Pick:
    description: str
    sku: str
    qty: str
    unit: str


def _qty(value) -> str:
    d = Decimal(str(value)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    s = format(d.normalize(), "f")
    return s


def clock(value) -> str:
    """'08:00' or a time -> '8 AM'; '08:30' -> '8:30 AM'. Blank stays blank."""
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        try:
            hh, mm = (int(x) for x in value.strip().split(":")[:2])
        except ValueError:
            return value
    else:
        hh, mm = value.hour, value.minute
    suffix = "AM" if hh < 12 else "PM"
    h12 = hh % 12 or 12
    return f"{h12} {suffix}" if mm == 0 else f"{h12}:{mm:02d} {suffix}"


def work_view(db, store, job: Job) -> list[dict]:
    """Per work item: its steps (with ticks) and its pick list."""
    view = store.view(job)
    checks = {(c.work_item_uuid, c.step_index): c
              for c in db.query(StepCheck).filter_by(job_id=job.id).all()}
    names = {m.id: m.name for m in db.query(CrewMember).all()}
    sealed = {str(i.id): i for i in view.job.work_items} if view.revisions else {}
    out = []
    for row in job.work_items:
        assembly = store.assembly(row.assembly_id)
        steps = []
        for n, text in enumerate(getattr(assembly, "steps", []) or []):
            c = checks.get((row.item_uuid, n))
            steps.append(Step(row.item_uuid, n, text, c is not None,
                              names.get(c.crew_member_id) if c else None))
        picks = []
        item = sealed.get(str(row.item_uuid))
        if item is not None:
            for line in item.material_lines:
                if Decimal(str(line.qty)) == 0:
                    continue                  # nothing to load (a zero-count input)
                picks.append(Pick(line.description, line.sku, _qty(line.qty), line.unit))
        out.append({"name": row.name, "uuid": row.item_uuid, "steps": steps, "picks": picks,
                    "rate": getattr(assembly, "pricing", "cost") == "rate"})
    return out


COUNT_UNITS = {"door", "wall", "repair", "unit", "bathroom", "window"}


def plural(unit: str, qty) -> str:
    """'3 door' reads as '3 doors' for countable units; measures (sf, lf, ea, gal) stay as they are."""
    try:
        many = Decimal(str(qty)) != 1
    except Exception:  # noqa: BLE001
        return unit
    return unit + "s" if many and unit in COUNT_UNITS else unit


def toggle_step(db, member: CrewMember, job: Job, work_item_uuid: str, index: int) -> bool:
    if work_item_uuid not in {w.item_uuid for w in job.work_items}:
        raise CrewError("That step is not on this job.")
    row = (db.query(StepCheck).filter_by(job_id=job.id, work_item_uuid=work_item_uuid,
                                          step_index=index).one_or_none())
    if row is None:
        db.add(StepCheck(job_id=job.id, work_item_uuid=work_item_uuid,
                         step_index=index, crew_member_id=member.id))
        db.flush()
        return True
    db.delete(row)
    db.flush()
    return False


# --- the timer -------------------------------------------------------------------

def running(db, member: CrewMember, job: Job) -> TimeEntry | None:
    return (db.query(TimeEntry).filter_by(job_id=job.id, crew_member_id=member.id,
                                          ended_at=None).one_or_none())


def start(db, member: CrewMember, job: Job) -> TimeEntry:
    if running(db, member, job) is not None:
        raise CrewError("The timer is already running for this job.")
    other = db.query(TimeEntry).filter_by(crew_member_id=member.id, ended_at=None).first()
    if other is not None:
        raise CrewError("Finish the other job's timer first.")
    entry = TimeEntry(job_id=job.id, crew_member_id=member.id, started_at=utcnow())
    db.add(entry)
    db.flush()
    return entry


def finish(db, store, member: CrewMember, job: Job) -> TimeEntry:
    entry = running(db, member, job)
    if entry is None:
        raise CrewError("The timer is not running for this job.")
    entry.ended_at = utcnow()
    seconds = Decimal((entry.ended_at - entry.started_at).total_seconds())
    hours = (seconds / Decimal(3600)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    entry.hours = str(hours)
    if hours > 0:
        actual = store.record_actual(
            store.view(job), kind="labor_hours", value=hours, unit="hr",
            soc_code=member.soc_code or None,
            note=(f"Timer: {member.name}, {entry.started_at:%Y-%m-%d %H:%M} to "
                  f"{entry.ended_at:%H:%M} UTC"))
        entry.actual_id = actual.id
    db.flush()
    return entry


def hours_logged(db, job: Job) -> Decimal:
    return sum((Decimal(e.hours) for e in db.query(TimeEntry).filter_by(job_id=job.id).all()
                if e.hours), Decimal("0"))


# --- problems --------------------------------------------------------------------

def report_issue(db, member: CrewMember, job: Job, note: str, photo=None) -> JobIssue:
    note = (note or "").strip()
    if not note:
        raise CrewError("Say what the problem is.")
    issue = JobIssue(job_id=job.id, crew_member_id=member.id, note=note[:500],
                     photo_id=photo.id if photo else None)
    db.add(issue)
    db.flush()
    return issue


def open_issues(db, job: Job) -> list[JobIssue]:
    return (db.query(JobIssue).filter_by(job_id=job.id, status="open")
            .order_by(JobIssue.id.desc()).all())


def resolve_issue(db, issue: JobIssue) -> None:
    if issue.status == "open":
        issue.status = "resolved"
        issue.resolved_at = utcnow()
        db.flush()


# --- the office summary ------------------------------------------------------------

def progress(db, store, job: Job) -> dict:
    items = work_view(db, store, job)
    steps = [s for i in items for s in i["steps"]]
    estimated = Decimal("0")
    view = store.view(job)
    if view.revisions:
        for item in view.job.work_items:
            for line in item.labor_lines:
                estimated += Decimal(str(line.hours))
    return {"steps_done": sum(1 for s in steps if s.done), "steps_total": len(steps),
            "hours": hours_logged(db, job), "hours_estimated": estimated.quantize(Decimal("0.01")),
            "issues": open_issues(db, job),
            "running": db.query(TimeEntry).filter_by(job_id=job.id, ended_at=None).count()}
