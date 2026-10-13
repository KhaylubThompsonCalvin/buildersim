"""Field measure / scan flow (admin only; capture still SIMULATED).

Same request discipline as the frontend phase: GET renders only, mutation
is POST, HTMX gets fragments, plain browsers get full-page redirects, and
an unverified measurement never reaches the engine.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint, abort, g, redirect, render_template, request, url_for,
)

from webapp.security import admin_required

bp = Blueprint("measure", __name__, url_prefix="/jobs/<slug>/measure")

STATES = {
    "capability", "permission", "ready", "scanning", "detected",
    "review", "unsupported", "manual", "import",
}

ERRORS = {
    "wall-a": (
        "Confirm both Wall A measurements first - unverified values "
        "never feed the estimate."
    ),
    "value": "Enter the measured value as a positive number.",
    "label": "Name the measurement so the estimate can trace it.",
    "none-chosen": "Tick at least one suggested item to add it to the estimate.",
    "unit": "Wall A length and height are entered in feet (for example 12.5).",
    "exists": ("That measurement is already recorded and confirmed. Use "
               "Edit on its card below to correct it."),
}

#: Hand-entered measurements the estimate can use, with their fixed labels.
#: Anything else is kept as a traced note (key manual.N).
ESTIMATE_KEYS = {
    "wall_a.length": "Wall A - length",
    "wall_a.height": "Wall A - height",
}


def _job_or_404(slug: str):
    view = g.store.get(slug)
    if view is None:
        abort(404)
    return view


def _is_htmx() -> bool:
    return request.headers.get("HX-Request") == "true"


def _stage_or_page(view, state: str, **ctx):
    if _is_htmx():
        return render_template(f"measure/{state}.html", j=view, **ctx)
    return redirect(url_for("measure.measure", slug=view.slug, state=state))


@bp.get("/")
@admin_required
def measure(slug: str):
    view = _job_or_404(slug)
    state = request.args.get("state")
    if state not in STATES:
        state = "review" if view.measurements else "capability"
    error = ERRORS.get(request.args.get("error", ""))
    return render_template("measure.html", j=view, state=state, error=error)


@bp.get("/state/<state>")
@admin_required
def state(slug: str, state: str):
    view = _job_or_404(slug)
    if state not in STATES:
        abort(404)
    return _stage_or_page(view, state)


@bp.post("/scan")
@admin_required
def scan_complete(slug: str):
    view = _job_or_404(slug)
    g.store.simulate_scan(view)
    return _stage_or_page(view, "detected")


@bp.post("/confirm/<key>")
@admin_required
def confirm(slug: str, key: str):
    view = _job_or_404(slug)
    g.store.confirm_measurement(view, key)
    return _stage_or_page(view, "review")


@bp.get("/edit/<key>")
@admin_required
def edit(slug: str, key: str):
    view = _job_or_404(slug)
    m = next((m for m in view.measurements if m.key == key), None)
    if m is None:
        abort(404)
    if not _is_htmx():
        return redirect(url_for("measure.measure", slug=view.slug))
    return render_template("measure/edit.html", j=view, m=m)


@bp.post("/edit/<key>")
@admin_required
def correct(slug: str, key: str):
    view = _job_or_404(slug)
    raw = (request.form.get("value") or "").strip()
    try:
        value = Decimal(raw)
        if value <= 0:
            raise InvalidOperation
    except InvalidOperation:
        if not _is_htmx():
            return redirect(url_for(
                "measure.measure", slug=view.slug, error="value"))
        m = next((m for m in view.measurements if m.key == key), None)
        return render_template(
            "measure/edit.html", j=view, m=m, error=ERRORS["value"],
        )
    g.store.confirm_measurement(view, key, corrected_value=value)
    return _stage_or_page(view, "review")


@bp.post("/manual")
@admin_required
def manual_add(slug: str):
    view = _job_or_404(slug)
    label = (request.form.get("label") or "").strip()
    raw = (request.form.get("value") or "").strip()
    unit = (request.form.get("unit") or "ft").strip()
    key = (request.form.get("key") or "").strip()
    if key not in ESTIMATE_KEYS:
        key = ""
    if key:
        label = ESTIMATE_KEYS[key]
        problem = None
        if unit != "ft":
            problem = "unit"
        elif any(m.key == key and m.usable for m in view.measurements):
            problem = "exists"
        if problem:
            if not _is_htmx():
                return redirect(url_for(
                    "measure.measure", slug=view.slug, error=problem))
            return render_template(
                "measure/manual.html", j=view, error=ERRORS[problem],
            )
    try:
        value = Decimal(raw)
        if value <= 0:
            raise InvalidOperation
    except InvalidOperation:
        if not _is_htmx():
            return redirect(url_for(
                "measure.measure", slug=view.slug, error="value"))
        return render_template(
            "measure/manual.html", j=view, error=ERRORS["value"],
        )
    if not label:
        if not _is_htmx():
            return redirect(url_for(
                "measure.measure", slug=view.slug, error="label"))
        return render_template(
            "measure/manual.html", j=view, error=ERRORS["label"],
        )
    g.store.add_manual_measurement(view, label=label, value=value, unit=unit,
                                   key=key or None)
    return _stage_or_page(view, "review")


@bp.post("/import")
@admin_required
def import_measurements(slug: str):
    """Structured JSON import through the imported-measurements provider.
    Everything lands UNVERIFIED and waits for confirmation."""
    from webapp.services.measurement import MeasurementError, ingest
    view = _job_or_404(slug)
    try:
        ingest(g.db, g.store, view, provider_id="import-json",
               payload={"json": request.form.get("json", "")},
               operator=g.current_user, mode="append")
    except MeasurementError as exc:
        if not _is_htmx():
            return redirect(url_for(
                "measure.measure", slug=view.slug, state="import"))
        return render_template("measure/import.html", j=view, error=str(exc),
                               json_text=request.form.get("json", ""))
    return _stage_or_page(view, "review")


@bp.post("/suggest")
@admin_required
def add_suggested(slug: str):
    """Add the suggestions the contractor ticked. Suggestions are rebuilt
    from the confirmed measurements on the server; the form only names them,
    so no value from the browser is ever priced."""
    from webapp.services import suggest
    view = _job_or_404(slug)
    available = suggest.by_id(view, g.store)
    existing = {w.name for w in view.row.work_items}
    chosen = [available[i] for i in request.form.getlist("suggestion") if i in available]
    if not chosen:
        return redirect(url_for("measure.measure", slug=view.slug, error="none-chosen"))
    for s in chosen:
        if s.name in existing:
            continue                      # already on the estimate: never doubled
        g.store.add_work_item(view, s.assembly_id, s.name, s.inputs, sources=s.sources)
        existing.add(s.name)
    return redirect(url_for("jobs.estimate", slug=view.slug))


@bp.post("/apply")
@admin_required
def apply(slug: str):
    """Build a work item from confirmed Wall A measurements."""
    view = _job_or_404(slug)
    by_key = {m.key: m for m in view.measurements if m.usable}
    length = by_key.get("wall_a.length")
    height = by_key.get("wall_a.height")
    if length is None or height is None:
        return redirect(url_for(
            "measure.measure", slug=view.slug, error="wall-a"))
    sources = (length.source, height.source)
    if any(src.startswith("sim:") for src in sources):
        name = "Wall A (scanned)"
    elif all(src.startswith("manual:") for src in sources):
        name = "Wall A (measured by hand)"
    else:
        name = "Wall A (measured)"
    g.store.add_work_item(
        view, "framing.wall.interior", name,
        {"length_ft": str(length.value), "height_ft": str(height.value),
         "spacing_in": 16},
        sources={"length_ft": {"measurement": "wall_a.length"},
                 "height_ft": {"measurement": "wall_a.height"},
                 "spacing_in": {"default": True}},
    )
    return redirect(url_for("jobs.estimate", slug=view.slug))
