"""Compute gaps and the data-quality score.

The score is computed from actual gaps, never asserted. `degraded` is derived
from the source strings already on the lines rather than stored, so it cannot
drift out of sync with the data it describes.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from engine.models.job import Job
from engine.models.price import staleness_window_for
from engine.models.rollup import Gap, GapReport

STALE_PENALTY = Decimal("0.5")
DEGRADED_PREFIXES = ("cache:", "fallback:")


def assess(job: Job, today: date) -> GapReport:
    gaps: list[Gap] = []
    resolved = 0
    total = 0
    stale = 0
    degraded = False
    windows = job.settings.staleness_windows

    for item in job.work_items:
        if not item.valid:
            gaps.append(Gap(
                kind="invalid_item", where=item.name,
                detail=item.error or "work item is invalid and excluded from the roll-up",
            ))
            continue

        for line in list(item.material_lines) + list(item.labor_lines):
            ref = getattr(line, "unit_cost", None) or getattr(line, "base_wage")
            total += 1
            if ref.source.startswith(DEGRADED_PREFIXES):
                degraded = True
            if ref.included:
                resolved += 1
                window = staleness_window_for(ref.source, windows)
                if ref.is_stale(today, window):
                    stale += 1
                    gaps.append(Gap(
                        kind="stale", where=f"{item.name}",
                        detail=(
                            f"{ref.source} priced {ref.as_of.isoformat()}, "
                            f"older than {window} days for this source"
                        ),
                    ))
            elif ref.confidence == "seed":
                gaps.append(Gap(
                    kind="seed", where=item.name,
                    detail=f"{ref.rule} - excluded from the total",
                ))
            else:
                gaps.append(Gap(
                    kind="unresolved", where=item.name,
                    detail=f"{ref.rule} - excluded from the total",
                ))

    s = job.settings
    if s.overhead_method == "per_labor_hour":
        for field in ("annual_overhead", "annual_billable_hours"):
            if getattr(s, field) is None:
                gaps.append(Gap(
                    kind="setting", where="settings",
                    detail=f"{field} is not configured; the job cannot be priced",
                ))
    elif s.overhead_pct is None:
        gaps.append(Gap(
            kind="setting", where="settings",
            detail="overhead_pct is not configured; the job cannot be priced",
        ))

    if total == 0:
        score = Decimal("0.00")
    else:
        raw = (Decimal(resolved) - STALE_PENALTY * Decimal(stale)) / Decimal(total)
        score = max(Decimal(0), raw).quantize(Decimal("0.01"))
    if any(g.kind == "setting" for g in gaps):
        score = (score * Decimal("0.5")).quantize(Decimal("0.01"))

    return GapReport(
        gaps=gaps, resolved_lines=resolved, total_lines=total,
        stale_lines=stale, score=score, degraded=degraded,
    )
