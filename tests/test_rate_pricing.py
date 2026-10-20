"""Flat-rate pricing (2026-10-15): the design partner prices apartment work from a published rate card
(supremecommercialpainters.com service pages, research run manors-20261015-039a4c), not from costs.

REQ-R1 Choice inputs may be text; text inputs fill material codes ("RATE-APTPAINT-{package}-{unit_type}")
       and may never appear in a formula; an unknown placeholder fails at load time.
REQ-R2 A pack marked `pricing: rate` produces lines flagged as rate lines.
REQ-R3 The rollup adds rate lines AFTER overhead, contingency, and margin: a 725 dollar line stays 725.
REQ-R4 A job of only rate lines has a price even when overhead is not configured.
REQ-R5 Cost lines on the same job are still marked up exactly as before.
"""
from __future__ import annotations

import pathlib
from decimal import Decimal

import pytest

from engine.packs import PackError, load_pack
from engine.takeoff import TakeoffError, takeoff

FIX = pathlib.Path(__file__).parent / "fixtures"
PACK = FIX / "sourced_packs" / "rate_turnover.yaml"


def test_text_choices_fill_the_material_code():
    a = load_pack(PACK)
    assert a.pricing == "rate"
    r = takeoff(a, {"unit_type": "2x1", "package": "walls-trim", "units": 4})
    (m,) = r.materials
    assert m.sku == "RATE-APTPAINT-WALLS-TRIM-2X1" and m.qty_with_waste == Decimal("4") and m.rate is True


def test_a_text_choice_must_be_one_of_its_choices():
    with pytest.raises(TakeoffError, match="unit_type"):
        takeoff(load_pack(PACK), {"unit_type": "4x3", "package": "walls", "units": 1})


@pytest.mark.parametrize("name,word", [("rate_bad_text_in_formula.yaml", "text"), ("rate_bad_unknown_placeholder.yaml", "placeholder")])
def test_bad_rate_packs_fail_at_load(name, word):
    with pytest.raises(PackError, match=word):
        load_pack(FIX / name)


def _job(lines_cost, lines_rate, overhead_pct="0.10", margin="0.20", tax="0"):
    """A minimal engine Job with one cost line and one rate line."""
    import uuid
    from datetime import datetime, timezone
    from engine.models.job import Job, JobSettings, MaterialLine, WorkItem
    from engine.models.price import PriceRef

    def line(sku, amount, rate):
        ref = PriceRef(value=Decimal(amount), unit="ea", source="book:test", as_of=None, confidence="confirmed", rule="test")
        return MaterialLine(sku=sku, description=sku, qty=Decimal(1), unit="ea", waste_pct=Decimal(0), unit_cost=ref,
                            extended=Decimal(amount), rate=rate)

    items = []
    if lines_cost:
        items.append(WorkItem(id=uuid.uuid4(), assembly_id="c", pack_hash="h", name="cost", inputs={}, waste_pct_override=None,
                              material_lines=[line("C", a, False) for a in lines_cost], labor_lines=[], valid=True, error=None))
    if lines_rate:
        items.append(WorkItem(id=uuid.uuid4(), assembly_id="r", pack_hash="h", name="rate", inputs={}, waste_pct_override=None,
                              material_lines=[line("R", a, True) for a in lines_rate], labor_lines=[], valid=True, error=None))
    settings = JobSettings(overhead_method="pct_of_direct", annual_overhead=None, annual_billable_hours=None,
                           overhead_pct=None if overhead_pct is None else Decimal(overhead_pct), contingency_pct=Decimal(0),
                           target_margin_pct=Decimal(margin), material_tax_rate=Decimal(tax), labor_taxable=False,
                           staleness_windows={"default": 3650})
    return Job(id=uuid.uuid4(), name="j", client=None, site_zip="97201", status="bid", created_at=datetime.now(timezone.utc),
               bid_date=None, work_items=items, settings=settings, revision=1)


def test_rate_lines_are_added_after_margin_and_cost_lines_still_marked_up():
    from engine.rollup import rollup
    r = rollup(_job(["100.00"], ["725.00"]))
    # cost 100, overhead 10%, margin 20%: 110 / 0.8 = 137.50; plus the 725 rate line
    assert r.total == Decimal("862.50") and r.direct_cost == Decimal("100.00")


def test_a_rate_only_job_is_priced_without_overhead_settings():
    from engine.rollup import rollup
    r = rollup(_job([], ["725.00", "15.00"], overhead_pct=None))
    assert not r.cost_only and r.total == Decimal("740.00")
