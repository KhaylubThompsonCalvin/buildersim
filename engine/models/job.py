from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from engine.models.price import BurdenStack, PriceRef


class MaterialLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    description: str
    qty: Decimal
    unit: str
    waste_pct: Decimal
    unit_cost: PriceRef
    extended: Decimal | None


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
