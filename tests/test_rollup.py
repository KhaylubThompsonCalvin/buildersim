import uuid
from datetime import date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from engine.models.job import Job, JobSettings, MaterialLine, WorkItem
from engine.models.price import PriceRef
from engine.rollup import rollup


def _mat(extended: str | None, confidence: str = "confirmed") -> MaterialLine:
    return MaterialLine(
        sku="X", description="X", qty=Decimal("1"), unit="ea",
        waste_pct=Decimal("0"),
        unit_cost=PriceRef(
            value=Decimal(extended) if extended else None, unit="ea", source="test",
            as_of=date(2026, 8, 1) if extended else None,
            confidence=confidence, rule="test",
        ),
        extended=Decimal(extended) if extended else None,
    )


def _settings(**kw) -> JobSettings:
    base = dict(
        overhead_method="per_labor_hour",
        annual_overhead=Decimal("60000"),
        annual_billable_hours=Decimal("1500"),
        overhead_pct=None,
        contingency_pct=Decimal("0.05"),
        target_margin_pct=Decimal("0.25"),
        material_tax_rate=Decimal("0"),
        labor_taxable=False,
        staleness_windows={"default": 90},
    )
    return JobSettings(**{**base, **kw})


def _job(material_lines, labor_lines=(), **kw) -> Job:
    return Job(
        id=uuid.uuid4(), name="Test", client=None, site_zip="97201",
        status="draft", created_at=datetime(2026, 8, 9, 12, 0), bid_date=None,
        work_items=[
            WorkItem(
                id=uuid.uuid4(), assembly_id="a.b", pack_hash="0" * 64, name="w",
                inputs={}, waste_pct_override=None,
                material_lines=list(material_lines), labor_lines=list(labor_lines),
                valid=True, error=None,
            )
        ],
        settings=_settings(**kw), revision=1,
    )


def test_price_is_break_even_divided_by_one_minus_margin():
    r = rollup(_job([_mat("1000.00")]))
    assert r.direct_cost == Decimal("1000.00")
    assert r.overhead == Decimal("0.00")            # no labor hours
    assert r.contingency == Decimal("50.00")
    assert r.break_even == Decimal("1050.00")
    assert r.price == Decimal("1400.00")            # 1050 / 0.75


def test_equivalent_markup_is_reported_alongside_margin():
    r = rollup(_job([_mat("1000.00")]))
    assert r.margin_pct == Decimal("0.25")
    assert r.equivalent_markup_pct.quantize(Decimal("0.0001")) == Decimal("0.3333")


def test_margin_round_trips():
    r = rollup(_job([_mat("1000.00")]))
    assert (r.price * (Decimal(1) - r.margin_pct)).quantize(Decimal("0.01")) == r.break_even


def test_blank_overhead_inputs_halt_at_direct_cost():
    r = rollup(_job([_mat("1000.00")], annual_overhead=None))
    assert r.cost_only is True
    assert "annual_overhead" in r.cost_only_reason
    assert r.direct_cost == Decimal("1000.00")
    assert r.price is None


def test_margin_at_or_above_ceiling_is_rejected():
    with pytest.raises(ValidationError):
        _settings(target_margin_pct=Decimal("0.95"))


def test_seed_line_does_not_change_the_total():
    with_seed = rollup(_job([_mat("1000.00"), _mat(None, confidence="seed")]))
    without = rollup(_job([_mat("1000.00")]))
    assert with_seed.total == without.total, (
        "an excluded price must not change the total in any way"
    )


def test_unresolved_line_does_not_change_the_total():
    with_gap = rollup(_job([_mat("1000.00"), _mat(None, confidence="unresolved")]))
    without = rollup(_job([_mat("1000.00")]))
    assert with_gap.total == without.total


def test_tax_applies_to_materials_only_when_labor_not_taxable():
    r = rollup(_job([_mat("1000.00")], material_tax_rate=Decimal("0.08")))
    assert r.tax == Decimal("80.00")
    assert r.total == r.price + r.tax
