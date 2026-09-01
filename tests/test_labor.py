from datetime import date
from decimal import Decimal

from engine.labor import price_labor
from engine.models.price import BurdenStack, PriceContext, PriceRef
from engine.providers.base import ProviderChain
from engine.takeoff import LaborQty

CTX = PriceContext(site_zip="97201", metro="CBSA-38900", as_of=date(2026, 8, 9), staleness_windows={"default": 90})

FRAMING_BURDEN = BurdenStack.flat(
    fica="0.0765", futa_suta="0.019", workers_comp="0.12",
    general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
)
DRYWALL_BURDEN = BurdenStack.flat(
    fica="0.0765", futa_suta="0.019", workers_comp="0.06",
    general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
)


class WageProvider:
    name = "wages"

    def __init__(self, wages: dict[str, str]) -> None:
        self.wages = wages

    def material(self, sku, ctx):
        return None

    def labor(self, soc, ctx):
        if soc not in self.wages:
            return None
        return PriceRef(
            value=Decimal(self.wages[soc]), unit="hr", source=f"test:{soc}",
            as_of=ctx.as_of, confidence="confirmed", rule="fixture wage",
        )


def _qty(soc="47-2031", hours="8.1") -> LaborQty:
    return LaborQty(
        trade="carpenter", soc=soc, quantity=Decimal("180"),
        productivity_hr_per=Decimal("0.045"), hours=Decimal(hours),
    )


def test_burdened_rate_and_extended():
    chain = ProviderChain([WageProvider({"47-2031": "32.00"})])
    lines = price_labor([_qty()], chain, lambda soc: FRAMING_BURDEN, CTX)
    assert lines[0].burdened_rate == Decimal("41.26")   # 32.00 * 1.2895
    assert lines[0].extended == Decimal("334.21")       # 41.26 * 8.1


def test_workers_comp_varies_by_trade():
    chain = ProviderChain([WageProvider({"47-2031": "32.00", "47-2081": "32.00"})])
    framing = price_labor([_qty("47-2031")], chain, lambda soc: FRAMING_BURDEN, CTX)[0]
    drywall = price_labor([_qty("47-2081")], chain, lambda soc: DRYWALL_BURDEN, CTX)[0]
    assert framing.burdened_rate > drywall.burdened_rate, (
        "framing carries a higher comp rate; a global rate would misprice both"
    )


def test_unresolved_wage_produces_no_extended():
    chain = ProviderChain([WageProvider({})])
    lines = price_labor([_qty()], chain, lambda soc: FRAMING_BURDEN, CTX)
    assert lines[0].base_wage.confidence == "unresolved"
    assert lines[0].burdened_rate is None
    assert lines[0].extended is None


def test_unresolved_burden_component_blocks_the_line():
    incomplete = BurdenStack.flat(
        fica="0.0765", futa_suta="0.019", workers_comp=None,
        general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
    )
    chain = ProviderChain([WageProvider({"47-2031": "32.00"})])
    lines = price_labor([_qty()], chain, lambda soc: incomplete, CTX)
    assert lines[0].extended is None
