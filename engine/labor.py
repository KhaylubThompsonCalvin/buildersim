"""Burden the base wage and cost the labor lines.

Workers' compensation is rated per trade, so the burden stack is looked up by
SOC code rather than applied as a single company-wide figure.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from engine.models.job import LaborLine
from engine.models.price import BurdenStack, PriceContext
from engine.providers.base import ProviderChain
from engine.takeoff import LaborQty

CENTS = Decimal("0.01")


def price_labor(
    quantities: list[LaborQty],
    chain: ProviderChain,
    burden_for_soc: Callable[[str], BurdenStack],
    ctx: PriceContext,
) -> list[LaborLine]:
    lines: list[LaborLine] = []
    for qty in quantities:
        wage = chain.labor(qty.soc, ctx)
        burden = burden_for_soc(qty.soc)

        burdened_rate: Decimal | None = None
        extended: Decimal | None = None
        if wage.included and burden.included:
            burdened_rate = (wage.value * burden.multiplier).quantize(CENTS)
            extended = (burdened_rate * qty.hours).quantize(CENTS)

        lines.append(
            LaborLine(
                trade=qty.trade,
                soc_code=qty.soc,
                quantity=qty.quantity,
                productivity_hr_per=qty.productivity_hr_per,
                hours=qty.hours,
                base_wage=wage,
                burden=burden,
                burdened_rate=burdened_rate,
                extended=extended,
            )
        )
    return lines
