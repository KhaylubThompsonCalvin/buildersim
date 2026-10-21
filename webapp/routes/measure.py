"""Field measure / scan flow (admin only; capture still SIMULATED).

Same request discipline as the frontend phase: GET renders only, mutation
is POST, HTMX gets fragments, plain browsers get full-page redirects, and
an unverified measurement never reaches the engine.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint, abort, current_app, g, redirect, render_template, request,
    send_file, url_for,
)

from webapp.security import admin_required
from webapp.db import to_local

bp = Blueprint("measure", __name__, url_prefix="/jobs/<slug>/measure")

STATES = {
    "capability", "permission", "ready", "scanning", "detected",
    "review", "unsupported", "manual", "import",
}

#: The simulated room scan's stages. They exist only in demo mode (the local
#: practice copy); a real workspace never shows a scan it cannot do.
SCAN_STATES = {"permission", "ready", "scanning", "detected", "unsupported"}


def _states() -> set[str]:
    return STATES if current_app.config.get("DEMO_MODE") else STATES - SCAN_STATES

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
    if state not in _states():
        state = "review" if view.measurements else "capability"
    error = ERRORS.get(request.args.get("error", ""))
    return render_template("measure.html", j=view, state=state, error=error,
                           **_phone_context(view))


def _phone_context(view, new_link=None) -> dict:
    from webapp.services import phone
    from webapp.services import accuracy
    return {"photo_accuracy": accuracy.summary(g.db), "phone_links": phone.active_links(g.db, view.row),
            "job_photos": phone.photos(g.db, view.row), "new_link": new_link}


@bp.post("/phone-link")
@admin_required
def phone_link(slug: str):
    """Make a phone capture link and show it ONCE (QR code and text).
    Rendered on the POST response on purpose: the secret is never put in a
    redirect URL, a log line, or the database."""
    import segno
    from markupsafe import Markup
    from webapp.services import phone
    view = _job_or_404(slug)
    link, token = phone.create_link(g.db, view.row, g.current_user)
    base = (current_app.config.get("BASE_URL") or request.host_url).rstrip("/")
    url = base + url_for("phone.capture", token=token)
    qr = segno.make(url, error="m").svg_inline(scale=4, dark="#22303A", light="#FFFFFF")
    host = request.host.split(":")[0]
    new_link = {"url": url, "qr": Markup(qr),
                "expires": to_local(link.expires_at).strftime("%b %d, %I:%M %p"),
                "local_only": not current_app.config.get("BASE_URL")
                and host in ("127.0.0.1", "localhost")}
    state = "review" if view.measurements else "capability"
    response = current_app.make_response(render_template(
        "measure.html", j=view, state=state, error=None,
        **_phone_context(view, new_link)))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.post("/phone-link/<link_id>/revoke")
@admin_required
def phone_link_revoke(slug: str, link_id: str):
    from webapp.models import PhoneLink
    from webapp.services import phone
    view = _job_or_404(slug)
    link = g.db.query(PhoneLink).filter_by(public_id=link_id, job_id=view.row.id).one_or_none()
    if link is None:
        abort(404)
    phone.revoke(g.db, link)
    return redirect(url_for("measure.measure", slug=view.slug) + "#phone")


@bp.get("/board.png")
@admin_required
def board(slug: str):
    """The printable measuring board (US letter, 300 dpi): print at 100 percent."""
    import io
    from webapp.services import marker_measure as mm
    _job_or_404(slug)
    return send_file(io.BytesIO(mm.printable_board_png(dpi=300)), mimetype="image/png",
                     download_name="manors-bid-measuring-board.png", max_age=0)


@bp.get("/photo/<photo_id>")
@admin_required
def photo(slug: str, photo_id: str):
    from webapp.models import JobPhoto
    from webapp.services import phone
    view = _job_or_404(slug)
    row = g.db.query(JobPhoto).filter_by(public_id=photo_id, job_id=view.row.id).one_or_none()
    if row is None:
        abort(404)
    path = phone.photo_path(current_app.config, view.row, row)
    if not path.is_file():
        abort(404)
    return send_file(path, mimetype="image/jpeg", max_age=0)


@bp.get("/state/<state>")
@admin_required
def state(slug: str, state: str):
    view = _job_or_404(slug)
    if state not in _states():
        abort(404)
    return _stage_or_page(view, state)


@bp.post("/scan")
@admin_required
def scan_complete(slug: str):
    view = _job_or_404(slug)
    if not current_app.config.get("DEMO_MODE"):
        abort(404)  # the simulated scan is a demo-mode preview only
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
    if request.form.get("tape_checked") == "yes":
        from webapp.services import accuracy
        m = next((m for m in view.row.measurements if m.key == key), None)
        if m is not None:
            accuracy.record(g.db, view.row, m, value)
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
