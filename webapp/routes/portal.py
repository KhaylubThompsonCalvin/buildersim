"""End-user portal: my jobs, my client-safe proposal, my messages.

Object-level authorization: every job lookup is scoped to the logged-in
user's ownership; a job that exists but belongs to someone else returns 404
(no existence leak). Internal estimator objects never reach these templates;
the client-safe allowlist serializer is the only bridge.
"""
from __future__ import annotations

from flask import (
    Blueprint, abort, current_app, g, redirect, render_template, request,
    url_for,
)

from webapp import security
from webapp.models import Job, Message
from webapp.security import login_required
from webapp.services import users as user_service
from webapp.viewmodels import ProposalBlocked, client_proposal

bp = Blueprint("portal", __name__, url_prefix="/portal")


def _biz() -> dict:
    from webapp.services.settings import get_group
    return get_group(g.db, "business")



def _require_end_user():
    if g.current_user.role != "end_user":
        abort(403)


def _own_job_or_404(slug: str) -> Job:
    row = g.db.query(Job).filter_by(public_id=slug).one_or_none()
    if row is None or row.owner_user_id != g.current_user.id:
        abort(404)
    return row


@bp.get("/")
@login_required
def home():
    _require_end_user()
    jobs = (g.db.query(Job)
            .filter_by(owner_user_id=g.current_user.id)
            .order_by(Job.id).all())
    messages = (g.db.query(Message)
                .filter_by(user_id=g.current_user.id)
                .order_by(Message.id.desc()).limit(10).all())
    needs, open_invoices, states = _what_needs_you(jobs)
    return render_template("portal/home.html", jobs=jobs, messages=messages,
                           needs=needs, open_invoices=open_invoices, states=states,
                           slugs={j.id: j.public_id for j in jobs})


def _what_needs_you(jobs):
    """Read-only summary for the portal home (PortalHome board, 2026-10-20): what waits on the
    customer first (a proposal to sign, a change order to answer), their unpaid invoices, and one
    plain state line per job. Uses the same proposal and approval reads as the job page; changes
    nothing."""
    from webapp.services import approvals, changes, invoices
    needs, open_invoices, states = [], [], {}
    for row in jobs:
        view = g.store.view(row)
        try:
            proposal = client_proposal(view, g.store, _biz()["name"], _biz()["proposal_terms"])
        except ProposalBlocked:
            proposal = None
        approval = approvals.latest(g.db, row.id)
        signed = approval is not None and approval.revision_number == view.revision_number
        waiting = [co for co in changes.for_job(g.db, row.id) if co.status == "sent"]
        for co in waiting:
            needs.append({"kind": "change", "row": row, "co": co})
        if proposal is not None and not signed and not waiting:
            needs.append({"kind": "proposal", "row": row, "p": proposal,
                          "earlier": approval is not None})
        unpaid = [i for i in invoices.for_job(g.db, row.id) if i.status == "sent"]
        open_invoices.extend((row, i) for i in unpaid)
        if waiting or (proposal is not None and not signed):
            states[row.id] = "Waiting on you"
        elif proposal is None:
            states[row.id] = "Proposal being prepared"
        elif unpaid:
            states[row.id] = f"{len(unpaid)} invoice{'s' if len(unpaid) != 1 else ''} to pay"
        else:
            states[row.id] = "Signed, nothing open"
    return needs, open_invoices, states


@bp.get("/jobs/<slug>")
@login_required
def job(slug: str):
    _require_end_user()
    row = _own_job_or_404(slug)
    view = g.store.view(row)
    try:
        proposal = client_proposal(view, g.store, _biz()["name"], _biz()["proposal_terms"])
    except ProposalBlocked:
        proposal = None
    messages = (g.db.query(Message)
                .filter_by(user_id=g.current_user.id, job_id=row.id)
                .order_by(Message.id).all())
    from webapp.services import approvals, invoices, proof
    return render_template("portal/job.html", row=row, p=proposal,
                           invoices=[i for i in invoices.for_job(g.db, row.id) if i.status != "void"],
                           proof=proof.for_job(g.db, row, staged_only=True), stages=proof.STAGES,
                           messages=messages,
                           approval=approvals.latest(g.db, row.id),
                           current_version=view.revision_number,
                           change_orders=_change_orders(row))


@bp.get("/jobs/<slug>/photos/<photo_id>")
@login_required
def proof_photo(slug: str, photo_id: str):
    """A proof photo of the client's own job; photos without a stage stay internal."""
    from flask import current_app, send_file
    from webapp.models import JobPhoto
    from webapp.services import phone
    _require_end_user()
    row = _own_job_or_404(slug)
    photo = g.db.query(JobPhoto).filter_by(public_id=photo_id, job_id=row.id).one_or_none()
    if photo is None or not photo.stage:
        abort(404)
    path = phone.photo_path(current_app.config, row, photo)
    if not path.is_file():
        abort(404)
    return send_file(path, mimetype="image/jpeg", max_age=0)


@bp.get("/jobs/<slug>/invoices/<int:number>")
@login_required
def invoice(slug: str, number: int):
    from webapp.models import Invoice
    from webapp.services import approvals, invoices
    _require_end_user()
    row = _own_job_or_404(slug)
    inv = g.db.query(Invoice).filter_by(job_id=row.id, number=number).one_or_none()
    if inv is None or inv.status == "void":
        abort(404)
    # The customer's own invoice page (PortalInvoice board, 2026-10-20); the office keeps invoice.html.
    from webapp.services import proof as proof_service
    return render_template("portal/invoice.html", row=row, j=g.store.view(row), inv=inv, lines=invoices.lines(inv),
                           biz=_biz(), client_name=g.store.view(row).client,
                           approval=approvals.latest(g.db, row.id),
                           proof=invoices.proof_status(g.db, row, inv.unit), stages=proof_service.STAGES)


def _change_orders(row):
    from webapp.services import changes
    return [(co, changes.lines(co)) for co in changes.for_job(g.db, row.id)]


def _change_order_or_404(row, number: int):
    from webapp.models import ChangeOrder
    co = g.db.query(ChangeOrder).filter_by(job_id=row.id, number=number).one_or_none()
    if co is None:
        abort(404)
    return co


@bp.post("/jobs/<slug>/change-orders/<int:number>/approve")
@login_required
def change_order_approve(slug: str, number: int):
    """The customer signs a change order; that also approves the version it names.
    Ownership first (404); the version and total come from the server."""
    from webapp.services import approvals, changes
    _require_end_user()
    row = _own_job_or_404(slug)
    co = _change_order_or_404(row, number)
    view = g.store.view(row)
    try:
        proposal = client_proposal(view, g.store, _biz()["name"], _biz()["proposal_terms"])
    except ProposalBlocked:
        abort(409)
    try:
        changes.approve(g.db, co=co, row=row, current_revision=view.revision_number, total=proposal.total,
                        user=g.current_user, signer_name=request.form.get("signer_name", ""),
                        agreed=request.form.get("agree") == "yes")
    except (changes.ChangeError, approvals.ApprovalError) as exc:
        messages = (g.db.query(Message).filter_by(user_id=g.current_user.id, job_id=row.id).order_by(Message.id).all())
        return render_template("portal/job.html", row=row, p=proposal, messages=messages,
                               approval=approvals.latest(g.db, row.id), current_version=view.revision_number,
                               change_orders=_change_orders(row), change_error=str(exc),
                               change_error_number=number), 400
    user_service.send_customer_message(g.db, user=g.current_user, job=row,
                                       body=f"I signed change order {co.number} ({co.delta}).")
    return redirect(url_for("portal.job", slug=slug))


@bp.post("/jobs/<slug>/change-orders/<int:number>/decline")
@login_required
def change_order_decline(slug: str, number: int):
    from webapp.services import changes
    _require_end_user()
    row = _own_job_or_404(slug)
    co = _change_order_or_404(row, number)
    try:
        changes.decline(g.db, co=co, user=g.current_user)
    except changes.ChangeError:
        abort(409)
    user_service.send_customer_message(g.db, user=g.current_user, job=row,
                                       body=f"I declined change order {co.number}.")
    return redirect(url_for("portal.job", slug=slug))


@bp.post("/jobs/<slug>/approve")
@login_required
def approve(slug: str):
    """The customer approves the proposal they are looking at. Ownership is
    enforced first (404); the version and total come from the server, never
    from the form."""
    from webapp.services import approvals
    _require_end_user()
    row = _own_job_or_404(slug)
    view = g.store.view(row)
    try:
        proposal = client_proposal(view, g.store, _biz()["name"], _biz()["proposal_terms"])
    except ProposalBlocked:
        abort(409)
    try:
        approvals.approve(g.db, row=row, revision_number=view.revision_number,
                          total=proposal.total, user=g.current_user,
                          signer_name=request.form.get("signer_name", ""),
                          agreed=request.form.get("agree") == "yes")
    except approvals.ApprovalError as exc:
        messages = (g.db.query(Message)
                    .filter_by(user_id=g.current_user.id, job_id=row.id)
                    .order_by(Message.id).all())
        return render_template("portal/job.html", row=row, p=proposal,
                               messages=messages, approval=None,
                               current_version=view.revision_number,
                               approval_error=str(exc)), 400
    user_service.send_customer_message(
        g.db, user=g.current_user, job=row,
        body=f"I approved proposal {proposal.proposal_number} ({proposal.total}).")
    return redirect(url_for("portal.job", slug=slug))


def _message_rows():
    return (g.db.query(Message)
            .filter_by(user_id=g.current_user.id)
            .order_by(Message.id).all())


@bp.get("/messages")
@login_required
def messages():
    _require_end_user()
    return render_template("portal/messages.html", messages=_message_rows())


@bp.post("/messages")
@login_required
def messages_send():
    """General customer-to-contractor message. Sender attribution comes
    exclusively from the session; no id in the form is ever read."""
    _require_end_user()
    try:
        user_service.send_customer_message(
            g.db, user=g.current_user, body=request.form.get("body", ""))
    except user_service.UserError as exc:
        return render_template("portal/messages.html",
                               messages=_message_rows(),
                               error=str(exc)), 400
    return redirect(url_for("portal.messages"))


@bp.post("/jobs/<slug>/messages")
@login_required
def job_message_send(slug: str):
    """Job-scoped reply: ownership of the job is enforced with 404
    semantics before anything else happens."""
    _require_end_user()
    row = _own_job_or_404(slug)
    try:
        user_service.send_customer_message(
            g.db, user=g.current_user, body=request.form.get("body", ""),
            job=row)
    except user_service.UserError as exc:
        view = g.store.view(row)
        try:
            proposal = client_proposal(view, g.store, _biz()["name"],
                                       _biz()["proposal_terms"])
        except ProposalBlocked:
            proposal = None
        rows = (g.db.query(Message)
                .filter_by(user_id=g.current_user.id, job_id=row.id)
                .order_by(Message.id).all())
        return render_template("portal/job.html", row=row, p=proposal,
                               messages=rows, message_error=str(exc)), 400
    return redirect(url_for("portal.job", slug=slug))


# --- account area (self-service, always and only the logged-in user) ---------

@bp.get("/account")
@login_required
def account():
    _require_end_user()
    return render_template("portal/account.html")


@bp.get("/account/privacy")
@login_required
def account_privacy():
    _require_end_user()
    return render_template("portal/account_privacy.html")


@bp.post("/account/delete")
@login_required
def account_delete():
    """Deletes ONLY g.current_user: no id, email, or target is ever read
    from the form, so another account cannot be named, forged, or
    reached. Requires the current password and an explicit confirmation."""
    _require_end_user()
    try:
        user_service.delete_own_account(
            g.db, current_app.extensions["email_provider"],
            user=g.current_user,
            password=request.form.get("password", ""),
            confirmed=request.form.get("confirm_delete") == "yes")
    except user_service.UserError as exc:
        return render_template("portal/account_privacy.html",
                               error=str(exc)), 400
    security.logout_user()
    return render_template("auth/account_deleted.html")
