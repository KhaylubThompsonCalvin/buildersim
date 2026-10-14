"""Market index context: how far a published price index moved since a quote.

Pure arithmetic over observations the caller supplies. It never changes a price:
the escalator in providers/bls_ppi.py is the only place an index touches a value,
and it is not wired in. This module answers one question for display,
"what did the market do between the quote month and the latest observation?",
or says that it cannot (None), never a guessed number.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MAX_OBSERVATIONS = 5000


@dataclass(frozen=True)
class IndexPoint:
    observed: date
    value: Decimal


@dataclass(frozen=True)
class IndexDrift:
    from_month: date
    from_value: Decimal
    to_month: date
    to_value: Decimal
    pct_change: Decimal  # one decimal, half-up; sign kept

    @property
    def label(self) -> str:
        sign = "+" if self.pct_change > 0 else ""
        return f"{sign}{self.pct_change}% since {self.from_month.strftime('%b %Y')}"


def drift(points: list[IndexPoint], quoted_on: date) -> IndexDrift | None:
    """Change from the observation in the quote's month to the latest observation.

    Monthly series are keyed by (year, month). No observation for the quote month
    means no answer: the caller shows a named gap.
    """
    if not points:
        return None
    by_month = {(p.observed.year, p.observed.month): p for p in points}
    base = by_month.get((quoted_on.year, quoted_on.month))
    if base is None or base.value == 0:
        return None
    latest = max(points, key=lambda p: p.observed)
    pct = ((latest.value - base.value) / base.value * 100).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP)
    return IndexDrift(from_month=base.observed, from_value=base.value,
                      to_month=latest.observed, to_value=latest.value, pct_change=pct)


def parse_fred_csv(text: str, series_id: str) -> tuple[list[IndexPoint], int]:
    """Read a FRED series download (header `observation_date,<SERIES>`).

    Returns the points and how many rows were skipped because FRED marks a
    missing value with a dot. Anything else that is not a date or a number is
    refused: a bad file is reported, never half-loaded.
    """
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    expected = ["observation_date", series_id]
    if header is None or [h.strip() for h in header] != expected:
        raise ValueError("CSV header must be exactly: " + ",".join(expected))
    points: list[IndexPoint] = []
    skipped = 0
    for number, row in enumerate(reader, start=2):
        if not row or not any(cell.strip() for cell in row):
            continue
        if len(row) != 2:
            raise ValueError(f"line {number}: expected 2 columns, found {len(row)}")
        raw_date, raw_value = row[0].strip(), row[1].strip()
        try:
            observed = date.fromisoformat(raw_date)
        except ValueError as exc:
            raise ValueError(f"line {number}: {raw_date!r} is not a YYYY-MM-DD date") from exc
        if raw_value in ("", "."):
            skipped += 1
            continue
        try:
            value = Decimal(raw_value)
        except InvalidOperation as exc:
            raise ValueError(f"line {number}: {raw_value!r} is not a number") from exc
        points.append(IndexPoint(observed, value))
        if len(points) > MAX_OBSERVATIONS:
            raise ValueError(f"more than {MAX_OBSERVATIONS} observations; refusing")
    return points, skipped
