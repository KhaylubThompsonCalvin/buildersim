"""Market index observations: import with provenance, status, and per-job context.

Trust rules:
- the index is CONTEXT, never a price: nothing here writes a PriceRef, a book row,
  or a revision; the engine's escalator stays unwired
- every observation carries its series, source, the file hash, who imported it,
  and when; the value is Decimal-as-TEXT
- a quote month without an observation is a named gap, never a number
- only series in SERIES can be imported, so a stray CSV cannot pose as market data
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from engine.market_index import preliminary_months, IndexDrift, IndexPoint, drift, parse_fred_csv

from webapp.db import utcnow
from webapp.models import MarketIndexObservation, User


class MarketIndexError(Exception):
    pass


#: Series the product knows how to read and label. Values are display facts
#: from the publisher's own page (FRED series WPUSI012011, seen 2026-10-14).
SERIES: dict[str, dict] = {
    "WPUSI012011": {
        "label": "Construction materials (BLS Producer Price Index, special index)",
        "publisher": "U.S. Bureau of Labor Statistics, read as the FRED CSV",
        "units": "index, 1982 = 100, not seasonally adjusted, monthly",
        "applies_to": "material",
        "home": "https://fred.stlouisfed.org/series/WPUSI012011",
    },
}
DEFAULT_SERIES = "WPUSI012011"


def month_range(months: list[date]) -> str:
    """'May 2026 to Aug 2026' (or one month, or empty)."""
    if not months:
        return ""
    first, last = min(months), max(months)
    return first.strftime('%b %Y') if first == last else f"{first.strftime('%b %Y')} to {last.strftime('%b %Y')}"


def attribution(series_id: str) -> str:
    """The credit line shown wherever an observation is displayed (REQ-A1, A2). A server-side
    constant: FRED's legal notice (read 2026-10-14) asks that data shown in reports credit FRED
    and the original source; BLS data are public domain. No setting can remove or alter it."""
    meta = SERIES.get(series_id, {})
    return (f"Index data: {meta.get('label', series_id)}, series {series_id}, retrieved from FRED "
            "(Federal Reserve Bank of St. Louis); source: U.S. Bureau of Labor Statistics. "
            "Shown as context only.")


def import_csv(db, text: str, *, series_id: str, source_url: str | None,
               file_name: str, user: User | None = None) -> dict:
    """Upsert the observations of one FRED CSV. Idempotent: an unchanged row is
    counted, not rewritten. The CALLER takes the database backup first."""
    if series_id not in SERIES:
        raise MarketIndexError(
            f"unknown series {series_id!r}; known: {', '.join(sorted(SERIES))}")
    try:
        points, skipped = parse_fred_csv(text, series_id)
    except ValueError as exc:
        raise MarketIndexError(str(exc)) from exc
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    existing = {row.observation_date: row for row in
                db.query(MarketIndexObservation).filter_by(series_id=series_id).all()}
    created = updated = unchanged = 0
    now = utcnow()
    for p in points:
        value = str(p.value)
        row = existing.get(p.observed)
        if row is None:
            db.add(MarketIndexObservation(
                series_id=series_id, observation_date=p.observed, value=value,
                source=f"fred:{series_id}", source_url=source_url,
                file_name=file_name[:80], file_sha256=sha,
                imported_by_id=user.id if user else None, imported_at=now))
            created += 1
        elif row.value != value:
            row.value, row.source_url, row.file_name, row.file_sha256 = value, source_url, file_name[:80], sha
            row.imported_by_id, row.imported_at = (user.id if user else None), now
            updated += 1
        else:
            unchanged += 1
    db.flush()
    return {"created": created, "updated": updated, "unchanged": unchanged, "skipped": skipped}


def points(db, series_id: str) -> list[IndexPoint]:
    rows = (db.query(MarketIndexObservation).filter_by(series_id=series_id)
            .order_by(MarketIndexObservation.observation_date).all())
    return [IndexPoint(r.observation_date, Decimal(r.value)) for r in rows]


def status(db, series_id: str = DEFAULT_SERIES) -> dict:
    rows = (db.query(MarketIndexObservation).filter_by(series_id=series_id)
            .order_by(MarketIndexObservation.observation_date).all())
    info = dict(SERIES.get(series_id, {}), series_id=series_id, count=len(rows),
                first=None, latest=None, latest_value=None, imported_at=None,
                source_url=None, file_name=None, gap=None)
    if not rows:
        info["gap"] = "no observations loaded yet: import the FRED CSV to show market context"
        return info
    last = rows[-1]
    info.update(first=rows[0].observation_date, latest=last.observation_date,
                latest_value=last.value, imported_at=max(r.imported_at for r in rows),
                source_url=last.source_url, file_name=last.file_name,
                attribution=attribution(series_id))
    prelim = sorted(preliminary_months([IndexPoint(r.observation_date, r.value) for r in rows]))
    info.update(preliminary=prelim, preliminary_range=month_range(prelim))
    return info


@dataclass(frozen=True)
class LineContext:
    work_item: str
    sku: str
    description: str
    quoted_on: date
    drift: IndexDrift | None

    @property
    def text(self) -> str:
        if self.drift is None:
            return f"no index observation for {self.quoted_on.strftime('%b %Y')} (gap)"
        return self.drift.label


@dataclass(frozen=True)
class MarketContext:
    series_id: str
    series_label: str
    publisher: str
    latest: date
    latest_value: str
    lines: list[LineContext]
    attribution: str = ""
    preliminary: tuple = ()

    @property
    def preliminary_range(self) -> str:
        return month_range(list(self.preliminary))

    @property
    def oldest(self) -> LineContext | None:
        dated = [l for l in self.lines if l.drift is not None]
        return min(dated, key=lambda l: l.drift.from_month) if dated else None

    @property
    def gaps(self) -> int:
        return sum(1 for l in self.lines if l.drift is None)


def job_context(db, view, series_id: str = DEFAULT_SERIES) -> MarketContext | None:
    """Per material line: the index change from its quote month to the latest
    observation. None when no observations are loaded (the estimate stays silent
    rather than showing an empty panel)."""
    pts = points(db, series_id)
    if not pts:
        return None
    lines: list[LineContext] = []
    for item in view.job.work_items:
        if not item.valid:
            continue
        for line in item.material_lines:
            ref = line.unit_cost
            if ref.as_of is None:
                continue
            lines.append(LineContext(work_item=item.name, sku=line.sku,
                                     description=line.description, quoted_on=ref.as_of,
                                     drift=drift(pts, ref.as_of)))
    latest = max(pts, key=lambda p: p.observed)
    meta = SERIES[series_id]
    return MarketContext(series_id=series_id, series_label=meta["label"],
                         publisher=meta["publisher"], latest=latest.observed,
                         latest_value=str(latest.value), lines=lines,
                         attribution=attribution(series_id),
                         preliminary=tuple(sorted(preliminary_months(pts))))


def lineage_lookup(ctx: MarketContext | None) -> dict[tuple[str, str], str]:
    """(work item, sku) -> display text for the lineage page."""
    if ctx is None:
        return {}
    return {(l.work_item, l.sku): l.text for l in ctx.lines}
