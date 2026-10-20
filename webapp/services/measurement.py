"""Measurement provider subsystem.

The durable boundary future camera, LiDAR, laser, and IoT integrations plug
into:

    MeasurementProvider -> MeasurementRef results -> contractor
    confirmation/correction -> persisted Measurement -> engine input

Provider output is EVIDENCE. Nothing a provider produces feeds the engine
until a person confirms or corrects it; the only exception is manual entry,
where the person IS the source. The application is provider-independent:
everything flows through the registry and the shared validator, and nothing
outside this module knows one provider from another.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from webapp.db import utcnow
from webapp.models import PROVIDER_TYPES, CaptureSession, Measurement
from webapp.viewmodels import MeasurementRef

ALLOWED_UNITS = ("ft", "in", "sf", "lf", "m", "cm")
MAX_ITEMS_PER_SUBMISSION = 50
ALLOWED_ITEM_KEYS = {"key", "label", "value", "unit", "method", "confidence"}
ALLOWED_METHODS = ("manual", "laser", "lidar_roomplan", "arcore_depth",
                   "rgb_metric_depth", "imported_plan",
                   "photo_marker_plane", "photo_reference_taps")
ALLOWED_CONFIDENCES = ("high", "medium", "low")


class MeasurementError(Exception):
    """Named validation failure; safe to show to the operator."""


@dataclass(frozen=True)
class ProviderInfo:
    id: str
    type: str                      # one of PROVIDER_TYPES
    label: str
    version: str
    simulated: bool
    available: bool
    requires_confirmation: bool    # False ONLY when a human is the source
    supported_units: tuple[str, ...]
    supported_methods: tuple[str, ...]
    device_requirements: str
    description: str
    #: Arrives only from a native capture app holding a device credential
    #: (never from the browser or the phone link). Production lists these on
    #: the admin pages only, not on the contractor's measure page.
    device_app: bool = False

    def __post_init__(self):
        assert self.type in PROVIDER_TYPES, self.type


@dataclass(frozen=True)
class CaptureResult:
    measurements: list[MeasurementRef]
    device_info: str | None = None
    errors: list[str] = field(default_factory=list)


def validate_item(raw: dict, *, default_method: str,
                  default_confidence: str, source: str,
                  captured_at: datetime | None = None,
                  verification_status: str = "unverified",
                  index: int = 0) -> MeasurementRef:
    """The single validator every ingestion path goes through.

    Strict allowlist of keys (no mass assignment), typed values, bounded
    lengths, positive Decimal magnitudes, known units and methods.
    """
    if not isinstance(raw, dict):
        raise MeasurementError(f"item {index}: must be an object")
    unknown = set(raw) - ALLOWED_ITEM_KEYS
    if unknown:
        raise MeasurementError(
            f"item {index}: unknown fields {sorted(unknown)}")
    label = raw.get("label")
    if not isinstance(label, str) or not label.strip() or len(label) > 255:
        raise MeasurementError(f"item {index}: label is required (max 255)")
    try:
        value = Decimal(str(raw.get("value")))
    except (InvalidOperation, TypeError):
        raise MeasurementError(
            f"item {index}: value must be a decimal number") from None
    if not (Decimal("0") < value < Decimal("100000")):
        raise MeasurementError(
            f"item {index}: value must be positive and plausible")
    unit = raw.get("unit")
    if unit not in ALLOWED_UNITS:
        raise MeasurementError(
            f"item {index}: unit must be one of {ALLOWED_UNITS}")
    method = raw.get("method", default_method)
    if method not in ALLOWED_METHODS:
        raise MeasurementError(
            f"item {index}: method must be one of {ALLOWED_METHODS}")
    confidence = raw.get("confidence", default_confidence)
    if confidence not in ALLOWED_CONFIDENCES:
        raise MeasurementError(
            f"item {index}: confidence must be one of {ALLOWED_CONFIDENCES}")
    key = raw.get("key")
    if key is not None and (not isinstance(key, str) or len(key) > 64
                            or not key.strip()):
        raise MeasurementError(f"item {index}: key must be a short string")
    return MeasurementRef(
        key=(key or f"item.{index + 1}").strip(),
        label=label.strip(), value=value, unit=unit, source=source,
        method=method, captured_at=captured_at or utcnow(),
        confidence=confidence, verification_status=verification_status,
    )


# --- built-in providers ------------------------------------------------------

class ManualMeasurementProvider:
    """The person typing the number IS the source: entries land confirmed."""

    info = ProviderInfo(
        id="manual", type="manual", label="Entered by hand", version="1",
        simulated=False, available=True, requires_confirmation=False,
        supported_units=ALLOWED_UNITS, supported_methods=("manual",),
        device_requirements="none",
        description="Tape or laser reading typed by the operator.")

    def capture(self, payload: dict) -> CaptureResult:
        ref = validate_item(
            {"key": payload.get("key"), "label": payload.get("label"),
             "value": payload.get("value"),
             "unit": payload.get("unit", "ft")},
            default_method="manual", default_confidence="high",
            source="manual:web-form", verification_status="confirmed")
        return CaptureResult(measurements=[ref])


class SimulatedRoomScanProvider:
    """Development stand-in for a room scan. Always labeled SIMULATED and
    never pretends to be physical hardware."""

    info = ProviderInfo(
        id="sim-roomplan", type="simulated", label="Simulated room scan",
        version="1", simulated=True, available=True,
        requires_confirmation=True,
        supported_units=("ft",), supported_methods=("lidar_roomplan",
                                                    "rgb_metric_depth"),
        device_requirements="none (simulated)",
        description="Fixed sample capture for demos and browser tests.")

    def capture(self, payload: dict) -> CaptureResult:
        stamp = datetime(2026, 8, 30, 9, 30)
        fixtures = [
            ("wall_a.length", "Wall A - length", "12.06",
             "sim:roomplan:demo-device", "lidar_roomplan", "high"),
            ("wall_a.height", "Wall A - height", "9.0",
             "sim:roomplan:demo-device", "lidar_roomplan", "high"),
            ("wall_b.length", "Wall B - length", "10.4",
             "sim:rgb-depth:demo-device", "rgb_metric_depth", "low"),
        ]
        refs = [MeasurementRef(
            key=key, label=label, value=Decimal(value), unit="ft",
            source=source, method=method, captured_at=stamp,
            confidence=confidence, verification_status="unverified",
        ) for key, label, value, source, method, confidence in fixtures]
        return CaptureResult(measurements=refs,
                             device_info="simulated demo device")


class ImportedMeasurementProvider:
    """Structured JSON import: a list of measurement objects. Every item is
    validated; the batch lands UNVERIFIED and waits for confirmation."""

    info = ProviderInfo(
        id="import-json", type="imported_plan", label="Import measurements",
        version="1", simulated=False, available=True,
        requires_confirmation=True,
        supported_units=ALLOWED_UNITS,
        supported_methods=("imported_plan", "laser", "manual"),
        device_requirements="none",
        description="Paste measurements from a plan takeoff or another tool.")

    def capture(self, payload: dict) -> CaptureResult:
        raw = payload.get("json", "")
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            raise MeasurementError("Import must be valid JSON.") from None
        if not isinstance(data, list) or not data:
            raise MeasurementError(
                "Import must be a non-empty JSON array of measurements.")
        if len(data) > MAX_ITEMS_PER_SUBMISSION:
            raise MeasurementError(
                f"At most {MAX_ITEMS_PER_SUBMISSION} measurements per import.")
        refs = [validate_item(
            item, default_method="imported_plan", default_confidence="medium",
            source="import:json", index=i) for i, item in enumerate(data)]
        return CaptureResult(measurements=refs, device_info="json import")


class ExternalFixtureProvider:
    """Development adapter exercising the production ingestion contract with
    a canned payload shaped like a future RoomPlan/ARCore bridge response.
    It does not exist in production and claims no physical accuracy."""

    info = ProviderInfo(
        id="external-fixture", type="external_device",
        label="External bridge fixture", version="1",
        simulated=True, available=True, requires_confirmation=True,
        supported_units=("ft", "m"),
        supported_methods=("lidar_roomplan", "arcore_depth", "laser"),
        device_requirements="development only",
        description="Canned bridge response for contract testing.")

    FIXTURE_PAYLOAD = [
        {"key": "room.width", "label": "Room width", "value": "11.5",
         "unit": "ft", "method": "lidar_roomplan", "confidence": "high"},
        {"key": "room.depth", "label": "Room depth", "value": "13.25",
         "unit": "ft", "method": "lidar_roomplan", "confidence": "medium"},
    ]

    def capture(self, payload: dict) -> CaptureResult:
        refs = [validate_item(
            item, default_method="lidar_roomplan",
            default_confidence="medium", source="fixture:external-bridge",
            index=i) for i, item in enumerate(self.FIXTURE_PAYLOAD)]
        return CaptureResult(measurements=refs,
                             device_info="external bridge fixture")


class IosRoomPlanProvider:
    """The REAL native iOS RoomPlan client (native/ios/BuilderSimCapture)
    submits through the device ingestion API under this provider id.
    NOT simulated: it stays available in production. Nothing on the
    server can run it; measurements only ever arrive FROM the device,
    land unverified behind the confirm/correct gate, and physical
    accuracy remains an owner-device acceptance, never a code claim."""

    info = ProviderInfo(
        id="ios-roomplan", type="external_device",
        label="iOS RoomPlan (LiDAR)", version="1",
        simulated=False, available=True, requires_confirmation=True,
        supported_units=("ft", "m"),
        supported_methods=("lidar_roomplan",),
        device_requirements="iPhone Pro / iPad Pro with LiDAR, iOS 17+",
        description="Room sizes sent by the iPhone or iPad capture app through a device credential.",
        device_app=True)

    def capture(self, payload: dict) -> CaptureResult:
        raise MeasurementError(
            "ios-roomplan captures arrive from the device through the "
            "ingestion API; the server cannot run this provider.")


class AndroidArCoreProvider:
    """The REAL native Android ARCore Depth client
    (native/android/BuilderSimCapture) submits through the device
    ingestion API under this provider id. NOT simulated: available in
    production; ingestion-only (the server cannot run it); everything
    lands unverified behind the confirm/correct gate; physical accuracy
    remains an owner-device acceptance, never a code claim."""

    info = ProviderInfo(
        id="android-arcore", type="external_device",
        label="Android ARCore Depth", version="1",
        simulated=False, available=True, requires_confirmation=True,
        supported_units=("ft", "m"),
        supported_methods=("arcore_depth",),
        device_requirements="ARCore-supported Android 7.0+ phone with "
                            "Depth API support",
        description="Point-to-point sizes sent by the Android capture app through a device credential.",
        device_app=True)

    def capture(self, payload: dict) -> CaptureResult:
        raise MeasurementError(
            "android-arcore captures arrive from the device through the "
            "ingestion API; the server cannot run this provider.")


class PhoneLinkProvider:
    """A phone's browser opened through a phone capture link
    (services/phone.py): sizes read off a tape or laser on site, sent from
    the phone, unverified until the contractor confirms them. Photos travel
    the same link but are not measurements."""

    info = ProviderInfo(
        id="phone-link", type="external_device",
        label="Phone link (any phone)", version="1",
        simulated=False, available=True, requires_confirmation=True,
        supported_units=("ft",),
        supported_methods=("manual", "laser"),
        device_requirements="any phone with a browser and a camera",
        description="A job link opened on a phone: photos and sizes, no app install.")

    def capture(self, payload: dict) -> CaptureResult:
        raise MeasurementError(
            "phone-link sizes arrive from the phone page; the server cannot run it.")


class PhotoReferenceProvider:
    """One photo of a flat surface with a known-size reference on it, measured
    by planar perspective correction. Two methods (2026-10-14):
    photo_marker_plane, a printed ChArUco board found automatically
    (services/marker_measure.py), and photo_reference_taps, four tapped corners
    of a known-size object (services/photo_measure.py). Always unverified until
    a person confirms it."""

    info = ProviderInfo(
        id="photo-reference", type="photo_plane",
        label="Photo with a printed board or a known-size reference", version="2",
        simulated=False, available=True, requires_confirmation=True,
        supported_units=("ft",),
        supported_methods=("photo_reference_taps", "photo_marker_plane"),
        device_requirements="any phone camera; the printed board, or a reference of known size, on the same surface",
        description="The server finds the printed board, or uses the tapped reference corners, and computes the size from the two tapped ends.")

    def capture(self, payload: dict) -> CaptureResult:
        raise MeasurementError(
            "photo-reference sizes arrive from the phone page; the server cannot run it.")


# --- registry ----------------------------------------------------------------

_REGISTRY: dict[str, object] = {}


def register(provider) -> None:
    _REGISTRY[provider.info.id] = provider


def get_provider(provider_id: str):
    return _REGISTRY.get(provider_id)


def all_providers(*, production: bool = False) -> list:
    """Registry view. Simulated/dev providers are unavailable in production."""
    providers = []
    for provider in _REGISTRY.values():
        info = provider.info
        if production and info.simulated:
            info = ProviderInfo(**{**info.__dict__, "available": False})
        providers.append((info, provider))
    return providers


register(ManualMeasurementProvider())
register(SimulatedRoomScanProvider())
register(ImportedMeasurementProvider())
register(ExternalFixtureProvider())
register(IosRoomPlanProvider())
register(AndroidArCoreProvider())
register(PhoneLinkProvider())
register(PhotoReferenceProvider())


# --- ingestion (the one write path) ------------------------------------------

def ingest(db, store, view, *, provider_id: str, payload: dict,
           operator, production: bool = False, client_ref: str | None = None,
           device_info: str | None = None,
           mode: str = "append") -> CaptureSession:
    """Run a provider and persist its results under a capture session.

    - idempotent on client_ref: a resubmission returns the original session
    - human-verified rows are NEVER overwritten (usable keys are preserved)
    - mode 'replace_provisional' additionally clears unverified rows first
      (the rescan semantic); 'append' only upserts by key
    """
    if client_ref:
        existing = (db.query(CaptureSession)
                    .filter_by(client_ref=client_ref).one_or_none())
        if existing is not None:
            return existing

    provider = get_provider(provider_id)
    if provider is None:
        raise MeasurementError(f"Unknown provider '{provider_id}'.")
    info = provider.info
    if production and info.simulated:
        raise MeasurementError(
            f"Provider '{provider_id}' is not available in production.")

    session = CaptureSession(
        job_id=view.row.id, provider_id=info.id, provider_type=info.type,
        operator_user_id=operator.id if operator else None,
        client_ref=client_ref, device_info=device_info, status="completed",
    )
    db.add(session)
    db.flush()

    try:
        result = provider.capture(payload)
    except MeasurementError as exc:
        session.status = "failed"
        session.error = str(exc)
        session.completed_at = utcnow()
        db.flush()
        raise

    if result.device_info and not session.device_info:
        session.device_info = result.device_info
    _persist(db, view, session, result.measurements, mode)
    return session


def ingest_submitted(db, view, *, provider_id: str, items: list,
                     operator, production: bool = False,
                     client_ref: str | None = None,
                     device_info: str | None = None
                     ) -> tuple[CaptureSession, bool]:
    """Client-submitted results (the ingestion API): the caller sends the
    provider's OUTPUT rather than asking the server to capture. Everything
    lands unverified; the same validator, idempotency, and preservation
    rules apply. Returns (session, idempotent_replay)."""
    if client_ref:
        existing = (db.query(CaptureSession)
                    .filter_by(client_ref=client_ref).one_or_none())
        if existing is not None:
            return existing, True
    provider = get_provider(provider_id)
    if provider is None:
        raise MeasurementError(f"Unknown provider '{provider_id}'.")
    info = provider.info
    if info.type == "manual":
        raise MeasurementError(
            "Manual entries go through the measure page, not the API.")
    if production and info.simulated:
        raise MeasurementError(
            f"Provider '{provider_id}' is not available in production.")
    if not isinstance(items, list) or not items:
        raise MeasurementError("measurements must be a non-empty array.")
    if len(items) > MAX_ITEMS_PER_SUBMISSION:
        raise MeasurementError(
            f"At most {MAX_ITEMS_PER_SUBMISSION} measurements per submission.")
    refs = [validate_item(
        item, default_method=info.supported_methods[0],
        default_confidence="medium", source=f"api:{info.id}", index=i)
        for i, item in enumerate(items)]
    session = CaptureSession(
        job_id=view.row.id, provider_id=info.id, provider_type=info.type,
        operator_user_id=operator.id if operator else None,
        client_ref=client_ref, device_info=device_info, status="completed",
    )
    db.add(session)
    db.flush()
    _persist(db, view, session, refs, mode="append")
    return session, False


def _persist(db, view, session: CaptureSession,
             refs: list[MeasurementRef], mode: str) -> None:
    row = view.row
    usable_keys = {m.key for m in row.measurements
                   if m.verification_status in ("confirmed", "corrected")}
    if mode == "replace_provisional":
        for m in list(row.measurements):
            if m.verification_status == "unverified":
                db.delete(m)
                row.measurements.remove(m)
        db.flush()
    by_key = {m.key: m for m in row.measurements}
    accepted = 0
    for ref in refs:
        if ref.key in usable_keys:
            continue  # human-verified information never disappears silently
        existing_row = by_key.get(ref.key)
        if existing_row is not None:
            existing_row.value = str(ref.value)
            existing_row.label = ref.label
            existing_row.unit = ref.unit
            existing_row.source = ref.source
            existing_row.method = ref.method
            existing_row.captured_at = ref.captured_at
            existing_row.confidence = ref.confidence
            existing_row.verification_status = ref.verification_status
            existing_row.capture_session_id = session.id
        else:
            new_row = Measurement(
                job_id=row.id, key=ref.key, label=ref.label,
                value=str(ref.value), unit=ref.unit, source=ref.source,
                method=ref.method, captured_at=ref.captured_at,
                confidence=ref.confidence,
                verification_status=ref.verification_status,
                capture_session_id=session.id,
            )
            row.measurements.append(new_row)
            by_key[ref.key] = new_row
        accepted += 1
    session.accepted_count = accepted
    session.completed_at = utcnow()
    db.flush()
