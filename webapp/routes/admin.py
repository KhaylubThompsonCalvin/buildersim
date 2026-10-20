"""Admin area: users, invitations, communications, database inspection.

Everything here is admin_required. The database surface is read-only by
construction: no arbitrary SQL console, no destructive commands; domain
changes happen through the application's own services.
"""
from __future__ import annotations

import pathlib

from flask import (
    Blueprint, abort, current_app, g, redirect, render_template, request,
    url_for,
)
from sqlalchemy import inspect, text

from webapp import migrate as migrate_mod
from webapp.db import utcnow
from webapp.models import EmailEvent, Job, Message, User
from webapp.security import admin_required
from webapp.services import users as user_service

bp = Blueprint("admin", __name__, url_prefix="/admin")

TABLE_DOCS = {
    "users": "Accounts: admins and end users. Argon2id hashes only.",
    "auth_tokens": "One-time token digests (invite/verify/reset). Never raw.",
    "messages": "Admin-originated application messages (audit record).",
    "email_events": "Outbound email attempts with honest provider outcomes.",
    "jobs": "Jobs, with optional end-user (customer) ownership.",
    "job_settings": "Current working estimating settings per job.",
    "measurements": "Measured dimensions with full provenance.",
    "work_items": "Working scope rows (assembly + inputs).",
    "bid_revisions": "Immutable priced snapshots. Append-only.",
    "price_book": "Material price book with source and confidence.",
    "price_book_history": "Append-only lineage of price book changes.",
    "capture_sessions": "Measurement provider interactions with provenance.",
    "price_cache": "Provider response cache.",
    "actuals": "Field actuals boundary (append-only, future analytics).",
    "device_credentials": "Capture-client bearer credentials (digests only).",
    "crew_members": "The people you schedule.",
    "schedule_blocks": "Planned work blocks; actual timestamps separate.",
    "schedule_assignments": "Which crew members a block is assigned to.",
    "app_settings": "Application-level settings.",
    "alembic_version": "Alembic migration bookkeeping.",
}

#: Tables safe to browse read-only in the admin UI (no secret material).
BROWSABLE = ("users", "jobs", "bid_revisions", "measurements",
             "messages", "email_events", "price_book",
             "price_book_history", "capture_sessions", "actuals")
HIDDEN_COLUMNS = {"password_hash", "token_hash", "snapshot_json", "body"}


def _provider():
    return current_app.extensions["email_provider"]


def _base_url() -> str:
    return request.url_root.rstrip("/")


@bp.get("/")
@admin_required
def home():
    counts = {
        "users": g.db.query(User).count(),
        "jobs": g.db.query(Job).count(),
        "messages": g.db.query(Message).count(),
        "emails": g.db.query(EmailEvent).count(),
    }
    return render_template("admin/home.html", counts=counts)


# --- users & invitations -----------------------------------------------------

@bp.get("/users")
@admin_required
def users():
    rows = g.db.query(User).order_by(User.id).all()
    # Customers board (field-ledger redesign): each manager with the jobs assigned to them, and the
    # customer names on jobs nobody has portal access to yet. Read-only grouping of stored rows.
    jobs = g.db.query(Job).order_by(Job.name).all()
    by_owner: dict[int, list] = {}
    unassigned: dict[str, list] = {}
    for job in jobs:
        if job.owner_user_id is not None:
            by_owner.setdefault(job.owner_user_id, []).append(job)
        elif (job.client_name or "").strip():
            unassigned.setdefault(job.client_name.strip(), []).append(job)
    return render_template("admin/users.html", users=rows, jobs_by_owner=by_owner,
                           unassigned=sorted(unassigned.items(), key=lambda kv: kv[0].lower()))


@bp.post("/users/invite")
@admin_required
def invite():
    try:
        user, _raw = user_service.invite_user(
            g.db, _provider(), email=request.form.get("email", ""),
            role=request.form.get("role", "end_user"),
            invited_by=g.current_user, base_url=_base_url())
    except user_service.UserError as exc:
        rows = g.db.query(User).order_by(User.id).all()
        return render_template("admin/users.html", users=rows,
                               error=str(exc)), 400
    return redirect(url_for("admin.user_detail", public_id=user.public_id))


def _user_or_404(public_id: str) -> User:
    user = g.db.query(User).filter_by(public_id=public_id).one_or_none()
    if user is None:
        abort(404)
    return user


@bp.get("/users/<public_id>")
@admin_required
def user_detail(public_id: str):
    user = _user_or_404(public_id)
    jobs = g.db.query(Job).filter_by(owner_user_id=user.id).all()
    unassigned = g.db.query(Job).filter(
        Job.owner_user_id.is_(None)).order_by(Job.name).all()
    messages = (g.db.query(Message).filter_by(user_id=user.id)
                .order_by(Message.id.desc()).limit(20).all())
    now = utcnow()
    invitation_state = None
    if user.status == "invited":
        live = [t for t in user.tokens
                if t.purpose == "invite" and not t.consumed_at
                and not t.revoked_at]
        invitation_state = (
            "expired" if live and all(t.expires_at < now for t in live)
            else "pending" if live else "revoked")
    return render_template(
        "admin/user_detail.html", user=user, jobs=jobs,
        unassigned=unassigned, messages=messages,
        invitation_state=invitation_state)


@bp.post("/users/<public_id>/resend")
@admin_required
def resend(public_id: str):
    user = _user_or_404(public_id)
    try:
        user_service.resend_invitation(
            g.db, _provider(), user=user, invited_by=g.current_user,
            base_url=_base_url())
    except user_service.UserError:
        abort(400)
    return redirect(url_for("admin.user_detail", public_id=public_id))


@bp.post("/users/<public_id>/revoke")
@admin_required
def revoke(public_id: str):
    user = _user_or_404(public_id)
    try:
        user_service.revoke_invitation(g.db, user)
    except user_service.UserError:
        abort(400)
    return redirect(url_for("admin.user_detail", public_id=public_id))


@bp.post("/users/<public_id>/disable")
@admin_required
def disable(public_id: str):
    user = _user_or_404(public_id)
    if user.id == g.current_user.id:
        abort(400, description="You cannot disable your own account.")
    user_service.disable_user(g.db, user)
    return redirect(url_for("admin.user_detail", public_id=public_id))


@bp.post("/users/<public_id>/reactivate")
@admin_required
def reactivate(public_id: str):
    user_service.reactivate_user(g.db, _user_or_404(public_id))
    return redirect(url_for("admin.user_detail", public_id=public_id))


@bp.post("/users/<public_id>/assign-job")
@admin_required
def assign_job(public_id: str):
    user = _user_or_404(public_id)
    job = g.db.query(Job).filter_by(
        public_id=request.form.get("job", "")).one_or_none()
    if job is None:
        abort(400)
    job.owner_user_id = user.id
    return redirect(url_for("admin.user_detail", public_id=public_id))


@bp.post("/users/<public_id>/message")
@admin_required
def send_message(public_id: str):
    user = _user_or_404(public_id)
    job = None
    if request.form.get("job"):
        job = g.db.query(Job).filter_by(
            public_id=request.form["job"]).one_or_none()
    try:
        user_service.send_admin_message(
            g.db, _provider(), user=user, admin=g.current_user,
            subject=request.form.get("subject", ""),
            body=request.form.get("body", ""),
            kind=request.form.get("kind", "custom"), job=job)
    except user_service.UserError as exc:
        abort(400, description=str(exc))
    return redirect(url_for("admin.user_detail", public_id=public_id))


# --- communications ----------------------------------------------------------

@bp.get("/communications")
@admin_required
def communications():
    messages = (g.db.query(Message).order_by(Message.id.desc())
                .limit(100).all())
    users_by_id = {u.id: u for u in g.db.query(User).all()}
    events = {e.message_id: e for e in g.db.query(EmailEvent).all()
              if e.message_id}
    return render_template("admin/communications.html", messages=messages,
                           users_by_id=users_by_id, events=events)


# --- device credentials ------------------------------------------------------

@bp.get("/devices")
@admin_required
def devices():
    from webapp.models import DeviceCredential
    rows = (g.db.query(DeviceCredential)
            .order_by(DeviceCredential.id.desc()).all())
    return render_template("admin/devices.html", rows=rows,
                           new_token=None, error=None)


@bp.post("/devices/create")
@admin_required
def device_create():
    from webapp.models import DeviceCredential
    from webapp.services.devices import create_credential
    expires_raw = (request.form.get("expires_days") or "").strip()
    try:
        expires_days = int(expires_raw) if expires_raw else None
        if expires_days is not None and expires_days <= 0:
            raise ValueError
    except ValueError:
        expires_days, err = None, "Expiry must be a positive number of days."
    else:
        err = None
    if err is None:
        try:
            credential, raw_token = create_credential(
                g.db, label=request.form.get("label", ""),
                created_by=g.current_user, expires_days=expires_days)
        except ValueError as exc:
            err = str(exc)
    rows = (g.db.query(DeviceCredential)
            .order_by(DeviceCredential.id.desc()).all())
    if err:
        return render_template("admin/devices.html", rows=rows,
                               new_token=None, error=err), 400
    return render_template("admin/devices.html", rows=rows,
                           new_token=raw_token, error=None)


@bp.post("/devices/<public_id>/revoke")
@admin_required
def device_revoke(public_id: str):
    from webapp.models import DeviceCredential
    from webapp.services.devices import revoke_credential
    credential = (g.db.query(DeviceCredential)
                  .filter_by(public_id=public_id).one_or_none())
    if credential is None:
        abort(404)
    revoke_credential(g.db, credential)
    return redirect(url_for("admin.devices"))


# --- measurement providers ---------------------------------------------------

@bp.get("/measurement-providers")
@admin_required
def measurement_providers():
    from webapp.models import CaptureSession
    from webapp.services.measurement import all_providers
    rows = []
    production = current_app.config["PRODUCTION"]
    for info, _provider in all_providers(production=production):
        if production and info.simulated:
            continue  # development stand-ins are not part of the product
        last =(g.db.query(CaptureSession)
                .filter_by(provider_id=info.id)
                .order_by(CaptureSession.id.desc()).first())
        last_error = (g.db.query(CaptureSession)
                      .filter_by(provider_id=info.id, status="failed")
                      .order_by(CaptureSession.id.desc()).first())
        count = g.db.query(CaptureSession).filter_by(
            provider_id=info.id).count()
        rows.append({"info": info, "sessions": count,
                     "last": last, "last_error": last_error})
    return render_template("admin/providers.html", rows=rows)


# --- development outbox ------------------------------------------------------

@bp.get("/outbox")
@admin_required
def outbox():
    if current_app.config["PRODUCTION"]:
        abort(404)  # development only, never in production
    events = (g.db.query(EmailEvent).order_by(EmailEvent.id.desc())
              .limit(100).all())
    return render_template("admin/outbox.html", events=events)


# --- analytics ---------------------------------------------------------------

@bp.get("/analytics")
@admin_required
def analytics():
    from webapp.services.analytics import compute_metrics
    metrics = compute_metrics(g.db, g.store)
    return render_template("admin/analytics.html", metrics=metrics)


@bp.get("/analytics/export/<dataset>.csv")
@admin_required
def analytics_export(dataset: str):
    import csv
    import io
    from flask import Response
    from webapp.services.analytics import EXPORT_DATASETS, export_rows
    if dataset not in EXPORT_DATASETS:
        abort(404)
    header, rows = export_rows(g.db, dataset)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        buffer.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition":
                 f"attachment; filename=buildersim-{dataset}.csv"})


# --- database inspection (read-only) -----------------------------------------

@bp.get("/database")
@admin_required
def database():
    engine = current_app.extensions["db_engine"]
    inspector = inspect(engine)
    path = current_app.config["DATABASE"]
    with engine.connect() as conn:
        integrity = conn.execute(text("PRAGMA quick_check")).scalar()
        fk_on = conn.execute(text("PRAGMA foreign_keys")).scalar()
        tables = []
        for name in sorted(inspector.get_table_names()):
            count = conn.execute(
                text(f'SELECT COUNT(*) FROM "{name}"')).scalar()
            tables.append({
                "name": name, "rows": count,
                "doc": TABLE_DOCS.get(name, ""),
                "browsable": name in BROWSABLE,
            })
    backups_dir = pathlib.Path(path).parent / "Backups"
    backups = sorted(backups_dir.glob("*.sqlite"),
                     key=lambda p: p.name, reverse=True)[:5] \
        if backups_dir.exists() else []
    return render_template(
        "admin/database.html", tables=tables, db_path=path,
        integrity=integrity, fk_on=fk_on,
        alembic_current=migrate_mod.current_revision(path),
        alembic_head=migrate_mod.head_revision(path),
        backups=[b.name for b in backups])


@bp.get("/database/<table>")
@admin_required
def database_table(table: str):
    if table not in BROWSABLE:
        abort(404)
    engine = current_app.extensions["db_engine"]
    inspector = inspect(engine)
    columns = [c for c in inspector.get_columns(table)
               if c["name"] not in HIDDEN_COLUMNS]
    col_names = [c["name"] for c in columns]
    fks = inspector.get_foreign_keys(table)
    uniques = inspector.get_unique_constraints(table)
    indexes = inspector.get_indexes(table)
    offset = max(0, int(request.args.get("offset", 0)))
    with engine.connect() as conn:
        quoted = ", ".join(f'"{c}"' for c in col_names)
        rows = conn.execute(text(
            f'SELECT {quoted} FROM "{table}" ORDER BY 1 '
            f"LIMIT 50 OFFSET :offset"), {"offset": offset}).all()
        total = conn.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar()
    return render_template(
        "admin/database_table.html", table=table, columns=columns,
        col_names=col_names, rows=rows, total=total, offset=offset,
        fks=fks, uniques=uniques, indexes=indexes,
        doc=TABLE_DOCS.get(table, ""))
