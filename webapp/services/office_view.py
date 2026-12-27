"""Read-only display helpers for the office screens (field-ledger redesign, 2026-10-20).

Groups what the app already stores so Today, Jobs, and a job can show it the way the design boards
do: work per unit with its unit tag, and the day's sections (from the crew, to quote, crew today,
to bill, waiting on payment). Nothing here prices, rolls up, validates, or writes: amounts are the
existing rate-card amounts (invoices.rate_amount) and an unknown stays unknown (None), never zero.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from webapp.db import short_day, to_local

#: "Unit 204 - Apartment painting" names unit 204 (the same rule as services.proof).
_UNIT_IN_NAME = re.compile(r"^\s*unit\s+([A-Za-z0-9][A-Za-z0-9-]*)\s*(?:[-:]\s*)?(.*)$", re.IGNORECASE)


def _natural(text: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text)]


def day_label(d: date) -> str:
    """'Tue, Oct 20' (no zero padding, works on every platform)."""
    return f"{d:%a}, {d:%b} {d.day}"


def missing_words(gaps: int) -> str:
    """The open gaps in a turnover crew's words ('2 prices or rates missing'); blank when nothing is open."""
    return f"{gaps} price{'' if gaps == 1 else 's'} or rate{'' if gaps == 1 else 's'} missing" if gaps else ""


@dataclass
class UnitLine:
    name: str                       # the work, without the "Unit 204 -" prefix
    details: str                    # rate-card choices and counts in plain words
    amount: Decimal | None          # rate-card amount; None when not wholly rate-card work


@dataclass
class UnitSummary:
    number: str
    size: str | None = None
    lines: list[UnitLine] = field(default_factory=list)

    @property
    def subtotal(self) -> Decimal | None:
        """The sum of the unit's rate-card amounts; None when any line has no rate-card amount."""
        if not self.lines or any(ln.amount is None for ln in self.lines):
            return None
        return sum((ln.amount for ln in self.lines), Decimal(0))

    @property
    def unpriced(self) -> int:
        return sum(1 for ln in self.lines if ln.amount is None)


def units(view, store) -> list[UnitSummary]:
    """The job's work grouped by the unit each item names. Empty when no item names a unit."""
    from webapp.services.invoices import rate_amount
    from webapp.viewmodels import rate_details, short_pack_name
    found: dict[str, UnitSummary] = {}
    for item in view.job.work_items:
        m = _UNIT_IN_NAME.match(item.name or "")
        if not m:
            continue
        number = m.group(1)[:24]
        u = found.setdefault(number, UnitSummary(number))
        assembly = store.assembly(item.assembly_id) if store is not None else None
        size = (item.inputs or {}).get("unit_type")
        if size and not u.size:
            u.size = str(size)
        name = m.group(2).strip() or (short_pack_name(assembly.name) if assembly else item.name)
        details = rate_details(assembly, item) if assembly is not None else ""
        name = name[:1].upper() + name[1:]
        u.lines.append(UnitLine(name=name, details=details, amount=rate_amount(item)))
    return sorted(found.values(), key=lambda u: _natural(u.number))


def unit_tags(view, store) -> list[tuple[str, str | None]]:
    return [(u.number, u.size) for u in units(view, store)]


# --- Today ---------------------------------------------------------------------------------------

@dataclass
class Row:
    title: str
    href: str
    meta: str = ""
    action: str = ""                # a blue verb on the right ("Review", "Send invoice")
    status: str = ""                # a quiet word on the right ("In progress")
    tags: list[tuple[str, str | None]] = field(default_factory=list)
    attention: bool = False         # meta line in the attention colour (overdue, a problem)


def today_sections(db, store, url_for, today: date) -> dict[str, list[Row]]:
    """The Today board's sections, each from stored rows only. A section with nothing is empty."""
    from webapp.models import CrewMember, Invoice, JobIssue, ScheduleBlock
    from webapp.services import invoices as inv_service
    from webapp.services import proof

    views = store.all_jobs()
    by_id = {v.row.id: v for v in views}
    crew_names = {c.id: c.name for c in db.query(CrewMember).all()}

    from_crew = []
    for issue in (db.query(JobIssue).filter_by(status="open").order_by(JobIssue.created_at).all()):
        v = by_id.get(issue.job_id)
        if v is None:
            continue
        who = crew_names.get(issue.crew_member_id) or "The crew"
        meta = f"{who} · {short_day(issue.created_at, today)}"
        if issue.photo_id:
            meta += " · photo attached"
        note = issue.note if len(issue.note) <= 80 else issue.note[:77].rstrip() + "..."
        from_crew.append(Row(title=f"{note} · {v.name}", href=url_for("jobs.estimate", slug=v.slug) + "#crew",
                             meta=meta, action="Review"))

    to_quote = []
    for v in sorted((v for v in views if v.status == "draft"), key=lambda v: v.priced_on, reverse=True):
        gaps = len([g for g in v.report.gaps if g.kind in ("unresolved", "seed", "setting")])
        if not v.row.work_items:
            meta = "Nothing priced yet"
        elif v.rollup.cost_only:
            meta = "Cost only, not a price yet"
        elif gaps:
            meta = missing_words(gaps)
        else:
            meta = f"Draft, {len(v.row.work_items)} work item{'' if len(v.row.work_items) == 1 else 's'}"
        to_quote.append(Row(title=v.name, href=url_for("jobs.estimate", slug=v.slug), meta=meta,
                            tags=unit_tags(v, store), attention=bool(gaps)))

    crew_today = []
    blocks = (db.query(ScheduleBlock)
              .filter(ScheduleBlock.work_date == today, ScheduleBlock.status.in_(("planned", "started")))
              .order_by(ScheduleBlock.start_time).all())
    for b in blocks:
        v = by_id.get(b.job_id)
        if v is None:
            continue
        names = ", ".join(a.crew_member.name for a in b.assignments) or "No crew assigned"
        if b.status == "started" and b.actual_started_at:
            meta, status = f"{names} · started {to_local(b.actual_started_at):%I:%M %p}".replace("started 0", "started "), "In progress"
        elif b.start_time:
            meta, status = f"{names} · {b.start_time} to {b.end_time}", "Today"
        else:
            meta, status = f"{names} · not started", "Today"
        crew_today.append(Row(title=v.name, href=url_for("schedule.job_schedule", slug=v.slug),
                              meta=meta, status=status))

    to_bill = []
    for v in views:
        if inv_service.signed_version(db, v) is None:
            continue
        taken = inv_service.billed(db, v.row.id)
        open_items = [i for i in v.job.work_items
                      if inv_service.rate_amount(i) is not None and str(i.id) not in taken]
        if not open_items:
            continue
        open_units = {m.group(1)[:24] for i in open_items if (m := _UNIT_IN_NAME.match(i.name or ""))}
        tags = [(n, s) for n, s in unit_tags(v, store) if n in open_units]
        proved = {u.unit for u in proof.for_job(db, v.row, staged_only=True).units if u.proved}
        meta = f"Signed · {len(open_items)} item{'' if len(open_items) == 1 else 's'} not billed yet"
        if open_units and open_units <= proved:
            meta += " · before and after photos in"
        to_bill.append(Row(title=v.name, href=url_for("jobs.invoice_new", slug=v.slug), meta=meta,
                           action="Bill a unit", tags=tags))

    waiting = []
    for inv in (db.query(Invoice).filter_by(status="sent").order_by(Invoice.issued_on).all()):
        v = by_id.get(inv.job_id)
        if v is None:
            continue
        age = (today - inv.issued_on).days
        late = today > inv.due_on
        meta = (f"Sent {inv.issued_on:%b} {inv.issued_on.day} · {age} day{'' if age == 1 else 's'} old · "
                + (f"past due since {inv.due_on:%b} {inv.due_on.day}" if late
                   else f"due {inv.due_on:%b} {inv.due_on.day}"))
        waiting.append(Row(title=f"Invoice {inv.number} · {v.name} · ${Decimal(inv.total):,.2f}",
                           href=url_for("jobs.invoice_view", slug=v.slug, number=inv.number),
                           meta=meta, tags=[(inv.unit, dict(unit_tags(v, store)).get(inv.unit))],
                           attention=late))

    return {"from_crew": from_crew, "to_quote": to_quote, "crew_today": crew_today,
            "to_bill": to_bill, "waiting": waiting}
