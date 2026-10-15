from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Rollup(BaseModel):
    model_config = ConfigDict(frozen=True)

    material_cost: Decimal
    labor_cost: Decimal
    direct_cost: Decimal
    total_labor_hours: Decimal
    overhead_rate: Decimal | None
    overhead: Decimal | None
    contingency: Decimal | None
    break_even: Decimal | None
    margin_pct: Decimal | None
    price: Decimal | None
    equivalent_markup_pct: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    cost_only: bool
    cost_only_reason: str | None
    #: Rate-card lines, added after margin (0 on snapshots made before 2026-10-15).
    flat_rate: Decimal = Decimal(0)


GapKind = Literal["unresolved", "seed", "stale", "setting", "invalid_item"]


class Gap(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: GapKind
    where: str
    detail: str


class GapReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    gaps: list[Gap]
    resolved_lines: int
    total_lines: int
    stale_lines: int
    score: Decimal
    degraded: bool
