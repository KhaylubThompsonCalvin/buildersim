"""Change orders (brother pilot slice 3, 2026-10-15).

A change order compares the version the customer signed with the current version: which work items were
added, removed, or changed, and the difference in the total. The contractor sends it with a reason; the
customer signs it (which approves the current version through the normal approval) or declines it.
Append-only: a sent change order is never edited; a newer change makes a newer change order.
"""
from __future__ import annotations

import json
from decimal import Decimal

from webapp.db import utcnow
from webapp.models import ChangeOrder
from webapp.services import approvals


class ChangeError(ValueError):
    pass


def _items(revision) -> dict[str, dict]:
    return {str(i.id): {"name": i.name, "assembly_id": i.assembly_id,
                        "inputs": {k: str(v) for k, v in i.inputs.items()}}
            for i in revision.job.work_items}


def diff(store, view) -> dict | None:
    """What changed since the customer signed; None when nothing was signed or nothing changed."""
    approval = approvals.latest(store.db, view.row.id)
    if approval is None or not view.revisions:
        return None
    signed = next((r for r in view.revisions if r.number == approval.revision_number), None)
    current = view.revisions[-1]
    if signed is None or current.number == signed.number:
        return None
    before, after = _items(signed), _items(current)
    added = [after[k] for k in after if k not in before]
    removed = [before[k] for k in before if k not in after]
    changed = [{"name": after[k]["name"], "before": before[k]["inputs"], "after": after[k]["inputs"]}
               for k in after if k in before and before[k] != after[k]]
    if not (added or removed or changed) and signed.rollup.total == current.rollup.total:
        return None
    if signed.rollup.total is None or current.rollup.total is None:
        raise ChangeError("Both versions need a price before a change order can be sent.")
    delta = (current.rollup.total - signed.rollup.total).quantize(Decimal("0.01"))
    return {"from_revision": signed.number, "to_revision": current.number, "added": added, "removed": removed,
            "changed": changed, "delta": str(delta), "signed_total": str(signed.rollup.total),
            "new_total": str(current.rollup.total)}


def for_job(db, job_id: int) -> list[ChangeOrder]:
    return db.query(ChangeOrder).filter_by(job_id=job_id).order_by(ChangeOrder.number).all()


def create(db, *, row, d: dict, reason: str) -> ChangeOrder:
    reason = " ".join((reason or "").split())
    if d is None:
        raise ChangeError("Nothing to change yet: the customer has not signed, or nothing changed since.")
    if len(reason) < 3:
        raise ChangeError("Say why the scope changed.")
    number = len(for_job(db, row.id)) + 1
    co = ChangeOrder(job_id=row.id, number=number, from_revision=d["from_revision"], to_revision=d["to_revision"],
                     reason=reason[:2000], delta=d["delta"], status="sent",
                     lines_json=json.dumps({k: d[k] for k in ("added", "removed", "changed", "signed_total", "new_total")}))
    db.add(co)
    db.flush()
    return co


def lines(co: ChangeOrder) -> dict:
    return json.loads(co.lines_json)


def approve(db, *, co: ChangeOrder, row, current_revision: int, total: str, user, signer_name: str, agreed: bool) -> ChangeOrder:
    if co.status != "sent":
        raise ChangeError("This change order was already answered.")
    if co.to_revision != current_revision:
        raise ChangeError("The estimate changed again since this change order was sent; ask for a new one.")
    approvals.approve(db, row=row, revision_number=co.to_revision, total=total, user=user,
                      signer_name=signer_name, agreed=agreed)        # also marks this change order approved
    if co.status == "sent":                                            # the same version was approved before: settle it here
        co.status, co.decided_at = "approved", utcnow()
        co.signer_user_id, co.signer_name = user.id, " ".join(signer_name.split())
    db.flush()
    return co


def decline(db, *, co: ChangeOrder, user) -> ChangeOrder:
    if co.status != "sent":
        raise ChangeError("This change order was already answered.")
    co.status, co.decided_at, co.signer_user_id = "declined", utcnow(), user.id
    db.flush()
    return co
