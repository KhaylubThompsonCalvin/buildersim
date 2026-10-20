"""Add work to a job: any assembly from the packs, its inputs typed or taken
from confirmed measurements (R1, R2; 2026-10-12). Pricing runs through the
store's normal add-and-reprice path; this module never computes a price."""
from __future__ import annotations

import uuid
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from webapp.security import admin_required
from webapp.services.measurement import ALLOWED_UNITS

bp = Blueprint("items", __name__, url_prefix="/jobs/<slug>/work")


def _job_or_404(slug: str):
    view = g.store.get(slug)
    if view is None:
        abort(404)
    return view


def _usable_by_unit(view) -> dict[str, list]:
    by_unit: dict[str, list] = {}
    for m in view.measurements:
        if m.usable:
            by_unit.setdefault(m.unit, []).append(m)
    return by_unit


@bp.get("/new")
@admin_required
def choose(slug: str):
    """Pick the work: optional search (?q=, matched against the name, trade,
    and inputs) and the assemblies used most recently across all jobs."""
    from webapp.models import WorkItemRow
    q = (request.args.get("q") or "").strip().lower()
    trades = g.store.assemblies_by_trade()
    if q:
        trades = {t: [a for a in group
                      if q in f"{a.name} {a.trade} {a.id} {' '.join(i.label for i in a.inputs)}".lower()]
                  for t, group in trades.items()}
        trades = {t: group for t, group in trades.items() if group}
    recent: list = []
    for (assembly_id,) in (g.db.query(WorkItemRow.assembly_id)
                           .order_by(WorkItemRow.id.desc()).limit(50)):
        a = g.store.assembly(assembly_id)
        if a is not None and a not in recent:
            recent.append(a)
        if len(recent) == 4:
            break
    return render_template("work_choose.html", j=_job_or_404(slug),
                           trades=trades, q=q, recent=[] if q else recent)


def _form(view, assembly, error=None, form=None, status=200):
    return render_template(
        "work_form.html", j=view, a=assembly, error=error, form=form or {},
        measurements=_usable_by_unit(view)), status


@bp.get("/new/<assembly_id>")
@admin_required
def form(slug: str, assembly_id: str):
    view = _job_or_404(slug)
    assembly = g.store.assembly(assembly_id)
    if assembly is None:
        abort(404)
    return _form(view, assembly)


@bp.post("/new/<assembly_id>")
@admin_required
def add(slug: str, assembly_id: str):
    view = _job_or_404(slug)
    assembly = g.store.assembly(assembly_id)
    if assembly is None:
        abort(404)
    name = (request.form.get("name") or "").strip() or assembly.name
    usable = {m.key: m for m in view.measurements if m.usable}
    values: dict = {}
    sources: dict = {}
    to_record: list = []
    for spec in assembly.inputs:
        if spec.type == "choice":
            raw = (request.form.get(spec.key) or "").strip()
            allowed = [str(c) for c in (spec.choices or [])]
            if raw not in allowed:
                return _form(view, assembly, f"Choose a value for {spec.label}.", request.form, 400)
            values[spec.key] = raw
            sources[spec.key] = {"chosen": True}
            continue
        picked = (request.form.get(f"{spec.key}__measurement") or "").strip()
        if picked:
            m = usable.get(picked)
            if m is None or m.unit != spec.unit:
                return _form(view, assembly,
                             f"That measurement cannot be used for {spec.label} "
                             f"(it must be confirmed and in {spec.unit}).", request.form, 400)
            values[spec.key] = str(m.value)
            sources[spec.key] = {"measurement": m.key}
            continue
        raw = (request.form.get(spec.key) or "").strip()
        if raw == "":
            if spec.default is None:
                return _form(view, assembly, f"Enter {spec.label}"
                             + (f" ({spec.unit})" if spec.unit else "") + ".", request.form, 400)
            sources[spec.key] = {"default": True}
            continue
        try:
            value = Decimal(raw)
        except InvalidOperation:
            return _form(view, assembly, f"{spec.label} must be a number.", request.form, 400)
        if spec.min is not None and value < spec.min:
            return _form(view, assembly, f"{spec.label} cannot be below {spec.min}.", request.form, 400)
        values[spec.key] = str(value)
        if spec.unit in ALLOWED_UNITS and value > 0:
            # typed on site: saved as a confirmed hand measurement so the
            # sources page shows who entered it and when
            key = f"work.{uuid.uuid4().hex[:8]}.{spec.key}"
            to_record.append((key, f"{name} - {spec.label}", value, spec.unit))
            sources[spec.key] = {"measurement": key}
        else:
            sources[spec.key] = {"entered": True}
    for key, label, value, unit in to_record:
        g.store.add_manual_measurement(view, label=label, value=value, unit=unit,
                                       key=key, operator=g.current_user)
    g.store.add_work_item(view, assembly.id, name, values, sources=sources)
    return redirect(url_for("jobs.estimate", slug=slug))
