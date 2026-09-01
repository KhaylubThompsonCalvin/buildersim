import json
import pathlib
from datetime import date
from decimal import Decimal

from engine.models.price import PriceContext
from engine.providers.bls_ppi import BlsPpiEscalator
from engine.providers.local_book import LocalBookProvider

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
CTX = PriceContext(site_zip="97201", metro="0038900", as_of=date(2026, 8, 9), staleness_windows={"default": 90})


def _fetch(series_id: str) -> dict:
    return json.loads((FIXTURES / "bls_ppi_WPU081.json").read_text(encoding="utf-8"))


def _escalator():
    return BlsPpiEscalator(
        book=LocalBookProvider.from_csv(FIXTURES / "price_book.csv"),
        fetch=_fetch,
        series_for_sku={"DW-12": "WPU081"},
    )


def test_escalates_book_cost_by_index_ratio():
    ref = _escalator().material("DW-12", CTX)
    # book cost 16.95 quoted 2026-01 (index 200.0), latest index 220.0 -> x1.10
    assert ref.value == Decimal("18.65")
    assert ref.confidence == "escalated"
    assert "WPU081" in ref.source


def test_escalated_price_is_included_in_math():
    assert _escalator().material("DW-12", CTX).included is True


def test_sku_without_a_series_is_not_escalated():
    assert _escalator().material("2X4-STUD", CTX) is None


def test_seed_row_is_never_escalated():
    escalator = BlsPpiEscalator(
        book=LocalBookProvider.from_csv(FIXTURES / "price_book.csv"),
        fetch=_fetch, series_for_sku={"CONC-B": "WPU081"},
    )
    assert escalator.material("CONC-B", CTX) is None
