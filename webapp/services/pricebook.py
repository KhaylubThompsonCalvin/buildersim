"""Operational price book: list, search, create, update, deactivate,
history lineage, and eligibility/staleness inspection.

Trust rules:
- never invent a number: a row without a confirmed cost and quote date is
  confidence "seed" and stays excluded from arithmetic
- money is Decimal-as-TEXT end to end; float never touches a price
- changing today's book NEVER mutates historical revisions (they are
  snapshot-frozen); it affects only future pricing and explicit Reprice
- every change appends the PRIOR values to price_book_history
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from engine.models.price import staleness_window_for

from webapp.db import utcnow
from webapp.models import PriceBookEntry, PriceBookHistory, User


class PriceBookError(Exception):
    pass


#: Book rows are authored as confirmed (real quote) or seed (placeholder).
#: escalated/unresolved are provider-computed states, never authored.
AUTHORABLE_CONFIDENCES = ("confirmed", "seed")


def _validate(sku: str, item: str, unit: str, cost_raw: str,
              supplier: str, quoted_raw: str, confidence: str,
              ) -> tuple[Decimal | None, date | None]:
    if not sku or not sku.strip():
        raise PriceBookError("SKU is required.")
    if not item.strip():
        raise PriceBookError("Item description is required.")
    if not unit.strip():
        raise PriceBookError("Unit is required.")
    if confidence not in AUTHORABLE_CONFIDENCES:
        raise PriceBookError(
            "Confidence must be confirmed (real quote) or seed (placeholder).")
    cost: Decimal | None = None
    if cost_raw.strip():
        try:
            cost = Decimal(cost_raw.strip())
        except InvalidOperation:
            raise PriceBookError("Cost must be a decimal number.") from None
        if cost < 0:
            raise PriceBookError("Cost cannot be negative.")
    quoted_on: date | None = None
    if quoted_raw.strip():
        try:
            quoted_on = datetime.strptime(quoted_raw.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise PriceBookError("Quote date must be YYYY-MM-DD.") from None
    if confidence == "confirmed":
        if cost is None or quoted_on is None:
            raise PriceBookError(
                "A confirmed price needs both a cost and a quote date; "
                "otherwise save it as seed. Missing numbers are never "
                "invented or zero-filled.")
    return cost, quoted_on


def _snapshot(db, entry: PriceBookEntry, change: str, user: User | None,
              note: str | None = None) -> None:
    db.add(PriceBookHistory(
        entry_id=entry.id, sku=entry.sku, item=entry.item, unit=entry.unit,
        cost=entry.cost, supplier=entry.supplier, quoted_on=entry.quoted_on,
        confidence=entry.confidence, active=entry.active, change=change,
        note=note, changed_by_id=user.id if user else None,
    ))


def create_entry(db, *, sku: str, item: str, unit: str, cost: str = "",
                 supplier: str = "", quoted_on: str = "",
                 confidence: str = "seed", user: User | None = None,
                 ) -> PriceBookEntry:
    sku = sku.strip().upper()
    cost_dec, quoted = _validate(sku, item, unit, cost, supplier,
                                 quoted_on, confidence)
    if db.query(PriceBookEntry).filter_by(sku=sku).one_or_none():
        raise PriceBookError(f"SKU {sku} already exists; update it instead.")
    entry = PriceBookEntry(
        sku=sku, item=item.strip(), unit=unit.strip(),
        cost=str(cost_dec) if cost_dec is not None else None,
        supplier=supplier.strip() or None, quoted_on=quoted,
        confidence=confidence, active=True,
    )
    db.add(entry)
    db.flush()
    return entry


def update_entry(db, sku: str, *, item: str, unit: str, cost: str,
                 supplier: str, quoted_on: str, confidence: str,
                 note: str = "", user: User | None = None) -> PriceBookEntry:
    entry = db.query(PriceBookEntry).filter_by(sku=sku).one_or_none()
    if entry is None:
        raise PriceBookError(f"No price book entry for {sku}.")
    cost_dec, quoted = _validate(sku, item, unit, cost, supplier,
                                 quoted_on, confidence)
    _snapshot(db, entry, "updated", user, note.strip() or None)
    entry.item = item.strip()
    entry.unit = unit.strip()
    entry.cost = str(cost_dec) if cost_dec is not None else None
    entry.supplier = supplier.strip() or None
    entry.quoted_on = quoted
    entry.confidence = confidence
    db.flush()
    return entry


def set_active(db, sku: str, active: bool, *, user: User | None = None,
               note: str = "") -> PriceBookEntry:
    entry = db.query(PriceBookEntry).filter_by(sku=sku).one_or_none()
    if entry is None:
        raise PriceBookError(f"No price book entry for {sku}.")
    if entry.active == active:
        return entry
    _snapshot(db, entry, "deactivated" if not active else "reactivated",
              user, note.strip() or None)
    entry.active = active
    db.flush()
    return entry


def entry_status(entry: PriceBookEntry, *, today: date,
                 windows: dict[str, int]) -> dict:
    """Computed eligibility for display: mirrors provider semantics."""
    eligible = (entry.active and entry.confidence == "confirmed"
                and entry.cost is not None and entry.quoted_on is not None)
    source = f"book:{entry.supplier}" if entry.supplier else "book"
    window = staleness_window_for(source, windows)
    stale = bool(eligible and entry.quoted_on
                 and (today - entry.quoted_on).days > window)
    if not entry.active:
        reason = "deactivated: resolves unresolved"
    elif not eligible:
        reason = "seed placeholder: excluded from every total"
    elif stale:
        reason = f"included but STALE (older than {window} days)"
    else:
        reason = "included in pricing"
    return {"eligible": eligible, "stale": stale, "window": window,
            "reason": reason, "source": source}


def history_for(db, sku: str) -> list[PriceBookHistory]:
    return (db.query(PriceBookHistory).filter_by(sku=sku)
            .order_by(PriceBookHistory.id.desc()).all())


MAX_IMPORT_ROWS = 500
IMPORT_HEADERS = ("sku", "item", "unit", "cost", "supplier", "quoted_on",
                  "confidence")


def import_csv(db, text: str, *, user: User | None = None,
               source_name: str = "") -> dict:
    """Supplier catalog import: same columns as the seed books
    (sku,item,unit,cost,supplier,quoted_on,confidence). Every row goes
    through the SAME validation as manual entry, so confirmed rows still
    require a real cost and date, history lineage is kept on updates, and
    a bad row is reported and skipped rather than half-applied.
    The CALLER must take a database backup before invoking this."""
    import csv as _csv
    import io
    reader = _csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or [
            h.strip().lower() for h in reader.fieldnames] != list(IMPORT_HEADERS):
        raise PriceBookError(
            "CSV header must be exactly: " + ",".join(IMPORT_HEADERS))
    created, updated, errors = 0, 0, []
    for line_number, row in enumerate(reader, start=2):
        if line_number - 1 > MAX_IMPORT_ROWS:
            errors.append((line_number, f"import capped at "
                          f"{MAX_IMPORT_ROWS} rows; remaining rows skipped"))
            break
        sku = (row.get("sku") or "").strip().upper()
        kwargs = dict(
            item=(row.get("item") or ""), unit=(row.get("unit") or ""),
            cost=(row.get("cost") or ""), supplier=(row.get("supplier") or ""),
            quoted_on=(row.get("quoted_on") or ""),
            confidence=(row.get("confidence") or "seed").strip() or "seed",
        )
        try:
            if db.query(PriceBookEntry).filter_by(sku=sku).one_or_none():
                update_entry(db, sku, note="csv import", user=user, **kwargs)
                updated += 1
            else:
                create_entry(db, sku=sku, user=user, **kwargs)
                created += 1
        except PriceBookError as exc:
            errors.append((line_number, str(exc)))
            continue
        # Priced rows also land in price intelligence as supplier_csv
        # observations, marked accepted immediately because this import
        # wrote the book directly (preserved existing behavior). Rows
        # without a cost carry no observable price, so none is recorded.
        if kwargs["cost"].strip():
            from webapp.services import price_intel
            source = kwargs["supplier"].strip() or "supplier"
            if source_name:
                source += f", file {source_name}"
            observation = price_intel.record_observation(
                db, item=kwargs["item"], unit_price=kwargs["cost"],
                uom=kwargs["unit"], provider="supplier_csv", sku=sku,
                provider_ref=sku,  # the supplier's own reference
                confidence=kwargs["confidence"],
                note=f"csv import ({source})",
                user=user)
            observation.accepted_at = utcnow()
            observation.accepted_by_id = user.id if user else None
    return {"created": created, "updated": updated, "errors": errors}
