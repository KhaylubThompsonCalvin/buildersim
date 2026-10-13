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
                       brand: str = "", model_number: str = "",
                       upc: str = "", pack_quantity: str = "",
                       attributes_json: str = "",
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
        brand=brand.strip() or None,
        model_number=model_number.strip() or None,
        upc=upc.strip() or None,
        pack_quantity=pack_quantity.strip() or None,
        attributes_json=attributes_json.strip() or None,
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
        rows.append({"observation": observation, **verdict,
                     "why": why_this_price(observation, verdict)})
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
            "disagreement": explain_disagreement(entry, rows),
            "source_count": len({r["observation"].provider for r in rows})}


_PROVIDER_SENTENCES = {
    "supplier_csv": "This price came from your supplier CSV import.",
    "manual": "You recorded this observation yourself.",
}


def why_this_price(observation: MaterialPriceObservation,
                   verdict: dict) -> list[str]:
    """Deterministic plain-English evidence, built ONLY from stored
    metadata. No AI, no inference: every sentence maps to a field."""
    sentences = [
        _PROVIDER_SENTENCES.get(
            observation.provider,
            f"This price was observed via provider "
            f"'{observation.provider}'."),
        (f"It was observed on "
         f"{observation.observed_at.strftime('%Y-%m-%d')} "
         f"({verdict['age_days']} day"
         f"{'s' if verdict['age_days'] != 1 else ''} ago)."),
    ]
    if observation.sku:
        sentences.append(
            f"It is linked to material {observation.sku}"
            + (" via the supplier's own SKU."
               if observation.provider_ref == observation.sku
               else " (a link you or an import confirmed)."))
    identity_bits = [b for b in (
        f"brand {observation.brand}" if observation.brand else None,
        f"model {observation.model_number}" if observation.model_number
        else None,
        f"UPC {observation.upc}" if observation.upc else None,
        f"pack of {observation.pack_quantity}" if observation.pack_quantity
        else None) if b]
    if identity_bits:
        sentences.append("Identity on record: "
                         + ", ".join(identity_bits) + ".")
    if observation.location_zip:
        sentences.append(f"It was seen for ZIP {observation.location_zip}.")
    if observation.availability:
        sentences.append(f"Availability was recorded as "
                         f"'{observation.availability}'.")
    if observation.delivery_cost is None:
        sentences.append(
            "Delivery is unknown, so we can compare unit price but "
            "cannot declare the cheapest delivered cost.")
    if verdict["level"] == NOT_COMPARABLE:
        sentences.append("It is NOT comparable right now: "
                         + "; ".join(verdict["reasons"]) + ".")
    return sentences


MATCH_EXACT = "EXACT"
MATCH_STRONG = "STRONG"
MATCH_POSSIBLE = "POSSIBLE"


def _tokens(text: str) -> set[str]:
    return {t for t in "".join(
        c.lower() if c.isalnum() else " " for c in text).split()
        if len(t) > 2}


def suggest_matches(db, observation: MaterialPriceObservation,
                    limit: int = 3) -> list[dict]:
    """Cautious matching for an UNLINKED observation: suggests which
    price book material it may refer to, with a named basis. Suggestions
    NEVER make prices comparable by themselves; a human must confirm the
    link explicitly (only linked observations enter comparison).

    EXACT: the supplier's own reference equals a book SKU, or a UPC /
    brand+model identity already confirmed for that SKU matches.
    STRONG: brand, unit, and pack all present and matching an already
    linked observation for the SKU.
    POSSIBLE: descriptions overlap; human review required."""
    if observation.sku:
        return []
    suggestions: list[dict] = []
    entries = db.query(PriceBookEntry).all()
    linked = (db.query(MaterialPriceObservation)
              .filter(MaterialPriceObservation.sku.isnot(None)).all())
    linked_by_sku: dict[str, list[MaterialPriceObservation]] = {}
    for row in linked:
        linked_by_sku.setdefault(row.sku, []).append(row)
    for entry in entries:
        level = None
        basis = None
        if observation.provider_ref and observation.provider_ref == entry.sku:
            level, basis = MATCH_EXACT, "supplier reference equals this SKU"
        else:
            for known in linked_by_sku.get(entry.sku, ()):
                if observation.upc and observation.upc == known.upc:
                    level, basis = MATCH_EXACT, "same UPC as a confirmed observation"
                    break
                if (observation.brand and observation.model_number
                        and observation.brand == known.brand
                        and observation.model_number == known.model_number):
                    level, basis = MATCH_EXACT, "same brand and model as a confirmed observation"
                    break
                if (observation.brand and known.brand
                        and observation.brand == known.brand
                        and observation.uom == known.uom
                        and observation.pack_quantity
                        and observation.pack_quantity == known.pack_quantity):
                    level, basis = MATCH_STRONG, "brand, unit, and pack match a confirmed observation"
        if level is None:
            overlap = _tokens(observation.item) & _tokens(entry.item)
            union = _tokens(observation.item) | _tokens(entry.item)
            if union and len(overlap) / len(union) >= 0.5 \
                    and observation.uom.lower() == entry.unit.lower():
                level, basis = MATCH_POSSIBLE, "similar description; human review required"
        if level is not None:
            suggestions.append({"entry": entry, "level": level,
                                "basis": basis})
    order = {MATCH_EXACT: 0, MATCH_STRONG: 1, MATCH_POSSIBLE: 2}
    suggestions.sort(key=lambda s: order[s["level"]])
    return suggestions[:limit]


def link_observation(db, *, observation: MaterialPriceObservation,
                     sku: str) -> MaterialPriceObservation:
    """The explicit human confirmation that an observation refers to a
    book material. Required before any comparison can see it."""
    sku = sku.strip().upper()
    if observation.sku:
        raise PriceIntelError("This observation is already linked.")
    if not db.query(PriceBookEntry).filter_by(sku=sku).one_or_none():
        raise PriceIntelError(f"No price book entry for {sku}.")
    observation.sku = sku
    db.flush()
    return observation


def explain_disagreement(entry: PriceBookEntry, rows: list[dict]) -> list[str]:
    """Deterministic plain-English conflict explanation when credible
    sources disagree. Never picks a winner, never scores, never calls
    an AI; every sentence derives from stored fields."""
    comparable = [r for r in rows
                  if r["level"] in (UNIT_COMPARABLE, LANDED_COMPARABLE)]
    by_provider: dict[str, dict] = {}
    for row in comparable:
        provider = row["observation"].provider
        current = by_provider.get(provider)
        if current is None or (row["observation"].observed_at
                               > current["observation"].observed_at):
            by_provider[provider] = row
    picks = list(by_provider.values())
    if len(picks) < 2:
        return []
    prices = {Decimal(r["observation"].unit_price) for r in picks}
    if len(prices) < 2:
        return []
    sentences = ["These sources disagree."]
    low = min(picks, key=lambda r: Decimal(r["observation"].unit_price))
    high = max(picks, key=lambda r: Decimal(r["observation"].unit_price))
    difference = (Decimal(high["observation"].unit_price)
                  - Decimal(low["observation"].unit_price))
    sentences.append(
        f"{low['observation'].provider} shows "
        f"{low['observation'].unit_price}/{low['observation'].uom} while "
        f"{high['observation'].provider} shows "
        f"{high['observation'].unit_price}/{high['observation'].uom}: a "
        f"difference of {difference} per {entry.unit}.")
    newest = max(picks, key=lambda r: r["observation"].observed_at)
    oldest = min(picks, key=lambda r: r["observation"].observed_at)
    if newest["observation"].observed_at.date() \
            != oldest["observation"].observed_at.date():
        sentences.append(
            f"The {newest['observation'].provider} observation is newer "
            f"({newest['observation'].observed_at.strftime('%Y-%m-%d')} vs "
            f"{oldest['observation'].observed_at.strftime('%Y-%m-%d')}).")
    models = {r["observation"].model_number for r in picks
              if r["observation"].model_number}
    if len(models) > 1:
        sentences.append(
            "These products may not be identical: the model numbers "
            "differ (" + ", ".join(sorted(models)) + ").")
    brands = {r["observation"].brand for r in picks
              if r["observation"].brand}
    if len(brands) > 1:
        sentences.append(
            "The brands differ (" + ", ".join(sorted(brands)) + ").")
    zips = {r["observation"].location_zip for r in picks
            if r["observation"].location_zip}
    if len(zips) > 1:
        sentences.append(
            "They were observed for different locations ("
            + ", ".join(sorted(zips)) + ").")
    if any(r["observation"].delivery_cost is None for r in picks):
        sentences.append(
            f"The lower unit price is not automatically the better buy: "
            f"delivery is unresolved for at least one source, so "
            f"Manors Bid cannot call either the lowest landed cost.")
    return sentences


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
