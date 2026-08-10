from datetime import date
from decimal import Decimal

from engine.models.price import BurdenStack, PriceRef


def _ref(**kw) -> PriceRef:
    base = dict(
        value=Decimal("4.28"), unit="ea", source="book:HomeDepot",
        as_of=date(2026, 8, 1), confidence="confirmed", rule="price book lookup",
    )
    return PriceRef(**{**base, **kw})


def test_confirmed_price_is_included():
    assert _ref().included is True


def test_seed_price_is_excluded():
    assert _ref(confidence="seed", value=None, as_of=None).included is False


def test_unresolved_price_is_excluded():
    ref = PriceRef.unresolved(unit="ea", source="chain", rule="no provider answered")
    assert ref.included is False
    assert ref.value is None
    assert ref.confidence == "unresolved"


def test_escalated_price_is_included():
    assert _ref(confidence="escalated").included is True


def test_staleness_is_independent_of_confidence():
    ref = _ref(as_of=date(2026, 1, 1))
    assert ref.is_stale(date(2026, 8, 9), 90) is True
    assert ref.included is True, "stale prices still count; they only lower the score"


def test_price_ref_is_frozen():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _ref().value = Decimal("99")


def test_burden_multiplier():
    burden = BurdenStack.flat(
        fica="0.0765", futa_suta="0.019", workers_comp="0.12",
        general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
    )
    assert burden.multiplier == Decimal("1.2895")
    assert burden.included is True


def test_burden_with_unresolved_component_is_excluded():
    burden = BurdenStack.flat(
        fica="0.0765", futa_suta="0.019", workers_comp=None,
        general_liability="0.024", benefits="0.05", as_of=date(2026, 8, 1),
    )
    assert burden.included is False
    assert burden.multiplier is None
