from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Rounding = Literal["up", "none", "quarter"]


class InputSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    type: Literal["number", "choice"]
    unit: str | None = None
    default: Decimal | str | None = None
    min: Decimal | None = None
    choices: list[Decimal | str] | None = None


class MaterialSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    qty: str
    waste_pct: Decimal = Decimal("0")
    rounding: Rounding = "up"


class LaborSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    trade: str
    soc: str
    productivity_hr_per: Decimal = Field(gt=0)
    quantity: str


class Assembly(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    trade: str
    name: str
    version: int
    unit: str
    inputs: list[InputSpec]
    materials: list[MaterialSpec]
    labor: list[LaborSpec]
    steps: list[str]
    pack_hash: str

    @property
    def input_keys(self) -> set[str]:
        return {i.key for i in self.inputs}
