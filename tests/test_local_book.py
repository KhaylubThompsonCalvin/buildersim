import pathlib
from datetime import date
from decimal import Decimal

from engine.models.price import PriceContext
from engine.providers.base import ProviderChain
from engine.providers.local_book import LocalBookProvider

BOOK = pathlib.Path(__file__).parent / "fixtures" / "price_book.csv"
CTX = PriceContext(site_zip="97201", metro="CBSA-38900", as_of=date(2026, 8, 9), staleness_windows={"default": 90})


def test_confirmed_row_resolves():
    ref = LocalBookProvider.from_csv(BOOK).material("2X4-STUD", CTX)
    assert ref.value == Decimal("4.28")
    assert ref.unit == "ea"
    assert ref.confidence == "confirmed"
    assert ref.source == "book:HomeDepot"
    assert ref.as_of == date(2026, 8, 1)


def test_seed_row_resolves_as_seed_and_is_excluded():
    ref = LocalBookProvider.from_csv(BOOK).material("CONC-B", CTX)
    assert ref.confidence == "seed"
    assert ref.included is False


def test_unknown_sku_returns_none_so_the_chain_can_continue():
    assert LocalBookProvider.from_csv(BOOK).material("NOPE-1", CTX) is None


def test_stale_row_is_included_but_flagged():
    ref = LocalBookProvider.from_csv(BOOK).material("DW-12", CTX)
    assert ref.included is True
    assert ref.is_stale(CTX.as_of, CTX.staleness_windows["default"]) is True


def test_book_provides_no_labor():
    assert LocalBookProvider.from_csv(BOOK).labor("47-2031", CTX) is None


def test_chain_falls_through_to_unresolved():
    chain = ProviderChain([LocalBookProvider.from_csv(BOOK)])
    ref = chain.material("NOPE-1", CTX)
    assert ref.confidence == "unresolved"
    assert ref.included is False


def test_chain_returns_first_non_none():
    class Always:
        name = "always"

        def material(self, sku, ctx):
            from engine.models.price import PriceRef

            return PriceRef(
                value=Decimal("1.00"), unit="ea", source="always",
                as_of=ctx.as_of, confidence="confirmed", rule="test",
            )

        def labor(self, soc, ctx):
            return None

    chain = ProviderChain([Always(), LocalBookProvider.from_csv(BOOK)])
    assert chain.material("2X4-STUD", CTX).value == Decimal("1.00")
