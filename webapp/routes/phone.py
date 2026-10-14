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
    from_phone = [m for m in view.measurements
                  if m.source in ("api:phone-link", "api:photo-reference")]
    sent_photos = phone_service.photos(g.db, job)
    return render_template(
        "phone/capture.html", token=token, job=job, link=link,
        measurements=from_phone, photo_count=len(sent_photos),
        kinds=phone_service.KINDS, sent=request.args.get("sent", ""),
        references=__import__("webapp.services.photo_measure", fromlist=["REFERENCES"]).REFERENCES,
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


def _upload_bytes() -> bytes:
    """A measurement photo: larger than ordinary site photos (more pixels per board square)."""
    upload = request.files.get("photo")
    data = upload.read() if upload else b""
    if len(data) > phone_service.MAX_MEASURE_PHOTO_BYTES:
        raise phone_service.PhoneLinkError("That photo is too large. Take it again; the page shrinks it.")
    return data


@bp.post("/<token>/marker-detect")
def marker_detect(token: str):
    """Is the printed board in this photo? Answers only; saves nothing."""
    from webapp.services import marker_measure as mm
    link, _job = _resolve(token)
    if link is None:
        return _closed()
    try:
        det = mm.detect(_upload_bytes(), request.form.get("square_mm"),
                        request.form.get("board_w_mm"), request.form.get("board_h_mm"))
    except (phone_service.PhoneLinkError, mm.MarkerMeasureError) as exc:
        return jsonify(found=False, error=str(exc)), 400
    if det is None:
        return jsonify(found=False, message=(
            "No printed board found. Tap the four corners of a known-size reference instead, "
            "or retake the photo with the whole board in view."))
    return jsonify(found=True, corners_found=det.corners_found, rms_mm=round(det.rms_mm, 3),
                   image_w=det.image_w, image_h=det.image_h, scale=det.scale_source,
                   square_px=round(det.square_px, 1),
                   outline=[[round(x, 1), round(y, 1)] for x, y in det.outline])


@bp.post("/<token>/photo-measure")
def photo_measure(token: str):
    """Measure from one photo. Marker mode: the server finds the printed board
    itself and uses only the two tapped ends. Tap mode: four tapped corners of a
    known-size reference. Either way the server recomputes the size, keeps the
    photo and an overlay of what it used, and files the size unverified."""
    import json
    from webapp.services import marker_measure as mm
    from webapp.services import photo_measure as pm
    link, job = _resolve(token)
    if link is None:
        return _closed()

    def fail(message):
        return jsonify(ok=False, error=message), 400

    try:
        points = json.loads(request.form.get("points") or "{}")
        if not isinstance(points, dict):
            raise ValueError
    except ValueError:
        return fail("The taps did not arrive. Try again.")
    try:
        item = phone_service.measurement_item({**request.form, "feet": "1", "inches": "0"})
    except phone_service.PhoneLinkError as exc:
        return fail(str(exc))
    view = g.store.view(job)
    if item["key"] in {m.key for m in view.measurements if m.usable}:
        return fail(f"{item['label']} is already confirmed on the job; the office can change it.")
    try:
        data = _upload_bytes()
    except phone_service.PhoneLinkError as exc:
        return fail(str(exc))

    marker = points.get("mode") == "marker"
    ends = points.get("ends")
    try:
        if marker:
            det = mm.detect(data, points.get("square_mm"), points.get("board_w_mm"), points.get("board_h_mm"))
            if det is None:
                return fail("No printed board was found in this photo. Retake it with the whole board "
                            "in view, or measure with tapped reference corners.")
            if not (isinstance(ends, list) and len(ends) == 2):
                return fail("Tap exactly 2 end points.")
            for e in ends:
                if not (isinstance(e, (list, tuple)) and len(e) == 2
                        and 0 <= float(e[0]) <= det.image_w and 0 <= float(e[1]) <= det.image_h):
                    return fail("An end point is outside the photo.")
            r = mm.measure(det, ends[0], ends[1])
            feet, confidence, explain = r.feet, r.confidence, r.explain
            method = "photo_marker_plane"
            scale = (f"board measured {det.board_w_mm:.1f} x {det.board_h_mm:.1f} mm"
                     if det.scale_source == "measured" else "board size NOT measured (nominal assumed)")
            note = f"; {det.corners_found} corners, fit {det.rms_mm:.2f} mm, squares {det.square_px:.0f} px"
            drawn = mm.overlay(data, det, ends[0], ends[1], label=r.label)
            detail = (f"{mm.BOARD_NAME}; {scale}; corners {det.corners_found} ({det.inliers} used); "
                      f"fit {det.rms_mm:.2f} mm; squares {det.square_px:.0f} px; reach {r.reach:.2f}; ends "
                      + ",".join(f"{float(x):.0f}:{float(y):.0f}" for x, y in ends))
        else:
            r = pm.measure(corners=points.get("corners"), ends=ends,
                           image_w=points.get("image_w"), image_h=points.get("image_h"),
                           reference=points.get("reference", ""),
                           custom_w=points.get("custom_w"), custom_h=points.get("custom_h"))
            feet, confidence, explain = r.feet, r.confidence, r.explain
            method = "photo_reference_taps"
            note = "; tapped reference corners"
            try:
                drawn = mm.overlay(data, None, ends[0], ends[1], label=f"{r.feet} ft",
                                   corners=points.get("corners"))
            except mm.MarkerMeasureError:
                drawn = None          # the photo could not be decoded; the taps are still recorded
            detail = (f"{r.reference}; reach {r.reach:.2f}; taps "
                      + ",".join(f"{float(x):.0f}:{float(y):.0f}"
                                 for x, y in list(points.get("corners")) + list(ends)))
    except (pm.PhotoMeasureError, mm.MarkerMeasureError) as exc:
        return fail(str(exc))
    except (TypeError, ValueError):
        return fail("The taps are not readable. Tap them again.")

    try:
        photo = phone_service.save_photo(g.db, current_app.config, link, job, data,
                                         f"Measured: {item['label']}",
                                         max_bytes=phone_service.MAX_MEASURE_PHOTO_BYTES)
        shown = None
        if drawn is not None and len(drawn) <= phone_service.MAX_PHOTO_BYTES:
            shown = phone_service.save_photo(g.db, current_app.config, link, job, drawn,
                                             f"Overlay: {item['label']} {feet} ft (unverified){note}")
    except phone_service.PhoneLinkError as exc:
        return fail(str(exc))
    item.update(value=str(feet), method=method, confidence=confidence)
    info = f"photo {photo.public_id}" + (f"; overlay {shown.public_id}" if shown else "") + f"; {detail}"
    try:
        measurement.ingest_submitted(
            g.db, view, provider_id="photo-reference", items=[item], operator=None,
            device_info=info[:255])
    except measurement.MeasurementError as exc:
        return fail(str(exc))
    return jsonify(ok=True, sent=f"{item['label']}: {feet} ft ({confidence} confidence, waiting for the office)",
                   explain=explain)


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
