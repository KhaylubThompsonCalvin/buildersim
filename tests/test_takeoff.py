import pathlib
from decimal import Decimal

import pytest

from engine.packs import load_pack
from engine.takeoff import TakeoffError, takeoff

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "packs"


@pytest.fixture
def wall():
    return load_pack(FIXTURES / "good_wall.yaml")


def test_stud_count_rounds_up_after_waste(wall):
    result = takeoff(wall, {"length_ft": 20, "height_ft": 9, "spacing_in": 16})
    studs = next(m for m in result.materials if m.sku == "2X4-STUD")
    assert studs.qty_net == Decimal("16")
    # 16 * 1.10 = 17.6 -> you cannot buy 0.6 of a stud
    assert studs.qty_with_waste == Decimal("18")


def test_continuous_material_is_not_rounded(wall):
    result = takeoff(wall, {"length_ft": 20, "height_ft": 9, "spacing_in": 16})
    plate = next(m for m in result.materials if m.sku == "2X4-PLATE")
    assert plate.qty_net == Decimal("60")
    assert plate.qty_with_waste == Decimal("66.0")


def test_labor_hours_are_quantity_times_productivity(wall):
    result = takeoff(wall, {"length_ft": 20, "height_ft": 9, "spacing_in": 16})
    line = result.labor[0]
    assert line.quantity == Decimal("180")
    assert line.hours == Decimal("8.100")


def test_default_is_applied_when_input_omitted(wall):
    result = takeoff(wall, {"length_ft": 20})
    assert result.labor[0].quantity == Decimal("180")


def test_missing_required_input_raises(wall):
    with pytest.raises(TakeoffError, match="length_ft"):
        takeoff(wall, {"height_ft": 9})


def test_value_outside_choices_raises(wall):
    with pytest.raises(TakeoffError, match="spacing_in"):
        takeoff(wall, {"length_ft": 20, "spacing_in": 18})


def test_value_below_min_raises(wall):
    with pytest.raises(TakeoffError, match="min"):
        takeoff(wall, {"length_ft": -5})


def test_waste_override_replaces_pack_waste(wall):
    result = takeoff(wall, {"length_ft": 20}, waste_pct_override=Decimal("0"))
    studs = next(m for m in result.materials if m.sku == "2X4-STUD")
    assert studs.qty_with_waste == Decimal("16")
