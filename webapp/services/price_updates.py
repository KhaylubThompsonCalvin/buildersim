"""Price updates for existing estimates (2026-10-12).

Pattern from public pages of contractor estimating tools: when catalog prices
change, existing job budgets keep their old prices until the contractor
reviews the differences and applies them. Here an estimate's price version is
sealed; this module compares it with what today's price book and labor rates
would give, line by line, WITHOUT changing anything. Applying is the existing
explicit Reprice, which appends a new price version and keeps the old one.
"""
from __future__ import annotations

from dataclasses import dataclass

from engine.models.price import PriceContext, PriceRef
from webapp.db import utcnow, local_date


@dataclass(frozen=True)
class Change:
    work_item: str
    what: str                # material description or trade
    kind: str                # "material" or "labor"
    old: PriceRef
    new: PriceRef

    @property
    def becomes_priced(self) -> bool:
        return not self.old.included and self.new.included

    @property
    def becomes_gap(self) -> bool:
        return self.old.included and not self.new.included


def _differs(a: PriceRef, b: PriceRef) -> bool:
    return (a.value, a.source, a.as_of, a.confidence) != (b.value, b.source, b.as_of, b.confidence)


def changes(store, view) -> list[Change]:
    if not view.revisions:
        return []
    sealed = view.job
    spec = store.spec_for(view.row)
    chain = store.chain()
    ctx = PriceContext(site_zip=sealed.site_zip, metro=None, as_of=local_date(utcnow()),
                       staleness_windows=spec["settings"]["staleness_windows"])
    found: list[Change] = []
    for item in sealed.work_items:
        if not item.valid:
            continue
        for line in item.material_lines:
            now = chain.material(line.sku, ctx)
            if _differs(line.unit_cost, now):
                found.append(Change(item.name, line.description, "material", line.unit_cost, now))
        for line in item.labor_lines:
            now = chain.labor(line.soc_code, ctx)
            if _differs(line.base_wage, now):
                found.append(Change(item.name, line.trade, "labor", line.base_wage, now))
    return found
