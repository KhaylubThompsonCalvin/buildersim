"""Price intelligence: candidate observations, honest comparison, and
explicit acceptance into the price book.

Trust rules, enforced here:
- an observation NEVER changes the estimating book by existing; only an
  explicit admin Accept does, through the normal history-snapshotting
  price book service
- a lower observed unit price is NOT a "best price": landed-cost claims
  require known delivery and fees for EVERY candidate plus a quantity;
  anything less is at most "lowest observed comparable unit price"
- unknown values are NAMED GAPS; nothing is zero-filled, and no unit
  conversion is guessed (differing units are NOT COMPARABLE until a
  verified conversion exists, which V1 does not ship)
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from webapp.db import utcnow
from webapp.models import MaterialPriceObservation, PriceBookEntry, User
from webapp.services import pricebook


class PriceIntelError(Exception):
    pass


NOT_COMPARABLE = "NOT COMPARABLE"
UNIT_COMPARABLE = "UNIT-PRICE COMPARABLE"
LANDED_COMPARABLE = "LANDED-COST COMPARABLE"

#: Observations older than this are too stale to compare (mirrors the
#: book's default window; per-source windows can refine later).
DEFAULT_WINDOW_DAYS = 90

_ALLOWED_URL_SCHEMES = ("http://", "https://")


def _decimal(raw: str | None, field: str, *,
             required: bool) -> Decimal | None:
    if raw is None or not str(raw).strip():
        if required:
            raise PriceIntelError(f"{field} is required.")
        return None
    try:
        value = Decimal(str(raw).strip())
    except InvalidOperation:
        raise PriceIntelError(f"{field} must be a decimal number.") from None
    if value < 0:
        raise PriceIntelError(f"{field} cannot be negative.")
    return value


def record_observation(db, *, item: str, unit_price: str, uom: str,
                       provider: str = "manual", sku: str = "",
                       provider_ref: str = "", location_zip: str = "",
                       availability: str = "", delivery_cost: str = "",
                       fees: str = "", source_url: str = "",
                       confidence: str = "confirmed", note: str = "",
                       observed_at: datetime | None = None,
                       user: User | None = None) -> MaterialPriceObservation:
    """Record a REAL observation the admin (or an import) actually saw.
    Empty optional fields stay NULL: named gaps, never zeros."""
    if not item.strip():
        raise PriceIntelError("Item description is required.")
    if not uom.strip():
        raise PriceIntelError("Unit of measure is required.")
    if confidence not in ("confirmed", "seed"):
        raise PriceIntelError("Confidence must be confirmed or seed.")
    price = _decimal(unit_price, "Unit price", required=True)
    delivery = _decimal(delivery_cost, "Delivery cost", required=False)
    fee_value = _decimal(fees, "Fees", required=False)
    url = source_url.strip()
    if url and not url.lower().startswith(_ALLOWED_URL_SCHEMES):
        raise PriceIntelError("Source URL must start with http:// or https://.")
    observation = MaterialPriceObservation(
        sku=sku.strip().upper() or None, item=item.strip(),
        provider=provider.strip() or "manual",
        provider_ref=provider_ref.strip() or None,
        unit_price=str(price), uom=uom.strip(),
        location_zip=location_zip.strip() or None,
        availability=availability.strip() or None,
        delivery_cost=str(delivery) if delivery is not None else None,
        fees=str(fee_value) if fee_value is not None else None,
        source_url=url or None,
        observed_at=observed_at or utcnow(),
        confidence=confidence, note=note.strip() or None,
        created_by_id=user.id if user else None,
    )
    db.add(observation)
    db.flush()
    return observation


def classify(observation: MaterialPriceObservation, *, book_uom: str,
             today: date, window_days: int = DEFAULT_WINDOW_DAYS) -> dict:
    """Deterministic comparability of ONE observation against the book
    row's unit. Returns level, blocking reasons, and named gaps."""
    reasons: list[str] = []
    gaps: list[str] = []
    if observation.uom.strip().lower() != book_uom.strip().lower():
        reasons.append(
            f"unit of measure differs ({observation.uom} vs {book_uom}); "
            f"no verified conversion exists")
    age_days = (today - observation.observed_at.date()).days
    if age_days > window_days:
        reasons.append(f"stale: observed {age_days} days ago "
                       f"(window {window_days})")
    if observation.valid_until and observation.valid_until < today:
        reasons.append("source-declared validity expired")
    if observation.availability is None:
        gaps.append("availability unknown")
    if observation.delivery_cost is None:
        gaps.append("delivery unresolved")
    if observation.fees is None:
        gaps.append("fees unresolved")
    if reasons:
        level = NOT_COMPARABLE
    elif observation.delivery_cost is not None and observation.fees is not None:
        level = LANDED_COMPARABLE
    else:
        level = UNIT_COMPARABLE
    return {"level": level, "reasons": reasons, "gaps": gaps,
            "age_days": age_days}


def compare(entry: PriceBookEntry,
            observations: list[MaterialPriceObservation], *,
            today: date, quantity: Decimal | None = None,
            window_days: int = DEFAULT_WINDOW_DAYS) -> dict:
    """Rank candidates honestly. Landed ranking happens ONLY when a
    quantity is given AND every landed-capable candidate has known
    delivery and fees; otherwise the strongest possible claim is the
    lowest observed comparable unit price, with the blocker named."""
    rows = []
    for observation in observations:
        verdict = classify(observation, book_uom=entry.unit, today=today,
                           window_days=window_days)
        rows.append({"observation": observation, **verdict})
    unit_candidates = [r for r in rows
                       if r["level"] in (UNIT_COMPARABLE, LANDED_COMPARABLE)]
    lowest_unit = None
    if unit_candidates:
        lowest_unit = min(
            unit_candidates,
            key=lambda r: Decimal(r["observation"].unit_price))
    landed_rows = [r for r in rows if r["level"] == LANDED_COMPARABLE]
    landed_ranking = None
    landed_blocker = None
    if quantity is None:
        landed_blocker = "landed-cost comparison unavailable: no quantity given"
    elif not landed_rows:
        landed_blocker = ("landed-cost comparison unavailable: no candidate "
                          "has known delivery and fees")
    elif len(landed_rows) < len(unit_candidates):
        missing = len(unit_candidates) - len(landed_rows)
        landed_blocker = (f"landed-cost comparison unavailable: "
                          f"{missing} candidate(s) have unresolved "
                          f"delivery or fees")
    else:
        landed_ranking = sorted(
            ({"observation": r["observation"],
              "landed_total": (Decimal(r["observation"].unit_price) * quantity
                               + Decimal(r["observation"].delivery_cost)
                               + Decimal(r["observation"].fees))}
             for r in landed_rows),
            key=lambda x: x["landed_total"])
    # Honest analytics from REAL stored values only: the delta between
    # the active book cost and the lowest comparable unit price. No
    # trend is drawn (a trend needs multiple points), nothing forecast.
    delta_vs_book = None
    if (lowest_unit is not None and entry.cost is not None
            and Decimal(entry.cost) > 0):
        book = Decimal(entry.cost)
        candidate = Decimal(lowest_unit["observation"].unit_price)
        delta_vs_book = ((candidate - book) / book
                         * Decimal("100")).quantize(Decimal("0.1"))
    return {"rows": rows, "lowest_unit": lowest_unit,
            "landed_ranking": landed_ranking,
            "landed_blocker": landed_blocker,
            "delta_vs_book": delta_vs_book,
            "source_count": len({r["observation"].provider for r in rows})}


def accept_observation(db, *, observation: MaterialPriceObservation,
                       user: User) -> PriceBookEntry:
    """Explicit human acceptance: writes the price book through the
    normal validated, history-snapshotting service and marks the
    observation accepted. Sealed revisions are untouched and Reprice
    stays explicit, exactly as for any other book edit."""
    if observation.accepted_at is not None:
        raise PriceIntelError("This observation was already accepted.")
    if not observation.sku:
        raise PriceIntelError(
            "Link this observation to a SKU before accepting it.")
    supplier = observation.provider
    quoted = observation.observed_at.date().isoformat()
    note = (f"accepted observation {observation.public_id} "
            f"from {observation.provider}")
    existing = (db.query(PriceBookEntry)
                .filter_by(sku=observation.sku).one_or_none())
    if existing is not None:
        entry = pricebook.update_entry(
            db, observation.sku, item=observation.item,
            unit=observation.uom, cost=observation.unit_price,
            supplier=supplier, quoted_on=quoted,
            confidence=observation.confidence, note=note, user=user)
    else:
        entry = pricebook.create_entry(
            db, sku=observation.sku, item=observation.item,
            unit=observation.uom, cost=observation.unit_price,
            supplier=supplier, quoted_on=quoted,
            confidence=observation.confidence, user=user)
    observation.accepted_at = utcnow()
    observation.accepted_by_id = user.id
    db.flush()
    return entry
