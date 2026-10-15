"""Customer approval of a proposal (R3, 2026-10-12).

An approval records who approved, the name they typed, when, which price
version, and the total they saw. It is append-only: a later reprice never
edits it; the job page compares the approved version with the current one.
No IP address or device data is stored (the owner may decide otherwise).
Not legal advice: whether a typed name is a binding signature where the
owner works is for the owner to confirm.
"""
from __future__ import annotations

from sqlalchemy import select

from webapp.models import ProposalApproval


class ApprovalError(ValueError):
    pass


def latest(db, job_id: int) -> ProposalApproval | None:
    return db.scalars(
        select(ProposalApproval).where(ProposalApproval.job_id == job_id)
        .order_by(ProposalApproval.id.desc())).first()


def approve(db, *, row, revision_number: int, total: str, user,
            signer_name: str, agreed: bool) -> ProposalApproval:
    name = " ".join((signer_name or "").split())
    if not agreed:
        raise ApprovalError("Tick the box to confirm you accept the scope and price.")
    if len(name) < 2:
        raise ApprovalError("Type your full name to sign.")
    if len(name) > 128:
        raise ApprovalError("That name is too long.")
    existing = latest(db, row.id)
    if existing is not None and existing.revision_number == revision_number:
        return existing          # approving the same version twice changes nothing
    approval = ProposalApproval(job_id=row.id, revision_number=revision_number,
                                total=total, signer_user_id=user.id,
                                signer_name=name)
    db.add(approval)
    row.status = "won"
    from webapp.models import ChangeOrder
    from webapp.db import utcnow
    for co in db.query(ChangeOrder).filter_by(job_id=row.id, status="sent", to_revision=revision_number).all():
        co.status, co.decided_at, co.signer_user_id, co.signer_name = "approved", utcnow(), user.id, name   # same version, same signature
    db.flush()
    return approval
