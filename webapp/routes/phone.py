"""The phone side of a phone capture link (no login; see services/phone.py).

Every request resolves the token first; an unknown, expired, revoked, or
used-up link gets the same plain page and changes nothing. CSRF applies as
everywhere else (the phone's own session carries the token).
"""
from __future__ import annotations

from flask import (
    Blueprint, current_app, g, jsonify, redirect, render_template, request,
    url_for,
)

from webapp.models import Job
from webapp.services import measurement
from webapp.services import phone as phone_service

bp = Blueprint("phone", __name__, url_prefix="/phone")


def _resolve(token: str):
    link = phone_service.resolve(g.db, token)
    if link is None:
        return None, None
    job = g.db.get(Job, link.job_id)
    return link, job


def _closed():
    return render_template("phone/closed.html"), 404


@bp.get("/<token>")
def capture(token: str):
    link, job = _resolve(token)
    if link is None:
        return _closed()
    view = g.store.view(job)
    from_phone = [m for m in view.measurements if m.source == "api:phone-link"]
    sent_photos = phone_service.photos(g.db, job)
    return render_template(
        "phone/capture.html", token=token, job=job, link=link,
        measurements=from_phone, photo_count=len(sent_photos),
        kinds=phone_service.KINDS, sent=request.args.get("sent", ""),
        error=request.args.get("error", ""))


@bp.post("/<token>/measure")
def send_measurement(token: str):
    link, job = _resolve(token)
    if link is None:
        return _closed()
    view = g.store.view(job)
    try:
        item = phone_service.measurement_item(request.form)
    except phone_service.PhoneLinkError as exc:
        return redirect(url_for("phone.capture", token=token, error=str(exc)))
    locked = {m.key for m in view.measurements if m.usable}
    if item["key"] in locked:
        return redirect(url_for(
            "phone.capture", token=token,
            error=f"{item['label']} is already confirmed on the job; the office can change it."))
    try:
        measurement.ingest_submitted(
            g.db, view, provider_id="phone-link", items=[item], operator=None,
            device_info=f"phone link {link.public_id[:8]}")
    except measurement.MeasurementError as exc:
        return redirect(url_for("phone.capture", token=token, error=str(exc)))
    return redirect(url_for(
        "phone.capture", token=token, sent=f"{item['label']}: {item['value']} ft"))


@bp.post("/<token>/photo")
def send_photo(token: str):
    link, job = _resolve(token)
    if link is None:
        return _closed()
    upload = request.files.get("photo")
    data = upload.read() if upload else b""
    try:
        phone_service.save_photo(g.db, current_app.config, link, job, data,
                                 request.form.get("caption", ""))
    except phone_service.PhoneLinkError as exc:
        if request.headers.get("Accept") == "application/json":
            return jsonify(ok=False, error=str(exc)), 400
        return redirect(url_for("phone.capture", token=token, error=str(exc)))
    if request.headers.get("Accept") == "application/json":
        return jsonify(ok=True)
    return redirect(url_for("phone.capture", token=token, sent="Photo"))
