"""Composition root: a job spec becomes a fully priced Job.

A work item whose inputs fail validation is marked invalid and excluded from
the roll-up. One bad measurement never invalidates the whole bid.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

from engine.labor import price_labor
from engine.models.assembly import Assembly
from engine.models.job import Job, JobSettings, WorkItem
from engine.models.price import BurdenStack, PriceContext
from engine.pricing import price_materials
from engine.providers.base import ProviderChain
from engine.takeoff import TakeoffError, takeoff


def build_job(
    spec: dict,
    packs: dict[str, Assembly],
    chain: ProviderChain,
    burden_for_soc: Callable[[str], BurdenStack],
    ctx: PriceContext,
) -> Job:
    settings = JobSettings(
        overhead_method=spec["settings"].get("overhead_method", "per_labor_hour"),
        annual_overhead=_dec(spec["settings"].get("annual_overhead")),
        annual_billable_hours=_dec(spec["settings"].get("annual_billable_hours")),
        overhead_pct=_dec(spec["settings"].get("overhead_pct")),
        contingency_pct=_dec(spec["settings"]["contingency_pct"]),
        target_margin_pct=_dec(spec["settings"]["target_margin_pct"]),
        material_tax_rate=_dec(spec["settings"]["material_tax_rate"]),
        labor_taxable=bool(spec["settings"]["labor_taxable"]),
        **_windows_kwargs(spec["settings"]),
    )

    items: list[WorkItem] = []
    for raw in spec["work_items"]:
        assembly = packs.get(raw["assembly_id"])
        if assembly is None:
            items.append(_invalid(raw, "", f"unknown assembly {raw['assembly_id']!r}"))
            continue
        try:
            result = takeoff(assembly, raw.get("inputs", {}), _dec(raw.get("waste_pct_override")))
        except TakeoffError as exc:
            items.append(_invalid(raw, assembly.pack_hash, str(exc)))
            continue

        items.append(WorkItem(
            id=_uuid(raw.get("id")),
            assembly_id=assembly.id,
            pack_hash=assembly.pack_hash,
            name=raw.get("name", assembly.name),
            inputs={k: _dec(v) if _is_num(v) else v for k, v in raw.get("inputs", {}).items()},
            waste_pct_override=_dec(raw.get("waste_pct_override")),
            material_lines=price_materials(result.materials, chain, ctx),
            labor_lines=price_labor(result.labor, chain, burden_for_soc, ctx),
            valid=True, error=None,
        ))

    return Job(
        id=_uuid(spec.get("id")), name=spec["name"], client=spec.get("client"),
        site_zip=spec["site_zip"], status="draft",
        created_at=datetime.now(), bid_date=None,
        work_items=items, settings=settings, revision=1,
    )


def _invalid(raw: dict, pack_hash: str, error: str) -> WorkItem:
    return WorkItem(
        id=uuid.uuid4(), assembly_id=raw.get("assembly_id", "?"), pack_hash=pack_hash,
        name=raw.get("name", "?"), inputs={}, waste_pct_override=None,
        material_lines=[], labor_lines=[], valid=False, error=error,
    )


def _windows_kwargs(settings: dict) -> dict:
    """Per-source staleness windows from the spec, engine defaults otherwise."""
    raw = settings.get("staleness_windows")
    if raw is None:
        return {}
    return {"staleness_windows": {str(k): int(v) for k, v in raw.items()}}


def _uuid(value) -> uuid.UUID:
    """Caller-supplied identity when given (stable persistence ids)."""
    if value is None:
        return uuid.uuid4()
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _dec(value) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _is_num(value) -> bool:
    try:
        Decimal(str(value))
        return True
    except Exception:
        return False
