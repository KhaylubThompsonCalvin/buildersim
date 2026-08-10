from decimal import Decimal

import pytest

from engine.expr import ExpressionError, compile_expr


def _ev(src: str, **values) -> Decimal:
    names = set(values)
    return compile_expr(src, names).evaluate({k: Decimal(str(v)) for k, v in values.items()})


def test_arithmetic_returns_decimal():
    result = _ev("length_ft * 3", length_ft=20)
    assert result == Decimal("60")
    assert isinstance(result, Decimal)


def test_whitelisted_function():
    assert _ev("ceil(length_ft * 12 / spacing_in) + 1", length_ft=20, spacing_in=16) == Decimal("16")


def test_unknown_name_rejected_at_compile_time():
    with pytest.raises(ExpressionError, match="unknown name 'width_ft'"):
        compile_expr("width_ft * 2", {"length_ft"})


def test_attribute_access_rejected():
    with pytest.raises(ExpressionError):
        compile_expr("length_ft.__class__", {"length_ft"})


def test_disallowed_call_rejected():
    with pytest.raises(ExpressionError):
        compile_expr("__import__('os').system('echo hi')", {"length_ft"})


def test_huge_exponent_rejected():
    with pytest.raises(ExpressionError, match="exponent"):
        compile_expr("9 ** 9 ** 9", set())


def test_division_by_zero_is_expression_error():
    with pytest.raises(ExpressionError, match="division by zero"):
        _ev("length_ft / 0", length_ft=20)
