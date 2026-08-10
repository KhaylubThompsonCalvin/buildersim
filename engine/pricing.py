"""Resolve material quantities into costed lines.

A quantity whose price is not includable produces extended=None. It is never
zero-filled — see engine.quality for how the gap surfaces.
"""
from __future__ import annotations

from decimal import Decimal

from engine.models.job import MaterialLine
from engine.models.price import PriceContext
from engine.providers.base import ProviderChain
from engine.takeoff import MaterialQty

CENTS = Decimal("0.01")


def price_materials(
    quantities: list[MaterialQty],
    chain: ProviderChain,
    ctx: PriceContext,
) -> list[MaterialLine]:
    lines: list[MaterialLine] = []
    for qty in quantities:
        ref = chain.material(qty.sku, ctx)
        extended = None
        if ref.included:
            extended = (qty.qty_with_waste * ref.value).quantize(CENTS)
        lines.append(
            MaterialLine(
                sku=qty.sku,
                description=_describe(chain, qty.sku),
                qty=qty.qty_with_waste,
                unit=ref.unit,
                waste_pct=qty.waste_pct,
                unit_cost=ref,
                extended=extended,
            )
        )
    return lines


def _describe(chain: ProviderChain, sku: str) -> str:
    for provider in chain.providers:
        rows = getattr(provider, "rows", None)
        if rows and sku in rows and rows[sku].item:
            return rows[sku].item
    return sku
