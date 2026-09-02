"""End-user portal: my jobs, my client-safe proposal, my messages.

Object-level authorization: every job lookup is scoped to the logged-in
user's ownership; a job that exists but belongs to someone else returns 404
(no existence leak). Internal estimator objects never reach these templates;
the client-safe allowlist serializer is the only bridge.
"""
from __future__ import annotations

from flask import Blueprint, abort, current_app, g, render_template, request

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
    return render_template("portal/home.html", jobs=jobs, messages=messages)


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
                .order_by(Message.id.desc()).all())
    return render_template("portal/job.html", row=row, p=proposal,
                           messages=messages)


@bp.get("/messages")
@login_required
def messages():
    _require_end_user()
    rows = (g.db.query(Message)
            .filter_by(user_id=g.current_user.id)
            .order_by(Message.id.desc()).all())
    return render_template("portal/messages.html", messages=rows)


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
