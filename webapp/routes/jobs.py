"""Job list, new job, estimate editor, lineage, revisions, reprice,
proposal preview, field steps. Internal economics: admin only."""
from __future__ import annotations

from flask import (
    Blueprint, abort, g, redirect, render_template, request, url_for,
)

from webapp.security import admin_required
from webapp.services.jobs import scope_quantity
from webapp.viewmodels import ProposalBlocked, client_proposal

bp = Blueprint("jobs", __name__, url_prefix="/jobs")


def _biz() -> dict:
    from webapp.services.settings import get_group
    return get_group(g.db, "business")



def _job_or_404(slug: str):
    view = g.store.get(slug)
    if view is None:
        abort(404)
    return view


@bp.get("/")
@admin_required
def job_list():
    q = (request.args.get("q") or "").strip().lower()
    status = request.args.get("status") or ""
    jobs = g.store.all_jobs()
    if q:
        jobs = [j for j in jobs
                if q in j.name.lower() or q in (j.client or "").lower()]
    counts = {s: sum(1 for j in jobs if j.status == s) for s in ("draft", "bid", "won", "lost", "complete")}
    total = len(jobs)
    if status:
        jobs = [j for j in jobs if j.status == status]
    from webapp.services import office_view
    tags = {j.slug: office_view.unit_tags(j, g.store) for j in jobs}
    return render_template("jobs.html", jobs=jobs, q=q, status=status, counts=counts, total=total,
                           unit_tags=tags)


@bp.get("/new")
@admin_required
def new_job():
    return render_template("job_new.html",
                           trades=g.store.assemblies_by_trade())


@bp.post("/new")
@admin_required
def create_job():
    name = (request.form.get("name") or "").strip()
    client = (request.form.get("client") or "").strip()
    site_zip = (request.form.get("site_zip") or "").strip()
    if not name or not site_zip:
        return render_template(
            "job_new.html", trades=g.store.assemblies_by_trade(),
            error="Job name and ZIP are required.",
            form=request.form,
        ), 400
    view = g.store.create_job(name, client, site_zip)
    return redirect(url_for("measure.measure", slug=view.slug))


@bp.get("/<slug>")
@admin_required
def estimate(slug: str):
    from webapp.services.progress import job_progress
    from webapp.services import changes
    view = _job_or_404(slug)
    try:
        pending = changes.diff(g.store, view)
    except changes.ChangeError:
        pending = None
    sent = {co.to_revision for co in changes.for_job(g.db, view.row.id)}
    from webapp.services import office_view
    return render_template(
        "estimate.html", j=view, scope_quantity=scope_quantity,
        units=office_view.units(view, g.store),
        progress=job_progress(g.db, g.store, view, _biz()),
        change_orders=changes.for_job(g.db, view.row.id),
        invoices=__import__("webapp.services.invoices", fromlist=["for_job"]).for_job(g.db, view.row.id),
        pending_change=pending if pending and pending["to_revision"] not in sent else None,
    )


@bp.route("/<slug>/invoices/new", methods=["GET", "POST"])
@admin_required
def invoice_new(slug: str):
    """Bill one unit: pick its rate-card work from the signed version."""
    from webapp.services import invoices
    view = _job_or_404(slug)
    taken = invoices.billed(g.db, view.row.id)
    items = [(i, invoices.rate_amount(i), taken.get(str(i.id))) for i in view.job.work_items]
    signed = invoices.signed_version(g.db, view) is not None
    if request.method == "POST":
        try:
            inv = invoices.create(g.db, g.store, view, unit=request.form.get("unit", ""),
                                  item_ids=request.form.getlist("item"), due_days=request.form.get("due_days", ""))
        except invoices.InvoiceError as exc:
            return render_template("invoice_new.html", j=view, items=items, signed=signed,
                                   error=str(exc), form=request.form), 400
        return redirect(url_for("jobs.invoice_view", slug=slug, number=inv.number))
    return render_template("invoice_new.html", j=view, items=items, signed=signed, error=None, form={})


def _invoice_or_404(view, number: int):
    from webapp.models import Invoice
    inv = g.db.query(Invoice).filter_by(job_id=view.row.id, number=number).one_or_none()
    if inv is None:
        abort(404)
    return inv


@bp.get("/<slug>/invoices/<int:number>")
@admin_required
def invoice_view(slug: str, number: int):
    from webapp.services import approvals, invoices
    view = _job_or_404(slug)
    inv = _invoice_or_404(view, number)
    return render_template("invoice.html", j=view, inv=inv, lines=invoices.lines(inv), biz=_biz(),
                           client_name=view.client, approval=approvals.latest(g.db, view.row.id),
                           proof=invoices.proof_status(g.db, view.row, inv.unit), office=True,
                           error=request.args.get("error"))


@bp.post("/<slug>/invoices/<int:number>/<action>")
@admin_required
def invoice_action(slug: str, number: int, action: str):
    from webapp.services import invoices
    view = _job_or_404(slug)
    inv = _invoice_or_404(view, number)
    try:
        if action == "paid":
            invoices.mark_paid(g.db, inv, paid_on_raw=request.form.get("paid_on", ""), note=request.form.get("note", ""))
        elif action == "void":
            invoices.void(g.db, inv)
        else:
            abort(404)
    except invoices.InvoiceError as exc:
        return redirect(url_for("jobs.invoice_view", slug=slug, number=number, error=str(exc)))
    return redirect(url_for("jobs.invoice_view", slug=slug, number=number))


def _drafter():
    from flask import current_app
    from webapp.services import request_draft
    return request_draft.drafter_for(current_app)


@bp.route("/<slug>/draft-from-request", methods=["GET", "POST"])
@admin_required
def draft_from_request(slug: str):
    """Paste a property manager's turn request; AI drafts rate-card work items to confirm."""
    from webapp.services import request_draft as rd
    from flask import current_app
    from webapp.models import JobPhoto
    from webapp.services import phone
    view = _job_or_404(slug)
    drafter = _drafter()
    job_photos = (g.db.query(JobPhoto).filter_by(job_id=view.row.id).order_by(JobPhoto.id.desc()).limit(60).all())
    ctx = dict(j=view, enabled=drafter is not None, draft=None, usage=None, error=None,
               text=request.form.get("request_text", ""), photos=job_photos, max_photos=rd.MAX_PHOTOS,
               picked=set(request.form.getlist("photo")))
    if request.method == "GET":
        return render_template("request_draft.html", **ctx)
    text = ctx["text"].strip()

    def refuse(message, code=400):
        ctx["error"] = message
        return render_template("request_draft.html", **ctx), code

    if drafter is None:
        return refuse("AI drafting is turned off (no API key is set). Add the work by hand.")
    by_id = {p.public_id: p for p in job_photos}
    picked_ids = list(dict.fromkeys(request.form.getlist("photo")))
    if len(picked_ids) > rd.MAX_PHOTOS:
        return refuse(f"Pick up to {rd.MAX_PHOTOS} photos.")
    if any(pid not in by_id for pid in picked_ids):
        return refuse("That photo is not on this job.")
    if not text and not picked_ids:
        return refuse("Paste the request, pick photos, or both.")
    if len(text) > rd.MAX_REQUEST_CHARS:
        return refuse(f"The request is too long (up to {rd.MAX_REQUEST_CHARS} characters).")
    images, units = [], set()
    for n, pid in enumerate(picked_ids, start=1):
        p = by_id[pid]
        path = phone.photo_path(current_app.config, view.row, p)
        if not path.is_file():
            return refuse("A picked photo file is missing; pick another.")
        where = f"unit {p.unit}" if p.unit else "unit not named"
        images.append((f"Photo {n}: {where}, {p.stage or 'no stage'}", path.read_bytes()))
        if p.unit:
            units.add(p.unit)
    if picked_ids and not text and not units:
        return refuse("Name the unit on the photos first (Photo proof page), or paste the request too.")
    try:
        raw, usage = drafter.draft(text, rd.catalog(g.store.packs), images=images or None)
    except rd.DraftError as exc:
        return refuse(str(exc), 502)
    allowed = units if (picked_ids and not text) else None
    ctx.update(draft=rd.validate(raw, g.store.packs, allowed_units=allowed), usage=usage)
    return render_template("request_draft.html", **ctx)


@bp.post("/<slug>/draft-from-request/confirm")
@admin_required
def draft_confirm(slug: str):
    import json
    from webapp.services import request_draft as rd
    view = _job_or_404(slug)
    try:
        raw = json.loads(request.form.get("payload", ""))
    except ValueError:
        abort(400)
    d = rd.validate(raw, g.store.packs)
    if d.dropped:                       # the form came back changed: refuse rather than guess
        abort(400)
    take = sorted({int(n) for n in request.form.getlist("take") if n.isdigit() and int(n) < len(d.items)})
    before = [i.inputs.get("unit_type") for i in d.items]
    answered = {n for n in range(len(d.questions)) if request.form.get(f"answered_{n}") == "1"}
    sized = {n for n in range(len(d.items)) if request.form.get(f"size_ok_{n}") == "1"}
    blocked = []
    open_questions = len(d.questions) - len(answered)
    if take and open_questions:         # the drafter was unsure: never add past its question
        blocked.append(f"Answer {open_questions} open question{'' if open_questions == 1 else 's'} first.")
    for n in take:                      # sizes first: an unanswered size check stops the whole confirm
        try:
            why = rd.apply_size(d.items[n], request.form.get(f"size_{n}"), n in sized)
        except rd.DraftError:
            abort(400)
        if why:
            blocked.append(why)
        elif before[n] != d.items[n].inputs.get("unit_type"):
            sized.add(n)                # picking a size answers the check
    if blocked:
        picks = [i.inputs.get("unit_type") for i in d.items]
        d = rd.validate(raw, g.store.packs)           # show the checks again, with the answers kept
        for item, pick in zip(d.items, picks):
            if pick is not None:
                item.inputs["unit_type"] = pick
        from webapp.models import JobPhoto
        photos = (g.db.query(JobPhoto).filter_by(job_id=view.row.id).order_by(JobPhoto.id.desc()).limit(60).all())
        return render_template("request_draft.html", j=view, enabled=_drafter() is not None, draft=d, usage=None,
                               error=" ".join(blocked), text="", photos=photos, max_photos=rd.MAX_PHOTOS,
                               picked=set(), taken=set(take), answered=answered, size_answers=sized), 400
    for n in take:
        item = d.items[n]
        g.store.add_work_item(view, item.assembly_id, item.name, item.inputs)
        view = g.store.get(slug)
    from webapp.models import DraftReview
    seen = rd.review(d, before, take)
    g.db.add(DraftReview(job_id=view.row.id, drafted=len(d.items), kept=len(take), removed=len(seen["removed"]),
                         sizes_changed=len(seen["sizes_changed"]), questions=len(d.questions),
                         detail_json=json.dumps(seen)))
    g.db.commit()
    return redirect(url_for("jobs.estimate", slug=slug))


@bp.route("/<slug>/walk", methods=["GET", "POST"])
@admin_required
def walk_unit(slug: str):
    """Walk a unit and talk: the recording becomes text, the contractor fixes it, then the drafter runs."""
    from flask import current_app
    from webapp.services import request_draft as rd
    from webapp.services import transcribe
    view = _job_or_404(slug)
    transcriber = transcribe.transcriber_for(current_app)
    ctx = dict(j=view, enabled=transcriber is not None, drafting=_drafter() is not None,
               unit=" ".join(request.form.get("unit", request.args.get("unit", "")).split())[:24],
               error=None, heard=None)
    if request.method == "GET":
        return render_template("walk.html", **ctx)
    if transcriber is None:
        ctx["error"] = "Voice is turned off on this server. Type the work instead."
        return render_template("walk.html", **ctx), 400
    upload = request.files.get("audio")
    if upload is None or not upload.filename:
        ctx["error"] = "No recording came through. Record again, or type the work."
        return render_template("walk.html", **ctx), 400
    try:
        heard = transcribe.transcribe_upload(transcriber, upload)
    except transcribe.TranscribeError as exc:
        ctx["error"] = str(exc)
        return render_template("walk.html", **ctx), 400
    text = transcribe.with_unit(heard.text, ctx["unit"])[:rd.MAX_REQUEST_CHARS]
    ctx.update(heard=heard, text=text, max_chars=rd.MAX_REQUEST_CHARS)
    return render_template("walk_heard.html", **ctx)


@bp.get("/<slug>/proof")
@admin_required
def proof_page(slug: str):
    """Photo proof per unit: before, after, and condition photos, as the property manager sees them."""
    from webapp.services import proof
    view = _job_or_404(slug)
    return render_template("proof.html", j=view, p=proof.for_job(g.db, view.row), stages=proof.STAGES)


@bp.post("/<slug>/proof/<photo_id>")
@admin_required
def proof_tag(slug: str, photo_id: str):
    from webapp.models import JobPhoto
    from webapp.services import proof
    view = _job_or_404(slug)
    photo = g.db.query(JobPhoto).filter_by(public_id=photo_id, job_id=view.row.id).one_or_none()
    if photo is None:
        abort(404)
    try:
        proof.tag(g.db, photo, request.form.get("unit", ""), request.form.get("stage", ""))
    except proof.ProofError as exc:
        return render_template("proof.html", j=view, p=proof.for_job(g.db, view.row),
                               stages=proof.STAGES, error=str(exc)), 400
    return redirect(url_for("jobs.proof_page", slug=slug))


@bp.route("/<slug>/change-orders/new", methods=["GET", "POST"])
@admin_required
def change_order_new(slug: str):
    """What changed since the customer signed, and a reason; sending it puts it in the customer's portal."""
    from webapp.services import changes
    view = _job_or_404(slug)
    error = None
    try:
        d = changes.diff(g.store, view)
    except changes.ChangeError as exc:
        d, error = None, str(exc)
    if request.method == "POST":
        try:
            changes.create(g.db, row=view.row, d=d, reason=request.form.get("reason", ""))
        except changes.ChangeError as exc:
            return render_template("change_order_new.html", j=view, d=d, error=str(exc),
                                   reason=request.form.get("reason", "")), 400
        return redirect(url_for("jobs.estimate", slug=slug))
    return render_template("change_order_new.html", j=view, d=d, error=error, reason="")


@bp.post("/<slug>/status")
@admin_required
def set_status(slug: str):
    view = _job_or_404(slug)
    try:
        g.store.set_status(view, (request.form.get("status") or "").strip())
    except ValueError:
        abort(400)
    return redirect(url_for("jobs.estimate", slug=slug))


@bp.get("/<slug>/lineage")
@admin_required
def lineage(slug: str):
    import json
    view = _job_or_404(slug)
    labels = {m.key: m for m in view.measurements}
    inputs = []
    for w in view.row.work_items:
        assembly = g.store.assembly(w.assembly_id)
        sources = json.loads(w.input_sources_json or "{}")
        values = json.loads(w.inputs_json)
        rows = []
        for spec in (assembly.inputs if assembly else []):
            src = sources.get(spec.key)
            m = labels.get(src["measurement"]) if src and src.get("measurement") else None
            if m is not None:
                origin = f"measurement: {m.label} ({m.method_label}, {m.verification_status})"
            elif src and src.get("derived"):
                parts = [labels[k].label if k in labels else k for k in src["derived"]["from"]]
                origin = f"computed: {' x '.join(parts)} ({src['derived']['rule']})"
            elif src and src.get("chosen"):
                origin = "chosen on the form"
            elif src and src.get("entered"):
                origin = "typed on the form"
            elif src and src.get("default") or (spec.key not in values and spec.default is not None):
                origin = "pack default"
            else:
                origin = "not recorded (added before sources were kept)"
            shown = values.get(spec.key, spec.default)
            rows.append((spec.label, shown, spec.unit or "", origin))
        inputs.append((w.name, rows))
    from webapp.services import market_index
    market = market_index.job_context(g.db, view)
    return render_template("lineage.html", j=view, inputs=inputs, market=market,
                           market_since=market_index.lineage_lookup(market))


@bp.get("/<slug>/revisions")
@admin_required
def revisions(slug: str):
    return render_template("revisions.html", j=_job_or_404(slug))


@bp.get("/<slug>/price-updates")
@admin_required
def price_updates(slug: str):
    """Compare the sealed price version with today's prices; change nothing."""
    from webapp.services import price_updates as updates
    view = _job_or_404(slug)
    return render_template("price_updates.html", j=view,
                           changes=updates.changes(g.store, view))


@bp.post("/<slug>/reprice")
@admin_required
def reprice(slug: str):
    """Explicit Reprice: preserves the prior revision, re-resolves current
    pricing over the same quantities, appends a new revision with a delta."""
    view = _job_or_404(slug)
    g.store.reprice(view)
    return redirect(url_for("jobs.revisions", slug=slug))


@bp.get("/<slug>/proposal")
@admin_required
def proposal(slug: str):
    view = _job_or_404(slug)
    try:
        p = client_proposal(view, g.store, _biz()["name"], _biz()["proposal_terms"])
    except ProposalBlocked as blocked:
        return render_template(
            "proposal_blocked.html", j=view, reasons=blocked.reasons,
        )
    return render_template("proposal.html", j=view, p=p)


@bp.get("/<slug>/actuals")
@admin_required
def actuals(slug: str):
    from webapp.models import Actual
    from webapp.services.comparison import compare
    view = _job_or_404(slug)
    rows = (g.db.query(Actual).filter_by(job_id=view.row.id)
            .order_by(Actual.id.desc()).all())
    comparison = compare(g.db, view)
    return render_template(
        "actuals.html", j=view, rows=rows, comparison=comparison,
        error=request.args.get("error"))


@bp.post("/<slug>/actuals")
@admin_required
def record_actual(slug: str):
    from decimal import Decimal, InvalidOperation
    view = _job_or_404(slug)
    kind = request.form.get("kind", "")
    raw = (request.form.get("value") or "").strip()
    try:
        value = Decimal(raw)
        if value <= 0:
            raise InvalidOperation
    except InvalidOperation:
        return redirect(url_for("jobs.actuals", slug=slug,
                                error="Enter a positive decimal value."))
    try:
        g.store.record_actual(
            view, kind=kind, value=value,
            unit=(request.form.get("unit") or "").strip() or
                 {"labor_hours": "hr", "material_cost": "$"}.get(kind, "ea"),
            soc_code=(request.form.get("soc_code") or "").strip() or None,
            sku=(request.form.get("sku") or "").strip().upper() or None,
            note=(request.form.get("note") or "").strip() or None,
            recorded_by=g.current_user)
    except ValueError as exc:
        return redirect(url_for("jobs.actuals", slug=slug, error=str(exc)))
    return redirect(url_for("jobs.actuals", slug=slug))


@bp.get("/<slug>/job-sheet")
@admin_required
def job_sheet(slug: str):
    """One printable page per job for a crew that works from paper: scope, the measurements
    each item was priced from, field steps as tick boxes, and the pick list. No prices."""
    import json

    from webapp.services import crew as crew_service
    import csv
    import pathlib

    from webapp.models import PriceBookEntry
    view = _job_or_404(slug)
    work = {w["uuid"]: w for w in crew_service.work_view(g.db, g.store, view.row)}
    # A crew reads names and units, not codes: the contractor's price book first, then the template.
    names: dict[str, tuple[str, str]] = {}
    template = pathlib.Path(__file__).resolve().parents[2] / "data" / "price_book.template.csv"
    if template.exists():
        with template.open(encoding="utf-8", newline="") as fh:
            names.update({r["sku"]: (r["item"], r["unit"]) for r in csv.DictReader(fh)})
    names.update({e.sku: (e.item, e.unit) for e in g.db.query(PriceBookEntry).all()})

    def readable(pick):
        item, unit = names.get(pick.sku, (pick.description, pick.unit))
        desc = item if (not pick.description or pick.description == pick.sku) else pick.description
        return {"description": desc, "qty": pick.qty, "unit": pick.unit if pick.unit not in (None, "", "?") else unit}

    rows = []
    for row in sorted(view.row.work_items, key=lambda r: r.position):
        assembly = g.store.assembly(row.assembly_id)
        given = json.loads(row.inputs_json or "{}")
        suffix = {"_ft": "ft", "_in": "in", "_sf": "sf", "_lf": "lf", "_cy": "cy"}
        measurements = [(spec.label, given[spec.key],
                         spec.unit or next((u for k, u in suffix.items() if spec.key.endswith(k)), ""))
                        for spec in (assembly.inputs if assembly else [])
                        if spec.key in given and not spec.key.startswith("crew_hours")]   # estimating inputs, not site facts
        w = work.get(row.item_uuid, {"steps": [], "picks": []})
        def nonzero(v) -> bool:
            try:
                return float(v) != 0
            except (TypeError, ValueError):
                return True
        rate = getattr(assembly, "pricing", "cost") == "rate"
        if rate:   # a rate-card item lists services; counts of zero are not work
            measurements = [m for m in measurements if nonzero(m[1])]
        rows.append({"name": row.name, "assembly": assembly, "measurements": measurements, "rate": rate,
                     "steps": w["steps"], "picks": [readable(p) for p in w["picks"] if nonzero(p.qty)]})
    return render_template("job_sheet.html", j=view, rows=rows, sealed=bool(view.revisions),
                           biz=_biz())


@bp.get("/<slug>/steps")
@admin_required
def steps(slug: str):
    view = _job_or_404(slug)
    items = []
    for item in view.job.work_items:
        if not item.valid:
            continue
        assembly = g.store.assembly(item.assembly_id)
        if assembly:
            items.append((item, assembly))
    return render_template("steps.html", j=view, items=items)
