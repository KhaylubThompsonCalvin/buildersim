"""Escalate book costs by a BLS Producer Price Index series.

Escalation is honest but lossy, so the resulting PriceRef carries
confidence="escalated" and names both the series and the original quote date.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, InvalidOperation

from engine.money import to_cents
from engine.models.price import PriceContext, PriceRef
from engine.providers.local_book import LocalBookProvider


class BlsPpiEscalator:
    name = "ppi"

    def __init__(
        self,
        book: LocalBookProvider,
        fetch: Callable[[str], dict],
        series_for_sku: dict[str, str],
    ) -> None:
        self.book = book
        self._fetch = fetch
        self.series_for_sku = series_for_sku

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        series = self.series_for_sku.get(sku)
        if series is None:
            return None
        row = self.book.rows.get(sku)
        if row is None or row.cost is None or row.quoted_on is None:
            return None

        indices = self._indices(series)
        if not indices:
            return None

        latest_key = max(indices)
        quoted_key = (row.quoted_on.year, row.quoted_on.month)
        base = indices.get(quoted_key) or indices.get(min(indices))
        latest = indices[latest_key]
        if not base or base == 0:
            return None

        escalated = to_cents(row.cost * latest / base)
        return PriceRef(
            value=escalated,
            unit=row.unit,
            source=f"bls:ppi:{series}:escalated-from:{row.quoted_on.isoformat()}",
            as_of=ctx.as_of,
            confidence="escalated",
            rule=(
                f"book cost {row.cost} quoted {row.quoted_on.isoformat()} "
                f"escalated by PPI {series} ({base} -> {latest})"
            ),
        )

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        return None

    def _indices(self, series: str) -> dict[tuple[int, int], Decimal]:
        try:
            payload = self._fetch(series)
        except Exception:
            return {}
        if payload.get("status") != "REQUEST_SUCCEEDED":
            return {}
        out: dict[tuple[int, int], Decimal] = {}
        try:
            for entry in payload["Results"]["series"][0]["data"]:
                period = entry["period"]
                if not period.startswith("M") or period == "M13":
                    continue
                out[(int(entry["year"]), int(period[1:]))] = Decimal(entry["value"])
        except (KeyError, IndexError, ValueError, InvalidOperation):
            return {}
        return out
