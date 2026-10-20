from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from engine.models.price import DEFAULT_STALENESS_WINDOWS, BurdenStack, PriceRef

MARGIN_CEILING = Decimal("0.95")


class MaterialLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    description: str
    qty: Decimal
    unit: str
    waste_pct: Decimal
    unit_cost: PriceRef
    extended: Decimal | None
    #: A selling price from the contractor's rate card (added after margin), not a cost.
    rate: bool = False


class LaborLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    trade: str
    soc_code: str
    quantity: Decimal
    productivity_hr_per: Decimal
    hours: Decimal
    base_wage: PriceRef
    burden: BurdenStack
    burdened_rate: Decimal | None
    extended: Decimal | None


class JobSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    overhead_method: Literal["per_labor_hour", "pct_of_direct"]
    annual_overhead: Decimal | None
    annual_billable_hours: Decimal | None
    overhead_pct: Decimal | None
    contingency_pct: Decimal = Field(ge=0)
    target_margin_pct: Decimal = Field(ge=0)
    material_tax_rate: Decimal = Field(ge=0)
    labor_taxable: bool
    # Per-source staleness windows, longest-prefix matched against
    # PriceRef.source (2026-08-30 spec revision; a global window flags every
    # current annual BLS wage as stale forever).
    staleness_windows: dict[str, int] = Field(
        default_factory=lambda: dict(DEFAULT_STALENESS_WINDOWS)
    )

    @field_validator("target_margin_pct")
    @classmethod
    def _bound_margin(cls, v: Decimal) -> Decimal:
        if v >= MARGIN_CEILING:
            raise ValueError(
                f"target_margin_pct must be below {MARGIN_CEILING}; "
                "price = break_even / (1 - margin) diverges as margin approaches 1"
            )
        return v


class WorkItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    assembly_id: str
    pack_hash: str
    name: str
    inputs: dict[str, Decimal | str]
    waste_pct_override: Decimal | None
    material_lines: list[MaterialLine]
    labor_lines: list[LaborLine]
    valid: bool
    error: str | None


class Job(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    name: str
    client: str | None
    site_zip: str
    status: Literal["draft", "bid", "won", "lost", "complete"]
    created_at: datetime
    bid_date: date | None
    work_items: list[WorkItem]
    settings: JobSettings
    revision: int
