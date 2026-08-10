"""The economics chain.

direct -> overhead -> contingency -> break_even -> price -> tax -> total

Price is computed by DIVISION from margin. Multiplying by a markup is a
different and smaller number, and conflating the two is the most expensive
arithmetic error in the trades.
"""
from __future__ import annotations

from decimal import Decimal

from engine.money import to_cents
from engine.models.job import Job
from engine.models.rollup import Rollup


def _sum_extended(lines) -> Decimal:
    """Sum only includable lines. Excluded lines contribute nothing at all."""
    return sum((ln.extended for ln in lines if ln.extended is not None), Decimal(0))


def _overhead_rate(job: Job) -> tuple[Decimal | None, str | None]:
    s = job.settings
    if s.overhead_method == "per_labor_hour":
        if s.annual_overhead is None:
            return None, "annual_overhead is not configured"
        if s.annual_billable_hours is None:
            return None, "annual_billable_hours is not configured"
        if s.annual_billable_hours == 0:
            return None, "annual_billable_hours is zero"
        return (s.annual_overhead / s.annual_billable_hours), None
    if s.overhead_pct is None:
        return None, "overhead_pct is not configured"
    return s.overhead_pct, None


def rollup(job: Job) -> Rollup:
    material_cost = Decimal(0)
    labor_cost = Decimal(0)
    total_hours = Decimal(0)

    for item in job.work_items:
        if not item.valid:
            continue
        material_cost += _sum_extended(item.material_lines)
        labor_cost += _sum_extended(item.labor_lines)
        total_hours += sum(
            (ln.hours for ln in item.labor_lines if ln.extended is not None),
            Decimal(0),
        )

    material_cost = to_cents(material_cost)
    labor_cost = to_cents(labor_cost)
    direct_cost = to_cents(material_cost + labor_cost)

    rate, reason = _overhead_rate(job)
    if rate is None:
        return Rollup(
            material_cost=material_cost, labor_cost=labor_cost,
            direct_cost=direct_cost, total_labor_hours=total_hours,
            overhead_rate=None, overhead=None, contingency=None, break_even=None,
            margin_pct=None, price=None, equivalent_markup_pct=None,
            tax=None, total=None,
            cost_only=True,
            cost_only_reason=(
                f"COST ONLY - not a price: {reason}. "
                "No industry average is substituted."
            ),
        )

    s = job.settings
    overhead = (
        (total_hours * rate) if s.overhead_method == "per_labor_hour"
        else (direct_cost * rate)
    )
    overhead = to_cents(overhead)
    contingency = to_cents((direct_cost + overhead) * s.contingency_pct)
    break_even = to_cents(direct_cost + overhead + contingency)
    price = to_cents(break_even / (Decimal(1) - s.target_margin_pct))
    markup = (price - break_even) / break_even if break_even else Decimal(0)

    taxable = material_cost + (labor_cost if s.labor_taxable else Decimal(0))
    tax = to_cents(taxable * s.material_tax_rate)

    return Rollup(
        material_cost=material_cost, labor_cost=labor_cost, direct_cost=direct_cost,
        total_labor_hours=total_hours, overhead_rate=rate, overhead=overhead,
        contingency=contingency, break_even=break_even,
        margin_pct=s.target_margin_pct, price=price,
        equivalent_markup_pct=markup, tax=tax, total=to_cents(price + tax),
        cost_only=False, cost_only_reason=None,
    )
