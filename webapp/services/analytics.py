"""Internal analytics computed honestly from persisted data.

Every metric carries a documented definition. Insufficient data renders as
UNAVAILABLE, never as zero: an empty denominator is a gap, not a result.
The same read-only queries back the CSV export boundary, kept deliberately
compatible with a future Tableau/BI layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func

from webapp.models import (
    Actual,
    BidRevision,
    CaptureSession,
    Job,
    Measurement,
    PriceBookEntry,
)
from webapp.services.comparison import compare


@dataclass(frozen=True)
class Metric:
    name: str
    definition: str
    value: str | None          # None renders as UNAVAILABLE
    detail: str = ""

    @property
    def available(self) -> bool:
        return self.value is not None


def _latest_revisions(db) -> list[BidRevision]:
    sub = (db.query(BidRevision.job_id,
                    func.max(BidRevision.revision_number).label("n"))
           .group_by(BidRevision.job_id).subquery())
    return (db.query(BidRevision)
            .join(sub, (BidRevision.job_id == sub.c.job_id)
                  & (BidRevision.revision_number == sub.c.n)).all())


def compute_metrics(db, store) -> list[Metric]:
    metrics: list[Metric] = []

    jobs = db.query(Job).all()
    by_status: dict[str, int] = {}
    for job in jobs:
        by_status[job.status] = by_status.get(job.status, 0) + 1
    metrics.append(Metric(
        "Jobs by status",
        "Count of jobs per lifecycle status.",
        " · ".join(f"{k}: {v}" for k, v in sorted(by_status.items()))
        if jobs else None,
        detail=f"{len(jobs)} jobs total"))

    latest = _latest_revisions(db)
    scores = [Decimal(r.quality_score) for r in latest]
    metrics.append(Metric(
        "Data quality coverage",
        "Mean data-quality score of each job's current revision "
        "(sourced lines over total lines, stale-penalized).",
        f"{(sum(scores) / len(scores) * 100).quantize(Decimal('1'))}%"
        if scores else None,
        detail=f"{len(scores)} current revisions"))

    repriced = (db.query(BidRevision)
                .filter_by(reason="repriced")
                .order_by(BidRevision.id.desc()).all())
    deltas = []
    for revision in repriced:
        parent = db.get(BidRevision, revision.parent_revision_id) \
            if revision.parent_revision_id else None
        if parent and revision.price is not None and parent.price is not None:
            deltas.append(Decimal(revision.price) - Decimal(parent.price))
    metrics.append(Metric(
        "Reprice deltas",
        "Price change of each explicit Reprice against its parent revision "
        "(current price book vs the sealed one).",
        (f"{len(deltas)} reprices; mean delta "
         f"${(sum(deltas) / len(deltas)).quantize(Decimal('0.01'))}")
        if deltas else None))

    total_m = db.query(Measurement).count()
    verified = db.query(Measurement).filter(
        Measurement.verification_status.in_(("confirmed", "corrected"))
    ).count()
    metrics.append(Metric(
        "Measurement verification rate",
        "Confirmed or corrected measurements over all measurements.",
        f"{verified}/{total_m} ({verified * 100 // total_m}%)"
        if total_m else None))

    sessions = (db.query(CaptureSession.provider_id,
                         func.count(CaptureSession.id))
                .group_by(CaptureSession.provider_id).all())
    metrics.append(Metric(
        "Provider usage",
        "Capture sessions per measurement provider.",
        " · ".join(f"{p}: {c}" for p, c in sessions) if sessions else None))

    jobs_with_actuals = (db.query(Actual.job_id).distinct().count())
    metrics.append(Metric(
        "Estimate-vs-actual availability",
        "Jobs with at least one recorded actual over all jobs.",
        f"{jobs_with_actuals}/{len(jobs)}" if jobs else None))

    # variance metrics ONLY across jobs where both sides are known
    labor_est = labor_act = Decimal("0")
    mat_rows = 0
    mat_est = mat_act = Decimal("0")
    comparable_jobs = 0
    for job in jobs:
        if not db.query(Actual).filter_by(job_id=job.id).first():
            continue
        view = store.view(job)
        comparison = compare(db, view)
        if comparison.labor or comparison.materials:
            comparable_jobs += 1
        for row in comparison.labor:
            labor_est += row.estimated
            labor_act += row.actual
        for row in comparison.materials:
            mat_rows += 1
            mat_est += row.estimated
            mat_act += row.actual
    metrics.append(Metric(
        "Labor variance",
        "Actual minus estimated hours, summed over trades where BOTH sides "
        "are recorded. Unknown actuals are excluded, never zero-filled.",
        (f"{(labor_act - labor_est).quantize(Decimal('0.1'))} hr "
         f"({labor_act} actual vs {labor_est} estimated)")
        if labor_est > 0 else None,
        detail=f"{comparable_jobs} comparable jobs"))
    metrics.append(Metric(
        "Material quantity variance",
        "Actual minus estimated quantity, summed over skus where BOTH "
        "sides are recorded.",
        f"{(mat_act - mat_est).quantize(Decimal('0.01'))} across "
        f"{mat_rows} skus" if mat_rows else None))

    eligible = db.query(PriceBookEntry).filter_by(
        active=True, confidence="confirmed").count()
    total_book = db.query(PriceBookEntry).count()
    metrics.append(Metric(
        "Price book coverage",
        "Active confirmed prices over all price book rows.",
        f"{eligible}/{total_book}" if total_book else None))

    return metrics


# --- export boundary ---------------------------------------------------------
# Column allowlists per dataset. Nothing security-sensitive ever appears:
# no password hashes, token digests, session data, or email bodies.

EXPORT_DATASETS: dict[str, tuple[str, ...]] = {
    "jobs": ("public_id", "name", "client_name", "site_zip", "status",
             "created_at"),
    "revisions": ("job_id", "revision_number", "reason", "label",
                  "book_label", "priced_on", "direct_cost", "price",
                  "total", "cost_only", "quality_score", "created_at"),
    "measurements": ("job_id", "key", "label", "value", "unit", "source",
                     "method", "captured_at", "confidence",
                     "verification_status"),
    "actuals": ("job_id", "kind", "soc_code", "sku", "value", "unit",
                "recorded_on", "note"),
    "price_book": ("sku", "item", "unit", "cost", "supplier", "quoted_on",
                   "confidence", "active"),
    "capture_sessions": ("job_id", "provider_id", "provider_type",
                         "device_info", "status", "accepted_count",
                         "started_at", "completed_at"),
}

_DATASET_MODELS = {
    "jobs": Job, "revisions": BidRevision, "measurements": Measurement,
    "actuals": Actual, "price_book": PriceBookEntry,
    "capture_sessions": CaptureSession,
}


def export_rows(db, dataset: str) -> tuple[tuple[str, ...], list[tuple]]:
    """(header, rows) for a dataset, restricted to its allowlist."""
    columns = EXPORT_DATASETS[dataset]
    model = _DATASET_MODELS[dataset]
    rows = []
    for obj in db.query(model).order_by(model.id).all():
        rows.append(tuple(getattr(obj, c) for c in columns))
    return columns, rows
