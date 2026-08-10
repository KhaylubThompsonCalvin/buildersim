"""Money rounding, in one place.

Decimal.quantize defaults to ROUND_HALF_EVEN (banker's rounding), which turns
16.945 into 16.94. That is correct for statistics and wrong for invoices: the
trades round half up, and a contractor comparing our total against their own
arithmetic must get the same number. Every monetary quantize in the engine goes
through to_cents so the rule is stated once and cannot drift between modules.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENTS = Decimal("0.01")


def to_cents(value: Decimal) -> Decimal:
    """Round a monetary value to cents, half up."""
    return value.quantize(CENTS, rounding=ROUND_HALF_UP)
