"""Per-unit invoices (brother pilot, direction A, 2026-10-15).

A turnover crew bills each unit when it is done. An invoice holds rate-card work items from the version
the customer signed, at their signed amounts: rate-card prices are selling prices, so a single item's
price is defined on its own (an estimated item's price only exists for the whole job, so it is refused).
No payment is taken here; the office records the payment it received.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func

from webapp.db import utcnow, local_date
from webapp.models import Invoice
from webapp.services import approvals

MAX_DUE_DAYS = 120


class InvoiceError(ValueError):
    pass


def for_job(db, job_id: int) -> list[Invoice]:
    return db.query(Invoice).filter_by(job_id=job_id).order_by(Invoice.number).all()


def lines(inv: Invoice) -> list[dict]:
    return json.loads(inv.lines_json)


def billed(db, job_id: int) -> dict[str, int]:
    """Work item id -> invoice number, for invoices that are not void."""
    out: dict[str, int] = {}
    for inv in for_job(db, job_id):
        if inv.status != "void":
            for item_id in json.loads(inv.item_ids_json):
                out[item_id] = inv.number
    return out


def rate_amount(item) -> Decimal | None:
    """The item's billable amount, or None when it is not wholly rate-card work."""
    if not item.valid or item.labor_lines or not item.material_lines:
        return None
    if not all(ln.rate and ln.extended is not None for ln in item.material_lines):
        return None
    return sum((ln.extended for ln in item.material_lines), Decimal(0)).quantize(Decimal("0.01"))


def signed_version(db, view) -> int | None:
    approval = approvals.latest(db, view.row.id)
    if approval is None or approval.revision_number != view.revision_number:
        return None
    return approval.revision_number


def create(db, store, view, *, unit: str, item_ids: list[str], due_days) -> Invoice:
    unit = " ".join((unit or "").split())[:24]
    if not unit:
        raise InvoiceError("Name the unit this invoice is for.")
    try:
        due_days = int(due_days)
    except (TypeError, ValueError):
        raise InvoiceError("Days until due must be a whole number.") from None
    if not 0 <= due_days <= MAX_DUE_DAYS:
        raise InvoiceError(f"Days until due must be between 0 and {MAX_DUE_DAYS}.")
    if signed_version(db, view) is None:
        raise InvoiceError("The customer has not signed the current version. Send a change order and "
                           "have them sign it before billing.")
    items = {str(i.id): i for i in view.job.work_items}
    chosen = [items.get(i) for i in dict.fromkeys(item_ids)]
    if not chosen:
        raise InvoiceError("Pick the work this invoice bills.")
    if None in chosen:
        raise InvoiceError("That work item is not on the signed version.")
    taken = billed(db, view.row.id)
    out_lines, total = [], Decimal(0)
    for item in chosen:
        if str(item.id) in taken:
            raise InvoiceError(f"{item.name} is already billed on invoice {taken[str(item.id)]}.")
        if rate_amount(item) is None:
            raise InvoiceError(f"{item.name} is estimated work; its price is only defined for the whole job, "
                               "so it cannot go on a per-unit invoice.")
        for ln in item.material_lines:
            if ln.qty == 0 or not ln.extended:
                continue
            amount = ln.extended.quantize(Decimal("0.01"))
            out_lines.append({"item": item.name, "sku": ln.sku, "description": ln.description,
                              "qty": str(ln.qty.normalize()), "unit": ln.unit,
                              "unit_price": str(ln.unit_cost.value), "amount": str(amount)})
            total += amount
    number = (db.query(func.max(Invoice.number)).scalar() or 0) + 1
    today = local_date(utcnow())
    inv = Invoice(job_id=view.row.id, number=number, unit=unit, revision_number=view.revision_number,
                  item_ids_json=json.dumps([str(i.id) for i in chosen]), lines_json=json.dumps(out_lines),
                  total=str(total.quantize(Decimal("0.01"))), status="sent",
                  issued_on=today, due_on=today + timedelta(days=due_days))
    db.add(inv)
    db.flush()
    return inv


def mark_paid(db, inv: Invoice, *, paid_on_raw: str, note: str = "") -> None:
    if inv.status != "sent":
        raise InvoiceError(f"Invoice {inv.number} is {inv.status}.")
    try:
        paid_on = date.fromisoformat((paid_on_raw or "").strip())
    except ValueError:
        raise InvoiceError("Enter the date the payment arrived.") from None
    inv.status, inv.paid_on, inv.paid_note = "paid", paid_on, (" ".join((note or "").split())[:140] or None)


def void(db, inv: Invoice) -> None:
    if inv.status == "paid":
        raise InvoiceError(f"Invoice {inv.number} is paid; a paid invoice is not voided.")
    inv.status = "void"


def proof_status(db, job_row, unit: str):
    from webapp.services import proof
    match = next((u for u in proof.for_job(db, job_row, staged_only=True).units if u.unit == unit), None)
    return match
