"""Per-source staleness windows (2026-08-30 spec revision).

A single global window flagged every current annual BLS wage as stale
forever, turning the honesty signal into noise. Windows are now resolved by
longest matching prefix of PriceRef.source.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from engine.models.price import (
    DEFAULT_STALENESS_WINDOWS,
    PriceRef,
    staleness_window_for,
)


def _ref(source: str, as_of: date) -> PriceRef:
    return PriceRef(
        value=Decimal("1"), unit="ea", source=source, as_of=as_of,
        confidence="confirmed", rule="test",
    )


def test_default_window_is_90_days():
    assert staleness_window_for("book:Golden", DEFAULT_STALENESS_WINDOWS) == 90


def test_bls_oews_gets_the_annual_window():
    assert staleness_window_for(
        "bls:oews:47-2031:0038900", DEFAULT_STALENESS_WINDOWS) == 730


def test_longest_prefix_wins_over_shorter_prefix():
    windows = {"default": 90, "bls:": 30, "bls:oews": 730}
    assert staleness_window_for("bls:oews:47-2031:X", windows) == 730
    assert staleness_window_for("bls:ppi:WPU081", windows) == 30


def test_missing_default_falls_back_to_90():
    assert staleness_window_for("book:X", {"bls:oews": 730}) == 90


def test_a_400_day_old_bls_wage_is_not_stale():
    today = date(2026, 8, 31)
    ref = _ref("bls:oews:47-2031:0038900", date(2025, 5, 1))  # ~487 days
    window = staleness_window_for(ref.source, DEFAULT_STALENESS_WINDOWS)
    assert ref.is_stale(today, window) is False


def test_a_100_day_old_book_price_is_stale():
    today = date(2026, 8, 31)
    ref = _ref("book:Golden", date(2026, 5, 1))  # 122 days
    window = staleness_window_for(ref.source, DEFAULT_STALENESS_WINDOWS)
    assert ref.is_stale(today, window) is True


def test_staleness_stays_orthogonal_to_confidence():
    """A stale confirmed value is still included in arithmetic."""
    ref = _ref("book:Golden", date(2020, 1, 1))
    assert ref.included is True
