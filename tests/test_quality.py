import uuid
from datetime import date, datetime
from decimal import Decimal

from engine.models.job import Job, JobSettings, MaterialLine, WorkItem
from engine.models.price import PriceRef
from engine.quality import assess

TODAY = date(2026, 8, 9)


def _mat(confidence="confirmed", as_of=date(2026, 8, 1), source="book:HomeDepot") -> MaterialLine:
    value = Decimal("4.28") if confidence in {"confirmed", "escalated"} else None
    return MaterialLine(
        sku="2X4-STUD", description="stud", qty=Decimal("18"), unit="ea",
        waste_pct=Decimal("10"),
        unit_cost=PriceRef(
            value=value, unit="ea", source=source,
            as_of=as_of if value else None, confidence=confidence, rule="test",
        ),
        extended=(Decimal("77.04") if value else None),
    )


def _job(lines, **setting_overrides) -> Job:
    base = dict(
        overhead_method="per_labor_hour", annual_overhead=Decimal("60000"),
        annual_billable_hours=Decimal("1500"), overhead_pct=None,
        contingency_pct=Decimal("0.05"), target_margin_pct=Decimal("0.25"),
        material_tax_rate=Decimal("0"), labor_taxable=False, staleness_windows={"default": 90},
    )
    return Job(
        id=uuid.uuid4(), name="T", client=None, site_zip="97201", status="draft",
        created_at=datetime(2026, 8, 9, 12, 0), bid_date=None,
        work_items=[
            WorkItem(
                id=uuid.uuid4(), assembly_id="a.b", pack_hash="0" * 64, name="w",
                inputs={}, waste_pct_override=None, material_lines=list(lines),
                labor_lines=[], valid=True, error=None,
            )
        ],
        settings=JobSettings(**{**base, **setting_overrides}), revision=1,
    )


def test_clean_job_scores_one():
    report = assess(_job([_mat()]), TODAY)
    assert report.gaps == []
    assert report.score == Decimal("1.00")
    assert report.degraded is False


def test_unresolved_line_becomes_a_gap():
    report = assess(_job([_mat(), _mat(confidence="unresolved")]), TODAY)
    kinds = [g.kind for g in report.gaps]
    assert "unresolved" in kinds
    assert report.resolved_lines == 1
    assert report.total_lines == 2
    assert report.score < Decimal("1.00")


def test_seed_line_becomes_a_gap():
    report = assess(_job([_mat(confidence="seed")]), TODAY)
    assert [g.kind for g in report.gaps] == ["seed"]


def test_stale_line_is_flagged_but_still_resolved():
    report = assess(_job([_mat(as_of=date(2026, 1, 1))]), TODAY)
    assert report.stale_lines == 1
    assert report.resolved_lines == 1
    assert [g.kind for g in report.gaps] == ["stale"]
    assert report.score < Decimal("1.00")


def test_missing_overhead_setting_is_a_gap():
    report = assess(_job([_mat()], annual_overhead=None), TODAY)
    assert any(g.kind == "setting" for g in report.gaps)


def test_degraded_is_derived_from_source_strings():
    report = assess(_job([_mat(source="cache:book:HomeDepot")]), TODAY)
    assert report.degraded is True
