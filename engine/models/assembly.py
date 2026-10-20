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


class SourceSpec(BaseModel):
    """Where a pack's numbers come from (a manufacturer's install guide, a standard)."""
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    publisher: str
    url: str
    retrieved: str
    covers: str = ""


class MaterialSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    qty: str
    waste_pct: Decimal = Decimal("0")
    rounding: Rounding = "up"
    #: Id of the pack source that states this quantity (required once a pack declares sources).
    source: str | None = None


class LaborSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    trade: str
    soc: str
    productivity_hr_per: Decimal = Field(gt=0)
    quantity: str
    #: How sure the productivity is; starting values are "low" until the crew's actuals tune them.
    confidence: Literal["low", "medium", "high"] | None = None
    basis: str = ""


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
    sources: list[SourceSpec] = []
    #: "cost" lines are marked up by the job's overhead, contingency, and margin; "rate" lines are selling
    #: prices from the contractor's own rate card and are added after margin, unchanged.
    pricing: Literal["cost", "rate"] = "cost"

    @property
    def input_keys(self) -> set[str]:
        return {i.key for i in self.inputs}
