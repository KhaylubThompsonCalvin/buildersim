"""What is real and what is sample, computed from the data (2026-10-12).

The demo banner used to say "sample data throughout" whenever the app ran in
demo mode, even after a contractor entered real prices. Now it is built from
what is actually in the price book and the labor rates, so it stays true:
- sample material prices are the rows from the fictional supplier "Golden"
  (webapp/demo_data); every other confirmed row is the contractor's
- the carpenter wage is a sample when it comes from the stored BLS file
  (no contractor rate entered for that trade)
"""
from __future__ import annotations

from dataclasses import dataclass

from webapp.models import PriceBookEntry

SAMPLE_SUPPLIER_PREFIX = "Golden"
SAMPLE_WAGE_SOC = "47-2031"          # the only trade the stored wage file covers
ALL_SAMPLE_TEXT = "Demo workspace: sample data throughout. Prices are samples, not real quotes."


def is_sample_source(source: str | None) -> bool:
    return bool(source) and (source.startswith(f"book:{SAMPLE_SUPPLIER_PREFIX}")
                             or source.startswith("bls:"))


@dataclass(frozen=True)
class Status:
    priced: int              # active rows with a confirmed cost
    sample: int              # of those, from the sample supplier
    sample_wage: bool        # the carpenter wage still comes from the sample file

    @property
    def all_sample(self) -> bool:
        return self.sample == self.priced and self.sample_wage

    @property
    def none_sample(self) -> bool:
        return self.sample == 0 and not self.sample_wage


def status(db) -> Status:
    from webapp.services.labor_rates import get_rates
    rows = (db.query(PriceBookEntry)
            .filter_by(active=True, confidence="confirmed").all())
    priced = [r for r in rows if r.cost]
    sample = [r for r in priced if (r.supplier or "").startswith(SAMPLE_SUPPLIER_PREFIX)]
    return Status(priced=len(priced), sample=len(sample),
                  sample_wage=SAMPLE_WAGE_SOC not in get_rates(db))


def banner(s: Status) -> str:
    if s.all_sample:
        return ALL_SAMPLE_TEXT
    if s.none_sample:
        return "Demo workspace: the jobs are examples. Every price and labor rate is yours."
    parts = []
    if s.sample:
        parts.append(f"{s.sample} of {s.priced} material prices are samples")
    else:
        parts.append("material prices are yours")
    parts.append("the carpenter wage is a sample" if s.sample_wage else "labor rates are yours")
    text = "; ".join(parts)
    return f"Demo workspace: {text[0].upper()}{text[1:]}. Lines marked SAMPLE are not real quotes."


def sample_kinds(view) -> set[str]:
    """Which kinds of sample price this job's current version uses:
    "material" (the fictional supplier) and/or "wage" (the stored wage file)."""
    kinds: set[str] = set()
    for item in view.job.work_items:
        if any(is_sample_source(line.unit_cost.source) for line in item.material_lines):
            kinds.add("material")
        if any(is_sample_source(line.base_wage.source) for line in item.labor_lines):
            kinds.add("wage")
    return kinds


def uses_samples(view) -> bool:
    """True when this job's current price version uses any sample price."""
    return bool(sample_kinds(view))


def sample_note(view) -> str:
    """The estimate's internal note, naming only the samples this job uses."""
    kinds = sample_kinds(view)
    if kinds == {"material", "wage"}:
        return ("SAMPLE DATA: these prices and wages come from a fictional supplier "
                "and a stored sample wage file. This is not a real quote.")
    if kinds == {"material"}:
        return ("SAMPLE DATA: some material prices come from a fictional supplier "
                "(marked SAMPLE). This is not a real quote.")
    if kinds == {"wage"}:
        return ("SAMPLE DATA: the labor wage comes from a stored sample file "
                "(marked SAMPLE). This is not a real quote.")
    return ""
