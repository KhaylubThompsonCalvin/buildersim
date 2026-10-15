"""Trade packs for the brother pilot (2026-10-15): ten trades, every quantity from a manufacturer document.

Facts: research run manors-20261015-180909 (pack-facts.md in the run folder). Each expected number below was
worked by hand from the published figure, then locked.

REQ-TP1 Ten sourced packs load: roofing, fiber-cement siding, composite decking, fence posts, LVP flooring,
        floor tile, batt insulation, exterior paint, exterior door, nail-fin window (23 packs in all).
REQ-TP2 Every new pack declares its sources and every material cites one.
REQ-TP3 Labor hours are never assumed: each new pack takes the crew's own hours per unit as an input.
REQ-TP4 The golden takeoffs below match the manufacturer figures.
REQ-TP5 The trades the new packs use can be given a contractor wage.
"""
from __future__ import annotations

import pathlib
from decimal import Decimal

import pytest

from engine.packs import load_all
from engine.takeoff import takeoff

ASSEMBLIES = pathlib.Path(__file__).parent.parent / "data" / "assemblies"
NEW = ["roofing.asphalt_shingle", "siding.fiber_cement_lap", "decking.composite", "fence.post_set",
       "flooring.lvp_click", "tile.floor_thinset", "insulation.batt_wall", "paint.exterior_aura",
       "doors.exterior_prehung", "windows.nail_fin"]


@pytest.fixture(scope="module")
def packs():
    return load_all(ASSEMBLIES)


def qty(result, sku):
    return next(m for m in result.materials if m.sku == sku).qty_with_waste


def test_ten_new_sourced_packs_load(packs):
    assert len(packs) == 23
    for pid in NEW:
        a = packs[pid]
        assert a.sources, pid
        assert all(m.source for m in a.materials), pid
        assert all(lab.basis for lab in a.labor), pid


def test_labor_comes_from_the_crews_own_rate(packs):
    for pid in NEW:
        a = packs[pid]
        rate_inputs = [i for i in a.inputs if i.key.startswith("crew_hours")]
        assert rate_inputs and all(i.default is None for i in rate_inputs), pid
        assert all(lab.productivity_hr_per == Decimal("1") for lab in a.labor), pid


def test_golden_roof(packs):
    # Owens Corning Duration: 4 bundles cover 98.4 sq ft, so 24.6 sq ft per bundle; 1968 / 24.6 = 80.
    r = takeoff(packs["roofing.asphalt_shingle"], {"roof_sf": 1968, "ridge_lf": 40, "crew_hours_per_square": 2.5})
    assert qty(r, "SHINGLE-OC-DUR") == Decimal("80")
    assert qty(r, "RIDGE-OC-DECO") == Decimal("40")
    assert qty(r, "UNDERLAY-SYN") == Decimal("1968")
    assert r.labor[0].hours == Decimal("49.2")


def test_golden_siding(packs):
    # HardiePlank chart: 12 ft planks per square = 100 / exposure (7 in gives 14); 1400 sq ft at 7 in is 200.
    r = takeoff(packs["siding.fiber_cement_lap"], {"wall_sf": 1400, "exposure_in": 7, "crew_hours_per_100sf": 3})
    assert qty(r, "HARDIE-PLANK-12") == Decimal("200")


def test_golden_deck(packs):
    # Trex: 5.5 in board plus 3/16 in gap = 5.6875 in per row; 320 sq ft * 12 / 5.6875 = 675.16, up to 676 lf.
    # Hidden fasteners: one box per 50 sq ft; 320 / 50 = 6.4, up to 7.
    r = takeoff(packs["decking.composite"], {"deck_sf": 320, "crew_hours_per_100sf": 6})
    assert qty(r, "TREX-BOARD-LF") == Decimal("676")
    assert qty(r, "TREX-HIDDEN-BOX") == Decimal("7")


def test_golden_fence_posts(packs):
    # Sakrete Rapid Post table, 4x4 post in 8 in hole at 36 in: 1.75 bags; 10 posts = 17.5, up to 18.
    r = takeoff(packs["fence.post_set"], {"post_count": 10, "bags_per_post": Decimal("1.75"), "crew_hours_per_post": 1})
    assert qty(r, "SAKRETE-RP-66") == Decimal("18")


def test_golden_lvp(packs):
    # Cartons = floor area / coverage printed on the carton; 500 / 23.4 = 21.37, up to 22.
    r = takeoff(packs["flooring.lvp_click"], {"floor_sf": 500, "carton_sf": Decimal("23.4"), "crew_hours_per_100sf": 2})
    assert qty(r, "LVP-CARTON") == Decimal("22")


def test_golden_tile(packs):
    # MultiSet 1/4 in square notch: 85 sq ft per 50 lb bag (low end); 200 / 85 = 2.35, up to 3.
    # Grout card, 12x12 tile at 1/8 in joint: 348 sq ft per 25 lb; 200 / 348, up to 1.
    r = takeoff(packs["tile.floor_thinset"], {"tile_sf": 200, "thinset_sf_per_bag": 85, "grout_sf_per_bag": 348,
                                               "crew_hours_per_100sf": 8})
    assert qty(r, "THINSET-MS-50") == Decimal("3")
    assert qty(r, "GROUT-SANDED-25") == Decimal("1")
    assert qty(r, "TILE-SF") == Decimal("200")


def test_golden_insulation(packs):
    # Owens Corning R-13 15x93 unfaced: 106.56 sq ft per package; 1065.6 / 106.56 = 10.
    r = takeoff(packs["insulation.batt_wall"], {"wall_sf": Decimal("1065.6"), "sf_per_bag": Decimal("106.56"),
                                                 "crew_hours_per_100sf": 1})
    assert qty(r, "BATT-BAG") == Decimal("10")


def test_golden_paint(packs):
    # Benjamin Moore Aura exterior: 350 to 450 sq ft per gallon (low end 350); 1400 sq ft x 2 coats / 350 = 8.
    r = takeoff(packs["paint.exterior_aura"], {"paint_sf": 1400, "coats": 2, "crew_hours_per_100sf": 1.5})
    assert qty(r, "PAINT-EXT-GAL") == Decimal("8")


def test_golden_door(packs):
    # JELD-WEN JII106: every prehung exterior door sits in a sill pan.
    r = takeoff(packs["doors.exterior_prehung"], {"door_count": 2, "crew_hours_per_door": 4})
    assert qty(r, "DOOR-PREHUNG-EXT") == Decimal("2") and qty(r, "SILL-PAN") == Decimal("2")


def test_golden_window(packs):
    # Pella nail fin: two sill tapes 12 in longer than the width, two jamb tapes 4 in taller than the height;
    # 3 windows at 36 x 48 in: 3 * (2*(36+12) + 2*(48+4)) / 12 = 50 lf.
    r = takeoff(packs["windows.nail_fin"], {"window_count": 3, "width_in": 36, "height_in": 48, "crew_hours_per_window": 3})
    assert qty(r, "WINDOW-NAILFIN") == Decimal("3")
    assert qty(r, "FLASH-TAPE-LF") == Decimal("50")


def test_new_trades_can_take_a_contractor_wage(packs):
    from webapp.services.labor_rates import TRADE_NAMES
    socs = {lab.soc for pid in NEW for lab in packs[pid].labor}
    assert socs <= set(TRADE_NAMES), socs - set(TRADE_NAMES)
