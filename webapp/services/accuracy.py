"""Photo measurement accuracy, from the contractor's own tape checks (2026-10-15).

When a photo-measured value is corrected with "checked with a tape measure", the pair is kept. The summary is the
honest answer to "how accurate is photo measuring?": real checks, the typical error, and how many fell within 2%.
"""
from __future__ import annotations

from decimal import Decimal
from statistics import median

from webapp.models import MeasureCheck

PHOTO_METHODS = {"photo_marker_plane": "printed measuring board", "photo_reference_taps": "known object in the photo"}
WITHIN = Decimal("2")


def pct(photo: Decimal, tape: Decimal) -> Decimal:
    return ((photo - tape) / tape * 100).quantize(Decimal("0.01"))


def record(db, job_row, m, tape_value: Decimal) -> MeasureCheck | None:
    if m.method not in PHOTO_METHODS or tape_value <= 0:
        return None
    photo = Decimal(m.value)
    check = MeasureCheck(job_id=job_row.id, measurement_key=m.key, label=m.label, method=m.method,
                         photo_value=m.value, tape_value=str(tape_value), unit=m.unit,
                         error=str((photo - tape_value).quantize(Decimal("0.01"))), error_pct=str(pct(photo, tape_value)),
                         confidence=m.confidence)
    db.add(check)
    return check


def summary(db) -> dict:
    out: dict[str, dict] = {}
    for c in db.query(MeasureCheck).order_by(MeasureCheck.id).all():
        out.setdefault(c.method, []).append(abs(Decimal(c.error_pct)))
    return {method: {"label": PHOTO_METHODS.get(method, method), "checks": len(errs),
                     "median_abs_pct": Decimal(median(errs)).quantize(Decimal("0.01")),
                     "within_2pct": sum(1 for e in errs if e <= WITHIN)}
            for method, errs in out.items()}
