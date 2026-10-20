"""Sourced assembly packs (brother pilot slice 2, 2026-10-15): never invent a number.

REQ-PS1 A pack may declare sources (id, title, publisher, url, retrieved date, what it covers).
REQ-PS2 When a pack declares sources, every material must cite one by id; an unknown id or an
        uncited material fails at load time.
REQ-PS3 Labor may carry a confidence (low, medium, high) and a basis, so starting values are labelled.
REQ-PS4 Packs without sources (the original 13) still load unchanged.
"""
from __future__ import annotations

import pathlib

import pytest

from engine.packs import PackError, load_all, load_pack

FIX = pathlib.Path(__file__).parent / "fixtures"
REPO = pathlib.Path(__file__).resolve().parents[1]


def test_sources_and_labor_confidence_load():
    a = load_pack(FIX / "sourced_packs" / "good_roof.yaml")
    s = a.sources[0]
    assert (s.id, s.publisher, s.url, s.retrieved) == ("mfr", "Example Co", "https://example.com/guide", "2026-10-15")
    assert a.materials[0].source == "mfr"
    assert a.labor[0].confidence == "low" and "actuals" in a.labor[0].basis


@pytest.mark.parametrize("name,word", [("sourced_packs_bad_unknown.yaml", "unknown source"), ("sourced_packs_bad_uncited.yaml", "cite")])
def test_materials_must_cite_a_declared_source(name, word):
    with pytest.raises(PackError, match=word):
        load_pack(FIX / name)


def test_unsourced_packs_still_load():
    packs = load_all(REPO / "data" / "assemblies")
    assert "drywall.hang_finish" in packs and packs["drywall.hang_finish"].sources == []
