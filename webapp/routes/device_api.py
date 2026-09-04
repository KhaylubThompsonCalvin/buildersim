"""Device capture API v1: bearer-authenticated measurement ingestion.

Authenticated by device credential (Authorization: Bearer bsd_...), never
by session; carries no cookies, so CSRF does not apply here (the
session-based ingestion API keeps its CSRF check). A credential is scoped
to measurement ingestion only and can do nothing else. Everything
submitted lands UNVERIFIED behind the contractor confirm/correct gate.

Contract: docs/api/device-capture-contract-v1.md
"""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from webapp.services.devices import (
    DeviceAuthError,
    DeviceRateLimited,
    DeviceScopeError,
    authenticate,
)
from webapp.services.measurement import MeasurementError, ingest_submitted

bp = Blueprint("device_api", __name__, url_prefix="/api/device/v1")

ALLOWED_BODY_KEYS = {"provider_id", "client_ref", "device_info",
                     "measurements"}


@bp.get("/jobs")
def list_jobs():
    """Job selection for capture clients: slug, name, status only. Same
    credential and scope as ingestion (choosing WHERE to ingest is part
    of ingesting); a device still cannot read measurements, estimates,
    customers, or anything else."""
    try:
        authenticate(g.db, request.headers.get("Authorization"))
    except DeviceScopeError:
        return jsonify(error="This credential lacks the required scope."), 403
    except DeviceRateLimited:
        return jsonify(error="Rate limit exceeded; retry later."), 429
    except DeviceAuthError:
        return jsonify(error="Invalid device credential."), 401
    from webapp.models import Job
    rows = g.db.query(Job).order_by(Job.id.desc()).all()
    return jsonify(
        contract="device-capture/v1",
        jobs=[{"slug": r.public_id, "name": r.name, "status": r.status}
              for r in rows]), 200


@bp.post("/jobs/<slug>/measurements")
def submit(slug: str):
    try:
        credential = authenticate(g.db, request.headers.get("Authorization"))
    except DeviceScopeError:
        return jsonify(error="This credential lacks the required scope."), 403
    except DeviceRateLimited:
        return jsonify(error="Rate limit exceeded; retry later."), 429
    except DeviceAuthError:
        return jsonify(error="Invalid device credential."), 401

    view = g.store.get(slug)
    if view is None:
        return jsonify(error="Unknown job."), 404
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
            items=body.get("measurements"), operator=None,
            production=bool(current_app.config.get("PRODUCTION")),
            client_ref=client_ref,
            device_info=device_info or f"device:{credential.label}")
    except MeasurementError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(
        contract="device-capture/v1",
        session=session.public_id,
        status=session.status,
        accepted=session.accepted_count,
        idempotent_replay=replay,
        credential=credential.public_id,
        note=("Measurements are unverified evidence until confirmed or "
              "corrected by the contractor."),
    ), (200 if replay else 201)
