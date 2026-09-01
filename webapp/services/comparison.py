"""Estimate vs actual comparison.

Comparisons are computed ONLY where both sides are known. An unknown
actual is a named gap, never a zero: pretending a crew logged zero hours
would invent a number.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from webapp.models import Actual


@dataclass(frozen=True)
class ComparisonRow:
    name: str
    unit: str
    estimated: Decimal
    actual: Decimal

    @property
    def variance(self) -> Decimal:
        return self.actual - self.estimated

    @property
    def variance_pct(self) -> Decimal | None:
        if self.estimated == 0:
            return None
        return ((self.actual - self.estimated) / self.estimated * 100
                ).quantize(Decimal("0.1"))


@dataclass(frozen=True)
class Comparison:
    labor: list[ComparisonRow]
    materials: list[ComparisonRow]
    material_cost: ComparisonRow | None
    gaps: list[str]


def compare(db, view) -> Comparison:
    """Compare the CURRENT revision's estimate against recorded actuals."""
    actuals = db.query(Actual).filter_by(job_id=view.row.id).all()

    est_labor: dict[str, Decimal] = {}
    est_materials: dict[str, tuple[Decimal, str]] = {}
    est_material_cost = Decimal("0")
    any_material_cost_estimated = False
    for item in view.job.work_items:
        if not item.valid:
            continue
        for line in item.labor_lines:
            est_labor[line.soc_code] = (
                est_labor.get(line.soc_code, Decimal("0")) + line.hours)
        for line in item.material_lines:
            qty, unit = est_materials.get(line.sku, (Decimal("0"), line.unit))
            est_materials[line.sku] = (qty + line.qty, unit)
            if line.extended is not None:
                est_material_cost += line.extended
                any_material_cost_estimated = True

    act_labor: dict[str, Decimal] = {}
    act_materials: dict[str, Decimal] = {}
    act_material_cost = Decimal("0")
    any_material_cost_actual = False
    for actual in actuals:
        value = Decimal(actual.value)
        if actual.kind == "labor_hours" and actual.soc_code:
            act_labor[actual.soc_code] = (
                act_labor.get(actual.soc_code, Decimal("0")) + value)
        elif actual.kind == "material_qty" and actual.sku:
            act_materials[actual.sku] = (
                act_materials.get(actual.sku, Decimal("0")) + value)
        elif actual.kind == "material_cost":
            act_material_cost += value
            any_material_cost_actual = True

    labor_rows: list[ComparisonRow] = []
    gaps: list[str] = []
    for soc, hours in sorted(est_labor.items()):
        if soc in act_labor:
            labor_rows.append(ComparisonRow(
                name=f"SOC {soc}", unit="hr",
                estimated=hours, actual=act_labor[soc]))
        else:
            gaps.append(f"labor SOC {soc}: no actual hours recorded")
    for soc in sorted(set(act_labor) - set(est_labor)):
        gaps.append(f"labor SOC {soc}: actuals recorded but not estimated")

    material_rows: list[ComparisonRow] = []
    for sku, (qty, unit) in sorted(est_materials.items()):
        if sku in act_materials:
            material_rows.append(ComparisonRow(
                name=sku, unit=unit, estimated=qty,
                actual=act_materials[sku]))
        else:
            gaps.append(f"material {sku}: no actual quantity recorded")
    for sku in sorted(set(act_materials) - set(est_materials)):
        gaps.append(f"material {sku}: actuals recorded but not estimated")

    cost_row = None
    if any_material_cost_actual and any_material_cost_estimated:
        cost_row = ComparisonRow(
            name="Material cost (recorded actuals vs estimated included "
                 "lines)", unit="$",
            estimated=est_material_cost, actual=act_material_cost)
    elif any_material_cost_actual:
        gaps.append("material cost: actuals recorded but the estimate has "
                    "no included material cost to compare")
    else:
        gaps.append("material cost: no actual costs recorded")

    return Comparison(labor=labor_rows, materials=material_rows,
                      material_cost=cost_row, gaps=gaps)
