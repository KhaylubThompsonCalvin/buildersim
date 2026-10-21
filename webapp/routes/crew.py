"""The crew's phone view (no login; see services/crew.py) and the office's
crew-link and problem controls.

Every crew request resolves the token first; a bad link shows the same
closed page and changes nothing. A job screen opens only for a job the
member is scheduled on. CSRF applies as everywhere else.
"""
from __future__ import annotations

from flask import (
    Blueprint, abort, current_app, g, redirect, render_template, request,
    url_for,
)

from webapp.models import CrewMember, JobIssue
from webapp.security import admin_required
from webapp.services import crew as crew_service
from webapp.services import phone as phone_service
from webapp.db import to_local

bp = Blueprint("crew", __name__)


def _closed():
    return render_template("phone/closed.html"), 404


def _member(token: str):
    link, member = crew_service.resolve(g.db, token)
    return link, member


# --- the crew's phone ------------------------------------------------------------

@bp.get("/crew/<token>")
def day(token: str):
    link, member = _member(token)
    if link is None:
        return _closed()
    blocks = crew_service.my_blocks(g.db, member)
    running = {e.job_id for e in g.db.query(crew_service.TimeEntry)
               .filter_by(crew_member_id=member.id, ended_at=None).all()}
    return render_template("crew/day.html", token=token, member=member,
                           blocks=blocks, running=running, clock=crew_service.clock,
                           today=crew_service.local_date(crew_service.utcnow()))


@bp.get("/crew/<token>/job/<job_id>")
def job(token: str, job_id: str):
    link, member = _member(token)
    if link is None:
        return _closed()
    row = crew_service.job_for(g.db, member, job_id)
    if row is None:
        abort(404)
    return render_template(
        "crew/job.html", token=token, member=member, job=row,
        work=crew_service.work_view(g.db, g.store, row), plural=crew_service.plural,
        timer=crew_service.running(g.db, member, row),
        issues=crew_service.open_issues(g.db, row),
        sent=request.args.get("sent", ""), error=request.args.get("error", ""))


def _job_action(token: str, job_id: str):
    link, member = _member(token)
    if link is None:
        return None, None, None
    row = crew_service.job_for(g.db, member, job_id)
    if row is None:
        abort(404)
    return link, member, row


def _back(token, job_id, **kw):
    return redirect(url_for("crew.job", token=token, job_id=job_id, **kw))


@bp.post("/crew/<token>/job/<job_id>/step")
def step(token: str, job_id: str):
    link, member, row = _job_action(token, job_id)
    if link is None:
        return _closed()
    try:
        crew_service.toggle_step(g.db, member, row, request.form.get("item", ""),
                                 int(request.form.get("index", "-1")))
    except (crew_service.CrewError, ValueError) as exc:
        return _back(token, job_id, error=str(exc))
    return redirect(url_for("crew.job", token=token, job_id=job_id) + "#steps")


@bp.post("/crew/<token>/job/<job_id>/start")
def start(token: str, job_id: str):
    link, member, row = _job_action(token, job_id)
    if link is None:
        return _closed()
    try:
        crew_service.start(g.db, member, row)
    except crew_service.CrewError as exc:
        return _back(token, job_id, error=str(exc))
    return _back(token, job_id, sent="Timer started")


@bp.post("/crew/<token>/job/<job_id>/finish")
def finish(token: str, job_id: str):
    link, member, row = _job_action(token, job_id)
    if link is None:
        return _closed()
    try:
        entry = crew_service.finish(g.db, g.store, member, row)
    except crew_service.CrewError as exc:
        return _back(token, job_id, error=str(exc))
    return _back(token, job_id, sent=f"Finished: {entry.hours} hours recorded")


@bp.post("/crew/<token>/job/<job_id>/photo")
def photo(token: str, job_id: str):
    link, member, row = _job_action(token, job_id)
    if link is None:
        return _closed()
    upload = request.files.get("photo")
    data = upload.read() if upload else b""
    caption = (request.form.get("caption") or "").strip()
    note = (request.form.get("issue") or "").strip()
    try:
        saved = None
        if data:
            saved = phone_service.save_photo(
                g.db, current_app.config, None, row, data,
                caption or f"From {member.name}", crew_link=link,
                unit=request.form.get("unit", ""), stage=request.form.get("stage", ""))
        if request.form.get("kind") == "issue":
            crew_service.report_issue(g.db, member, row, note, saved)
        elif saved is None:
            raise phone_service.PhoneLinkError("No photo arrived. Take the photo again.")
    except (phone_service.PhoneLinkError, crew_service.CrewError) as exc:
        if request.headers.get("Accept") == "application/json":
            return {"ok": False, "error": str(exc)}, 400
        return _back(token, job_id, error=str(exc))
    sent = "Problem sent to the office" if request.form.get("kind") == "issue" else "Photo"
    if request.headers.get("Accept") == "application/json":
        return {"ok": True, "sent": sent}
    return _back(token, job_id, sent=sent)


# --- the office ------------------------------------------------------------------

@bp.post("/admin/crews/<public_id>/link")
@admin_required
def make_link(public_id: str):
    """Show a crew member's day link ONCE (QR and text), on the POST response."""
    import segno
    from markupsafe import Markup
    member = g.db.query(CrewMember).filter_by(public_id=public_id).one_or_none()
    if member is None:
        abort(404)
    link, token = crew_service.create_link(g.db, member, g.current_user)
    base = (current_app.config.get("BASE_URL") or request.host_url).rstrip("/")
    url = base + url_for("crew.day", token=token)
    host = request.host.split(":")[0]
    new_link = {"member": member, "url": url,
                "qr": Markup(segno.make(url, error="m").svg_inline(scale=4, dark="#22303A")),
                "expires": to_local(link.expires_at).strftime("%b %d, %Y"),
                "local_only": not current_app.config.get("BASE_URL")
                and host in ("127.0.0.1", "localhost")}
    from webapp.routes.schedule import crews_context
    response = current_app.make_response(render_template(
        "admin/crews.html", new_link=new_link, **crews_context()))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.post("/admin/crew-links/<link_id>/revoke")
@admin_required
def revoke_link(link_id: str):
    link = g.db.query(crew_service.CrewLink).filter_by(public_id=link_id).one_or_none()
    if link is None:
        abort(404)
    crew_service.revoke(g.db, link)
    return redirect(url_for("schedule.crews"))


@bp.post("/jobs/<slug>/issues/<issue_id>/resolve")
@admin_required
def resolve_issue(slug: str, issue_id: str):
    view = g.store.get(slug)
    if view is None:
        abort(404)
    issue = g.db.query(JobIssue).filter_by(public_id=issue_id, job_id=view.row.id).one_or_none()
    if issue is None:
        abort(404)
    crew_service.resolve_issue(g.db, issue)
    return redirect(url_for("jobs.estimate", slug=slug) + "#crew")
