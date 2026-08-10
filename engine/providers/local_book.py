"""User-owned CSV price book."""
from __future__ import annotations

import csv
import pathlib
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from engine.models.price import PriceContext, PriceRef


class BookRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    sku: str
    item: str
    unit: str
    cost: Decimal | None
    supplier: str | None
    quoted_on: date | None
    confidence: str


class LocalBookProvider:
    name = "book"

    def __init__(self, rows: dict[str, BookRow]) -> None:
        self.rows = rows

    @classmethod
    def from_csv(cls, path: pathlib.Path) -> LocalBookProvider:
        rows: dict[str, BookRow] = {}
        with pathlib.Path(path).open(newline="", encoding="utf-8-sig") as fh:
            for raw in csv.DictReader(fh):
                sku = (raw.get("sku") or "").strip()
                if not sku:
                    continue
                cost_raw = (raw.get("cost") or "").strip()
                quoted_raw = (raw.get("quoted_on") or "").strip()
                rows[sku] = BookRow(
                    sku=sku,
                    item=(raw.get("item") or "").strip(),
                    unit=(raw.get("unit") or "").strip(),
                    cost=Decimal(cost_raw) if cost_raw else None,
                    supplier=(raw.get("supplier") or "").strip() or None,
                    quoted_on=(
                        datetime.strptime(quoted_raw, "%Y-%m-%d").date()
                        if quoted_raw else None
                    ),
                    confidence=(raw.get("confidence") or "seed").strip() or "seed",
                )
        return cls(rows)

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        row = self.rows.get(sku)
        if row is None:
            return None
        if row.cost is None or row.quoted_on is None or row.confidence == "seed":
            return PriceRef(
                value=None, unit=row.unit or "?", source="book:seed", as_of=None,
                confidence="seed",
                rule=f"{sku} is a template seed row with no confirmed cost",
            )
        return PriceRef(
            value=row.cost,
            unit=row.unit,
            source=f"book:{row.supplier}" if row.supplier else "book",
            as_of=row.quoted_on,
            confidence="confirmed",
            rule=f"price book row for {sku}, quoted {row.quoted_on.isoformat()}",
        )

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        return None
