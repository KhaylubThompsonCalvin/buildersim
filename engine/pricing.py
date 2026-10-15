"""Resolve material quantities into costed lines.

A quantity whose price is not includable produces extended=None. It is never
zero-filled - see engine.quality for how the gap surfaces.
"""
from __future__ import annotations

from decimal import Decimal

from engine.money import to_cents
from engine.models.job import MaterialLine
from engine.models.price import PriceContext
from engine.providers.base import ProviderChain
from engine.takeoff import MaterialQty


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
            extended = to_cents(qty.qty_with_waste * ref.value)
        lines.append(
            MaterialLine(
                sku=qty.sku,
                description=_describe(chain, qty.sku),
                qty=qty.qty_with_waste,
                unit=ref.unit,
                waste_pct=qty.waste_pct,
                unit_cost=ref,
                extended=extended,
                rate=getattr(qty, "rate", False),
            )
        )
    return lines


def _describe(chain: ProviderChain, sku: str) -> str:
    for provider in chain.providers:
        rows = getattr(provider, "rows", None)
        if rows and sku in rows and rows[sku].item:
            return rows[sku].item
    return sku
