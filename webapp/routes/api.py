"""Measurement ingestion API.

The secure boundary a future native capture client (RoomPlan/ARCore bridge,
laser app) submits results through. Browser-session authenticated (admin
role), CSRF-checked like every other mutation, strictly validated, and
idempotent on client_ref. Submitted data is EVIDENCE: it lands unverified
and waits for the contractor's confirm/correct gate.

There is no unauthenticated access and no API-token scheme yet; when a
native client ships, a scoped token mechanism gets designed deliberately
rather than bolted on here.
"""
from __future__ import annotations

from flask import Blueprint, abort, g, jsonify, request

from webapp.security import admin_required
from webapp.services.measurement import MeasurementError, ingest_submitted

bp = Blueprint("api", __name__, url_prefix="/api")

ALLOWED_BODY_KEYS = {"provider_id", "client_ref", "device_info",
                     "measurements"}


@bp.post("/jobs/<slug>/measurements")
@admin_required
def submit_measurements(slug: str):
    view = g.store.get(slug)
    if view is None:
        abort(404)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Body must be a JSON object."), 400
    unknown = set(body) - ALLOWED_BODY_KEYS
    if unknown:
        return jsonify(error=f"Unknown fields: {sorted(unknown)}"), 400
    provider_id = body.get("provider_id")
    if not isinstance(provider_id, str) or not provider_id:
        return jsonify(error="provider_id is required."), 400
    client_ref = body.get("client_ref")
    if client_ref is not None and (
            not isinstance(client_ref, str) or len(client_ref) > 128):
        return jsonify(error="client_ref must be a short string."), 400
    device_info = body.get("device_info")
    if device_info is not None and (
            not isinstance(device_info, str) or len(device_info) > 255):
        return jsonify(error="device_info must be a short string."), 400
    try:
        session, replay = ingest_submitted(
            g.db, view, provider_id=provider_id,
            items=body.get("measurements"),
            operator=g.current_user, production=_production(),
            client_ref=client_ref, device_info=device_info)
    except MeasurementError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(
        session=session.public_id,
        status=session.status,
        accepted=session.accepted_count,
        idempotent_replay=replay,
        note=("Measurements are unverified evidence until confirmed or "
              "corrected on the measure page."),
    ), (200 if replay else 201)


def _production() -> bool:
    from flask import current_app
    return bool(current_app.config.get("PRODUCTION"))
