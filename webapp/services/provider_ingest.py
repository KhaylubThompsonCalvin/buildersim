"""Provider ingestion pipeline: RAW RESPONSE -> PARSE -> NORMALIZED
CANDIDATE -> IDENTITY EVIDENCE -> (human review, link, accept).

Trust rules enforced here:
- nothing here ever touches price_book; candidates are observations
- missing fields stay named gaps; a missing price SKIPS the item with a
  named error, never a zero
- units are normalized ONLY through the verified alias table below;
  anything unknown is kept verbatim with a warning and no conversion
- raw evidence is a SANITIZED, allowlisted, size-bounded snapshot with
  a SHA-256 fingerprint; headers, tokens, and account data never enter
- provider identity fields live in the provider adapters' FIELD MAPS so
  onboarding corrections touch one dict, not domain logic
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from webapp.db import utcnow
from webapp.models import MaterialPriceObservation, ProviderEvent, User
from webapp.services import price_intel

#: Verified-safe unit aliases ONLY (case-insensitive spelling variants
#: of the same unit). Never cross-unit conversion.
UOM_ALIASES = {
    "ea": "ea", "each": "ea",
    "lf": "lf", "linear ft": "lf", "linear foot": "lf",
    "sf": "sf", "sq ft": "sf", "square foot": "sf",
    "sheet": "sheet", "box": "box", "bag": "bag", "roll": "roll",
}

#: Sanitized-evidence key allowlist: provider PRODUCT facts only.
EVIDENCE_ALLOWLIST = (
    "id", "name", "description", "unit", "uom", "rate", "price",
    "sourceType", "brand", "model", "upc", "pack", "zip", "county",
    "availability", "updatedAt", "observedAt", "category",
)
MAX_EVIDENCE_BYTES = 8 * 1024

#: 1build field vocabulary. Classification: INFERRED from the project's
#: prior sourced research; the live docs were unreachable on 2026-09-03,
#: so exact names are VERIFY AT ONBOARDING. Correcting them at
#: onboarding means editing THIS dict only.
ONEBUILD_FIELD_MAP = {
    "items": "items",
    "provider_ref": "id",
    "description": "name",
    "uom": "unit",
    "unit_price": "rate",
    "kind": "sourceType",
    "material_kind": "MATERIAL",
    "brand": "brand",
    "model_number": "model",
    "upc": "upc",
    "pack_quantity": "pack",
    "location_zip": "zip",
    "availability": "availability",
    "source_timestamp": "updatedAt",
}


@dataclass
class ParsedItem:
    provider_ref: str
    description: str
    uom: str
    unit_price: str
    brand: str = ""
    model_number: str = ""
    upc: str = ""
    pack_quantity: str = ""
    location_zip: str = ""
    availability: str = ""
    raw: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def sanitize_evidence(item: dict) -> tuple[str, str]:
    """Allowlisted, bounded snapshot plus its SHA-256 fingerprint."""
    snapshot = {k: item[k] for k in EVIDENCE_ALLOWLIST
                if k in item and isinstance(item[k], (str, int, float,
                                                      bool, type(None)))}
    encoded = json.dumps(snapshot, sort_keys=True)[:MAX_EVIDENCE_BYTES]
    return encoded, hashlib.sha256(encoded.encode()).hexdigest()


def parse_onebuild_response(payload) -> tuple[list[ParsedItem], list[str]]:
    """Parse a 1build-shaped response into provider-neutral items.
    Malformations become NAMED errors, never crashes or zeros."""
    fm = ONEBUILD_FIELD_MAP
    errors: list[str] = []
    if not isinstance(payload, dict):
        return [], ["malformed response: not a JSON object"]
    items = payload.get(fm["items"])
    if items is None:
        return [], ["malformed response: no items collection"]
    if not isinstance(items, list):
        return [], ["malformed response: items is not a list"]
    parsed: list[ParsedItem] = []
    seen_refs: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"item {index}: not an object; skipped")
            continue
        kind = str(item.get(fm["kind"]) or "")
        if kind and kind.upper() != fm["material_kind"]:
            errors.append(f"item {index}: kind '{kind}' filtered "
                          f"(materials only)")
            continue
        ref = str(item.get(fm["provider_ref"]) or "").strip()
        description = str(item.get(fm["description"]) or "").strip()
        price = item.get(fm["unit_price"])
        uom = str(item.get(fm["uom"]) or "").strip()
        if not description:
            errors.append(f"item {index}: missing description; skipped")
            continue
        if price is None or str(price).strip() == "":
            errors.append(f"item {index} ({description[:40]}): rate "
                          f"missing; skipped, never zero-filled")
            continue
        if not uom:
            errors.append(f"item {index} ({description[:40]}): unit "
                          f"missing; skipped (a price without a unit is "
                          f"not a price)")
            continue
        if ref and ref in seen_refs:
            errors.append(f"item {index}: duplicate provider item "
                          f"'{ref}'; skipped")
            continue
        if ref:
            seen_refs.add(ref)
        parsed.append(ParsedItem(
            provider_ref=ref, description=description,
            uom=uom, unit_price=str(price).strip(),
            brand=str(item.get(fm["brand"]) or "").strip(),
            model_number=str(item.get(fm["model_number"]) or "").strip(),
            upc=str(item.get(fm["upc"]) or "").strip(),
            pack_quantity=str(item.get(fm["pack_quantity"]) or "").strip(),
            location_zip=str(item.get(fm["location_zip"]) or "").strip(),
            availability=str(item.get(fm["availability"]) or "").strip(),
            raw=item))
    return parsed, errors


def normalize_uom(uom: str) -> tuple[str, list[str]]:
    alias = UOM_ALIASES.get(uom.strip().lower())
    if alias:
        return alias, []
    return uom.strip(), [
        f"unit '{uom}' not in the verified alias table; kept verbatim, "
        f"no conversion attempted"]


def ingest_parsed_items(db, parsed: list[ParsedItem], *, provider: str,
                        user: User | None = None,
                        ) -> tuple[list[MaterialPriceObservation],
                                   list[str]]:
    """Turn parsed items into UNLINKED observations with sanitized raw
    evidence. Never links, never accepts, never touches the book."""
    observations = []
    warnings: list[str] = []
    for item in parsed:
        uom, uom_warnings = normalize_uom(item.uom)
        try:
            observation = price_intel.record_observation(
                db, item=item.description, unit_price=item.unit_price,
                uom=uom, provider=provider, provider_ref=item.provider_ref,
                location_zip=item.location_zip,
                availability=item.availability,
                brand=item.brand, model_number=item.model_number,
                upc=item.upc, pack_quantity=item.pack_quantity,
                confidence="confirmed",
                note=("SYNTHETIC FIXTURE PLAYBACK, not a real price"
                      if provider.endswith("-synthetic") else ""),
                user=user)
        except price_intel.PriceIntelError as exc:
            warnings.append(f"{item.description[:40]}: {exc}")
            continue
        evidence, digest = sanitize_evidence(item.raw)
        observation.raw_evidence_json = evidence
        observation.evidence_sha256 = digest
        observations.append(observation)
        for warning in uom_warnings:
            warnings.append(f"{item.description[:40]}: {warning}")
    db.flush()
    return observations, warnings


def record_provider_event(db, *, provider: str, kind: str, category: str,
                          detail: str = "") -> ProviderEvent:
    event = ProviderEvent(provider=provider, kind=kind, category=category,
                          detail=detail[:500] or None)
    db.add(event)
    db.flush()
    return event


def provider_health(db, providers: list) -> list[dict]:
    """Safe diagnostics only: configuration state, event history, and
    observation coverage. Never a secret, never a fake green."""
    from sqlalchemy import func
    rows = []
    for info in providers:
        ids = [info.id, f"{info.id}-synthetic"]
        stats = (db.query(
            func.count(MaterialPriceObservation.id),
            func.min(MaterialPriceObservation.observed_at),
            func.max(MaterialPriceObservation.observed_at))
            .filter(MaterialPriceObservation.provider.in_(ids)).one())
        last_success = (db.query(ProviderEvent)
                        .filter(ProviderEvent.provider.in_(ids),
                                ProviderEvent.kind == "success")
                        .order_by(ProviderEvent.id.desc()).first())
        last_failure = (db.query(ProviderEvent)
                        .filter(ProviderEvent.provider.in_(ids),
                                ProviderEvent.kind == "failure")
                        .order_by(ProviderEvent.id.desc()).first())
        rows.append({"info": info, "observation_count": stats[0],
                     "oldest": stats[1], "newest": stats[2],
                     "last_success": last_success,
                     "last_failure": last_failure})
    return rows
