import pathlib
from datetime import date
from decimal import Decimal

from engine.models.price import PriceContext
from engine.pricing import price_materials
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider
from engine.takeoff import MaterialQty

BOOK = pathlib.Path(__file__).parent / "fixtures" / "price_book.csv"
CTX = PriceContext(site_zip="97201", metro="CBSA-38900", as_of=date(2026, 8, 9), staleness_windows={"default": 90})


def _chain():
    return ProviderChain([LocalBookProvider.from_csv(BOOK)])


def _qty(sku: str, n: str) -> MaterialQty:
    return MaterialQty(
        sku=sku, qty_net=Decimal(n), qty_with_waste=Decimal(n),
        waste_pct=Decimal("0"), rounding="up",
    )


def test_extended_is_qty_times_unit_cost():
    lines = price_materials([_qty("2X4-STUD", "18")], _chain(), CTX)
    assert lines[0].extended == Decimal("77.04")
    assert lines[0].unit == "ea"


def test_seed_price_produces_no_extended():
    lines = price_materials([_qty("CONC-B", "5")], _chain(), CTX)
    assert lines[0].unit_cost.confidence == "seed"
    assert lines[0].extended is None


def test_unresolved_sku_produces_no_extended():
    lines = price_materials([_qty("NOPE-1", "5")], _chain(), CTX)
    assert lines[0].unit_cost.confidence == "unresolved"
    assert lines[0].extended is None


def test_extended_is_decimal_not_float():
    lines = price_materials([_qty("2X4-PLATE", "66")], _chain(), CTX)
    assert isinstance(lines[0].extended, Decimal)
