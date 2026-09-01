"""Job list, new job, estimate editor, lineage, revisions, proposal, steps."""
from __future__ import annotations

from flask import (
    Blueprint, abort, current_app, redirect, render_template, request, url_for,
)

from webapp.demo import DemoStore, scope_quantity
from webapp.viewmodels import ProposalBlocked, client_proposal

bp = Blueprint("jobs", __name__, url_prefix="/jobs")

BUSINESS_NAME = "Sample Trades Co. (demo)"
PROPOSAL_TERMS = (
    "Sample terms for demonstration. Proposal valid 30 days. "
    "Work scheduled on acceptance."
)


def _store() -> DemoStore:
    return current_app.extensions["demo_store"]


def _job_or_404(slug: str):
    demo_job = _store().get(slug)
    if demo_job is None:
        abort(404)
    return demo_job


@bp.get("/")
def job_list():
    store = _store()
    q = (request.args.get("q") or "").strip().lower()
    status = request.args.get("status") or ""
    jobs = list(store.jobs.values())
    if q:
        jobs = [j for j in jobs
                if q in j.name.lower() or q in (j.client or "").lower()]
    if status:
        jobs = [j for j in jobs if j.status == status]
    return render_template("jobs.html", jobs=jobs, q=q, status=status)


@bp.get("/new")
def new_job():
    return render_template("job_new.html",
                           trades=_store().assemblies_by_trade())


@bp.post("/new")
def create_job():
    store = _store()
    name = (request.form.get("name") or "").strip()
    client = (request.form.get("client") or "").strip()
    site_zip = (request.form.get("site_zip") or "").strip()
    if not name or not site_zip:
        return render_template(
            "job_new.html", trades=store.assemblies_by_trade(),
            error="Job name and ZIP are required.",
            form=request.form,
        ), 400
    demo_job = store.create_job(name, client, site_zip)
    return redirect(url_for("measure.measure", slug=demo_job.slug))


@bp.get("/<slug>")
def estimate(slug: str):
    demo_job = _job_or_404(slug)
    return render_template(
        "estimate.html", j=demo_job, scope_quantity=scope_quantity,
    )


@bp.get("/<slug>/lineage")
def lineage(slug: str):
    demo_job = _job_or_404(slug)
    return render_template("lineage.html", j=demo_job)


@bp.get("/<slug>/revisions")
def revisions(slug: str):
    demo_job = _job_or_404(slug)
    return render_template("revisions.html", j=demo_job)


@bp.get("/<slug>/proposal")
def proposal(slug: str):
    demo_job = _job_or_404(slug)
    store = _store()
    try:
        p = client_proposal(demo_job, store, BUSINESS_NAME, PROPOSAL_TERMS)
    except ProposalBlocked as blocked:
        return render_template(
            "proposal_blocked.html", j=demo_job, reasons=blocked.reasons,
        )
    return render_template("proposal.html", j=demo_job, p=p)


@bp.get("/<slug>/steps")
def steps(slug: str):
    demo_job = _job_or_404(slug)
    store = _store()
    items = []
    for item in demo_job.job.work_items:
        if not item.valid:
            continue
        assembly = store.assembly(item.assembly_id)
        if assembly:
            items.append((item, assembly))
    return render_template("steps.html", j=demo_job, items=items)
