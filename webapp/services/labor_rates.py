"""The contractor's own labor rates (2026-10-12; answers open item R7 in part).

Until now every wage came from one stored sample file (BLS mean wage for a
Portland carpenter), and the other trades were always gaps. Contractor
estimating tools keep labor rates in the contractor's own cost catalog
(public product pages, 2026-10-12), so here the contractor enters a base
hourly wage per trade on the Settings page. It is the FIRST labor source in
the pricing chain; burden is still applied on top. A trade with no rate falls
back to the existing chain unchanged (the stored sample wage for carpenters,
a named gap for the rest). Nothing here is estimated or looked up.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from engine.models.price import PriceContext, PriceRef
from webapp.db import utcnow

#: The trades the assembly packs use (data/assemblies/*/*.yaml), by SOC code.
TRADES: tuple[tuple[str, str], ...] = (
    ("47-2031", "Carpenter"),
    ("47-2081", "Drywall installer"),
    ("47-2141", "Painter"),
    ("47-2051", "Cement mason"),
    ("47-2061", "General laborer"),
    ("47-2181", "Roofer"),
    ("47-2042", "Floor layer"),
    ("47-2044", "Tile setter"),
    ("47-2131", "Insulation worker"),
)
TRADE_NAMES = dict(TRADES)
MAX_WAGE = Decimal("500")

GROUP = "labor_rates"


class LaborRateError(Exception):
    pass


def get_rates(db) -> dict[str, dict]:
    """{soc: {"wage": "34.00", "as_of": "2026-10-12"}} for trades with a rate."""
    from webapp.services.settings import get_group
    return get_group(db, GROUP)


def save_rates(db, form) -> dict[str, dict]:
    """Blank removes a trade's rate; a changed wage gets today's date; an
    unchanged wage keeps the date it was entered."""
    from webapp.services.settings import _put_group
    current = get_rates(db)
    today = utcnow().date().isoformat()
    value: dict[str, dict] = {}
    for soc, name in TRADES:
        raw = (form.get(f"wage_{soc}") or "").strip().lstrip("$")
        if not raw:
            continue
        try:
            wage = Decimal(raw).quantize(Decimal("0.01"))
        except InvalidOperation:
            raise LaborRateError(f"{name}: the wage must be a number, like 34.50.") from None
        if not (Decimal("0") < wage <= MAX_WAGE):
            raise LaborRateError(f"{name}: enter an hourly wage between 0 and {MAX_WAGE}.")
        before = current.get(soc)
        same = before is not None and Decimal(before["wage"]) == wage
        value[soc] = {"wage": str(wage), "as_of": before["as_of"] if same else today}
    _put_group(db, GROUP, value)
    return value


class ContractorRateProvider:
    """Answers labor only, from the contractor's own rates."""

    name = "contractor-rates"

    def __init__(self, rates: dict[str, dict]) -> None:
        self.rates = rates

    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None:
        return None

    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None:
        rate = self.rates.get(soc)
        if not rate:
            return None
        trade = TRADE_NAMES.get(soc, soc)
        return PriceRef(
            value=Decimal(rate["wage"]), unit="hr",
            source=f"rate:contractor:{soc}",
            as_of=date.fromisoformat(rate["as_of"]),
            confidence="confirmed",
            rule=f"Your base hourly wage for {trade.lower()}s, entered {rate['as_of']} (burden added on top)",
        )
