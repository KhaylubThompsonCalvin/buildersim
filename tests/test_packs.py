import pathlib
from decimal import Decimal

import pytest

from engine.packs import PackError, load_all, load_pack

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "packs"
BAD_FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "bad_packs"


def test_loads_assembly_fields():
    a = load_pack(FIXTURES / "good_wall.yaml")
    assert a.id == "framing.wall.interior"
    assert a.trade == "framing"
    assert [i.key for i in a.inputs] == ["length_ft", "height_ft", "spacing_in"]
    assert a.materials[0].sku == "2X4-STUD"
    assert a.materials[0].waste_pct == Decimal("10")
    assert a.labor[0].soc == "47-2031"
    assert len(a.steps) == 1


def test_rounding_defaults_to_up():
    a = load_pack(FIXTURES / "good_wall.yaml")
    assert a.materials[0].rounding == "up"
    assert a.materials[1].rounding == "none"


def test_pack_hash_is_content_addressed_and_stable():
    a = load_pack(FIXTURES / "good_wall.yaml")
    b = load_pack(FIXTURES / "good_wall.yaml")
    assert a.pack_hash == b.pack_hash
    assert len(a.pack_hash) == 64


def test_unknown_name_in_formula_fails_at_load_time():
    with pytest.raises(PackError, match="unknown name 'width_ft'"):
        load_pack(BAD_FIXTURES / "bad_formula.yaml")


def test_load_all_keys_by_assembly_id():
    packs = load_all(FIXTURES)
    assert "framing.wall.interior" in packs


def test_unused_declared_input_is_rejected(tmp_path):
    src = (FIXTURES / "good_wall.yaml").read_text(encoding="utf-8")
    src = src.replace(
        "  - {key: length_ft,  label: Wall length,  unit: ft, type: number, min: 0}",
        "  - {key: length_ft,  label: Wall length,  unit: ft, type: number, min: 0}\n"
        "  - {key: unused_ft,  label: Unused,       unit: ft, type: number}",
    )
    path = tmp_path / "unused.yaml"
    path.write_text(src, encoding="utf-8")
    with pytest.raises(PackError, match="declared but never used"):
        load_pack(path)


def test_empty_steps_rejected(tmp_path):
    src = (FIXTURES / "good_wall.yaml").read_text(encoding="utf-8")
    src = src.split("steps:")[0] + "steps: []\n"
    path = tmp_path / "nosteps.yaml"
    path.write_text(src, encoding="utf-8")
    with pytest.raises(PackError, match="at least one step"):
        load_pack(path)
