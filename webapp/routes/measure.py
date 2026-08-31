"""Field measure / scan flow.

Capture hardware (RoomPlan, ARCore, camera depth) is a LATER dedicated
subsystem. This flow implements the UX states those providers will plug into,
with capture explicitly SIMULATED and labeled as such on screen. The trust
rule extends to measurements: a value the contractor has not confirmed or
corrected never feeds the estimate.

Request discipline:
- GET routes render only; nothing mutates on a read.
- The simulated capture "finding the room" is a POST (scan_complete).
- HTMX requests receive fragments swapped into #stage; a plain browser
  request is redirected to the full measure page so the user is never
  stranded on a bare fragment without the app shell.

States, swapped into the stage via HTMX:

    capability -> permission -> ready -> scanning -(POST scan)-> detected -> review
    capability -> unsupported -> manual (fallback)
    review: per-measurement confirm / correct / rescan; low-confidence warning
    review -> apply (plain form POST) -> estimate
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint, abort, current_app, redirect, render_template, request, url_for,
)

from webapp.demo import DemoStore

bp = Blueprint("measure", __name__, url_prefix="/jobs/<slug>/measure")

STATES = {
    "capability", "permission", "ready", "scanning", "detected",
    "review", "unsupported", "manual",
}

#: Errors carried across a non-HTMX redirect as ?error=<code>.
ERRORS = {
    "wall-a": (
        "Confirm both Wall A measurements first - unverified values "
        "never feed the estimate."
    ),
    "value": "Enter the measured value as a positive number.",
    "label": "Name the measurement so the estimate can trace it.",
}


def _store() -> DemoStore:
    return current_app.extensions["demo_store"]


def _job_or_404(slug: str):
    demo_job = _store().get(slug)
    if demo_job is None:
        abort(404)
    return demo_job


def _is_htmx() -> bool:
    return request.headers.get("HX-Request") == "true"


def _stage_or_page(demo_job, state: str, **ctx):
    """Fragment for HTMX, full-page redirect for a plain browser request."""
    if _is_htmx():
        return render_template(f"measure/{state}.html", j=demo_job, **ctx)
    return redirect(url_for("measure.measure", slug=demo_job.slug, state=state))


@bp.get("/")
def measure(slug: str):
    demo_job = _job_or_404(slug)
    state = request.args.get("state")
    if state not in STATES:
        state = "review" if demo_job.measurements else "capability"
    error = ERRORS.get(request.args.get("error", ""))
    return render_template("measure.html", j=demo_job, state=state, error=error)


@bp.get("/state/<state>")
def state(slug: str, state: str):
    """Render a stage state. Renders only; never mutates."""
    demo_job = _job_or_404(slug)
    if state not in STATES:
        abort(404)
    return _stage_or_page(demo_job, state)


@bp.post("/scan")
def scan_complete(slug: str):
    """The simulated capture 'finds' the room. The one mutating scan step."""
    demo_job = _job_or_404(slug)
    _store().simulate_scan(demo_job)
    return _stage_or_page(demo_job, "detected")


@bp.post("/confirm/<key>")
def confirm(slug: str, key: str):
    demo_job = _job_or_404(slug)
    _store().confirm_measurement(demo_job, key)
    return _stage_or_page(demo_job, "review")


@bp.get("/edit/<key>")
def edit(slug: str, key: str):
    demo_job = _job_or_404(slug)
    m = next((m for m in demo_job.measurements if m.key == key), None)
    if m is None:
        abort(404)
    if not _is_htmx():
        return redirect(url_for("measure.measure", slug=demo_job.slug))
    return render_template("measure/edit.html", j=demo_job, m=m)


@bp.post("/edit/<key>")
def correct(slug: str, key: str):
    demo_job = _job_or_404(slug)
    raw = (request.form.get("value") or "").strip()
    try:
        value = Decimal(raw)
        if value <= 0:
            raise InvalidOperation
    except InvalidOperation:
        if not _is_htmx():
            return redirect(url_for(
                "measure.measure", slug=demo_job.slug, error="value"))
        m = next((m for m in demo_job.measurements if m.key == key), None)
        return render_template(
            "measure/edit.html", j=demo_job, m=m, error=ERRORS["value"],
        )
    _store().confirm_measurement(demo_job, key, corrected_value=value)
    return _stage_or_page(demo_job, "review")


@bp.post("/manual")
def manual_add(slug: str):
    demo_job = _job_or_404(slug)
    from datetime import datetime

    from webapp.viewmodels import MeasurementRef
    label = (request.form.get("label") or "").strip()
    raw = (request.form.get("value") or "").strip()
    unit = (request.form.get("unit") or "ft").strip()
    try:
        value = Decimal(raw)
        if value <= 0:
            raise InvalidOperation
    except InvalidOperation:
        if not _is_htmx():
            return redirect(url_for(
                "measure.measure", slug=demo_job.slug, error="value"))
        return render_template(
            "measure/manual.html", j=demo_job, error=ERRORS["value"],
        )
    if not label:
        if not _is_htmx():
            return redirect(url_for(
                "measure.measure", slug=demo_job.slug, error="label"))
        return render_template(
            "measure/manual.html", j=demo_job, error=ERRORS["label"],
        )
    key = f"manual.{len(demo_job.measurements) + 1}"
    demo_job.measurements = list(demo_job.measurements) + [MeasurementRef(
        key=key, label=label, value=value, unit=unit,
        source="manual:web-form", method="manual",
        captured_at=datetime(2026, 8, 30, 10, 0),
        confidence="high", verification_status="confirmed",
    )]
    return _stage_or_page(demo_job, "review")


@bp.post("/apply")
def apply(slug: str):
    """Build a work item from confirmed Wall A measurements."""
    demo_job = _job_or_404(slug)
    by_key = {m.key: m for m in demo_job.measurements if m.usable}
    length = by_key.get("wall_a.length")
    height = by_key.get("wall_a.height")
    if length is None or height is None:
        return redirect(url_for(
            "measure.measure", slug=demo_job.slug, error="wall-a"))
    _store().add_work_item(
        demo_job, "framing.wall.interior", "Wall A (scanned)",
        {"length_ft": str(length.value), "height_ft": str(height.value),
         "spacing_in": 16},
    )
    return redirect(url_for("jobs.estimate", slug=demo_job.slug))
