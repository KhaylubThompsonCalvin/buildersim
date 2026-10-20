"""Read-only job progress for the job page (UX sprint 2026-10-12).

Summarizes where a job stands in the contractor's order of work: Measure,
Estimate, Proposal, Schedule, Actual costs. It only counts existing rows and
asks the existing proposal view model whether a proposal can be shown; it
never computes a price, changes data, or turns an unknown into a zero.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    endpoint: str
    status: str          # plain words for the contractor
    state: str           # "todo" | "started" | "ready" | "blocked"


def job_progress(db, store, view, business: dict) -> dict:
    from webapp.models import Actual, ScheduleBlock, User
    from webapp.viewmodels import ProposalBlocked, client_proposal

    measurements = view.measurements
    usable = [m for m in measurements if m.usable]
    items = view.row.work_items
    gaps = len([g for g in view.report.gaps
                if g.kind in ("unresolved", "seed", "setting")])
    blocks = db.execute(
        select(ScheduleBlock.status, func.count())
        .where(ScheduleBlock.job_id == view.row.id)
        .group_by(ScheduleBlock.status)).all()
    by_status = {status: n for status, n in blocks}
    planned = sum(n for s, n in by_status.items() if s != "cancelled")
    finished = by_status.get("completed", 0)
    actuals = db.scalar(
        select(func.count()).select_from(Actual)
        .where(Actual.job_id == view.row.id)) or 0
    try:
        client_proposal(view, store, business.get("name"),
                        business.get("proposal_terms"))
        proposal_ok, proposal_reason = True, ""
    except ProposalBlocked as blocked:
        proposal_ok = False
        proposal_reason = "; ".join(blocked.reasons)

    def plural(n, word):
        return f"{n} {word}{'' if n == 1 else 's'}"

    steps = [
        Step("measure", "Measure", "measure.measure",
             (f"{plural(len(usable), 'confirmed measurement')}"
              + (f", {len(measurements) - len(usable)} waiting" if len(measurements) > len(usable) else ""))
             if measurements else "not started",
             "started" if usable else "todo"),
        Step("estimate", "Estimate", "jobs.estimate",
             (plural(len(items), "work item")
              + (f", {plural(gaps, 'number')} still {'needs' if gaps == 1 else 'need'} a source" if gaps else ""))
             if items else "nothing to price yet",
             "started" if items else "todo"),
        Step("proposal", "Proposal", "jobs.proposal",
             ("ready to review" if not gaps
              else f"preview ready; {plural(gaps, 'number')} still {'needs' if gaps == 1 else 'need'} a source first")
             if proposal_ok else "not ready yet",
             "ready" if proposal_ok else ("blocked" if items else "todo")),
        Step("schedule", "Schedule", "schedule.job_schedule",
             (f"{plural(planned, 'work block')} planned"
              + (f", {finished} completed" if finished else "")) if planned else "not scheduled",
             "started" if planned else "todo"),
        Step("actuals", "Actual costs", "jobs.actuals",
             f"{actuals} {'entry' if actuals == 1 else 'entries'} recorded" if actuals else "none recorded",
             "started" if actuals else "todo"),
    ]
    if not items:
        next_key = "measure"        # the Measure page holds the suggestions once values are confirmed
    elif not proposal_ok:
        next_key = "estimate"
    elif not planned:
        next_key = "proposal"
    elif finished and not actuals:
        next_key = "actuals"
    else:
        next_key = "schedule"
    from webapp.services import approvals
    approval = approvals.latest(db, view.row.id)
    if approval is not None:
        when = approval.approved_at.strftime("%Y-%m-%d")
        words = (f"approved by {approval.signer_name} on {when}"
                 if approval.revision_number == view.revision_number else
                 f"version {approval.revision_number} approved on {when}; "
                 f"changed since (now version {view.revision_number})")
        steps[2] = Step("proposal", "Proposal", "jobs.proposal", words,
                        "ready" if approval.revision_number == view.revision_number else "blocked")
        if approval.revision_number == view.revision_number and next_key == "proposal":
            next_key = "schedule"      # approved: the next real step is planning the work
    owner = db.get(User, view.row.owner_user_id) if view.row.owner_user_id else None
    return {
        "steps": steps,
        "next": next_key,
        "proposal_reason": proposal_reason,
        "portal_email": owner.email if owner else None,
    }
