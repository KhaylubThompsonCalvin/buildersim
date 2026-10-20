"""Phone capture links (2026-10-12): the phone's own camera, no app install.

Pattern (from public pages of contractor capture products): the contractor
sends a link, the person on site opens it on a phone, takes photos and reads
off measurements, and the office receives a complete file. Rebuilt here on
Manors Bid's own rules:

- one link reaches ONE job, expires (LINK_HOURS), can be revoked, and is
  shown once; the database keeps only the secret's SHA-256 digest
- the link is never a login: it can add photos and unverified measurements
  to its job and do nothing else (no prices, no customer details)
- measurements land UNVERIFIED through the same validator as every other
  path; only the contractor's confirmation lets them build the estimate
- photos are re-encoded to JPEG in the phone's browser before upload, which
  drops location and camera metadata; the server stores only JPEG bytes

Real-device reach is an owner decision: a phone can open the link only when
the server is reachable from it (the local demo listens on this computer only).
"""
from __future__ import annotations

import hashlib
import hmac
import pathlib
import secrets
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from webapp.db import utcnow
from webapp.models import JobPhoto, PhoneLink

LINK_HOURS = 8                  # one site visit
MAX_USES = 300                  # page loads plus submissions per link
MAX_PHOTOS_PER_LINK = 60
MAX_PHOTO_BYTES = 900_000       # the phone sends a resized JPEG (about 1600 px)
#: Board-measurement photos are sent larger (about 3200 px) so the printed board's squares cover
#: more pixels (OpenCV: larger elements in frame pixels reduce detection uncertainty). Only the two
#: measurement routes accept this size; see webapp/__init__.py (per-request body limit).
MAX_MEASURE_PHOTO_BYTES = 4_000_000
MEASURE_ENDPOINTS = frozenset({"phone.marker_detect", "phone.photo_measure"})
JPEG_MAGIC = b"\xff\xd8\xff"

KINDS = {
    # kind: (parts allowed, numbered?)
    "wall": (("length", "height"), True),
    "door": (("width", "height"), True),
    "window": (("width", "height"), True),
    "room": (("width", "depth"), False),
}


class PhoneLinkError(Exception):
    """A plain-language problem the phone page can show."""


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def create_link(db, job_row, user) -> tuple[PhoneLink, str]:
    """Returns (link, token). The token exists only in this response."""
    secret = secrets.token_urlsafe(24)
    link = PhoneLink(job_id=job_row.id, secret_hash=_digest(secret),
                     created_by_id=user.id if user else None,
                     expires_at=utcnow() + timedelta(hours=LINK_HOURS))
    db.add(link)
    db.flush()
    return link, f"{link.public_id}.{secret}"


def resolve(db, token: str) -> PhoneLink | None:
    """The active link for a token, or None (unknown, wrong secret, expired,
    revoked, and used up all look the same to the phone)."""
    public_id, _, secret = (token or "").partition(".")
    link = db.query(PhoneLink).filter_by(public_id=public_id).one_or_none()
    digest = _digest(secret)
    if link is None:
        hmac.compare_digest("x" * 64, digest)
        return None
    if not hmac.compare_digest(link.secret_hash, digest):
        return None
    if (link.revoked_at is not None or link.expires_at <= utcnow()
            or link.use_count >= MAX_USES):
        return None
    link.use_count += 1
    link.last_used_at = utcnow()
    db.flush()
    return link


def revoke(db, link: PhoneLink) -> None:
    if link.revoked_at is None:
        link.revoked_at = utcnow()
        db.flush()


def active_links(db, job_row) -> list[PhoneLink]:
    now = utcnow()
    return [link for link in db.query(PhoneLink).filter_by(job_id=job_row.id)
            .order_by(PhoneLink.id.desc()).all()
            if link.revoked_at is None and link.expires_at > now]


def photos(db, job_row) -> list[JobPhoto]:
    return (db.query(JobPhoto).filter_by(job_id=job_row.id)
            .order_by(JobPhoto.id.desc()).all())


def photo_dir(config) -> pathlib.Path:
    configured = config.get("PHOTO_DIR")
    if configured:
        return pathlib.Path(configured)
    return pathlib.Path(config["DATABASE"]).parent / "job_photos"


def photo_path(config, job_row, photo: JobPhoto) -> pathlib.Path:
    return photo_dir(config) / job_row.public_id / f"{photo.public_id}.jpg"


def save_photo(db, config, link: PhoneLink | None, job_row, data: bytes,
               caption: str = "", crew_link=None, unit: str = "", stage: str = "",
               max_bytes: int = MAX_PHOTO_BYTES) -> JobPhoto:
    """A photo from a phone capture link or a crew day link (one of the two). Measurement photos
    pass max_bytes=MAX_MEASURE_PHOTO_BYTES; every other photo keeps the ordinary limit."""
    from webapp.services import proof
    try:
        unit, stage = proof.clean(unit, stage)
    except proof.ProofError as exc:
        raise PhoneLinkError(str(exc)) from exc
    if not data:
        raise PhoneLinkError("No photo arrived. Take the photo again.")
    if len(data) > min(max_bytes, MAX_MEASURE_PHOTO_BYTES):
        raise PhoneLinkError("That photo is too large. Take it again; the page shrinks it.")
    if not data.startswith(JPEG_MAGIC):
        raise PhoneLinkError("Only camera photos (JPEG) can be sent.")
    if link is not None:
        sent = db.query(JobPhoto).filter_by(phone_link_id=link.id).count()
    else:
        sent = db.query(JobPhoto).filter_by(crew_link_id=crew_link.id, job_id=job_row.id).count()
    if sent >= MAX_PHOTOS_PER_LINK:
        raise PhoneLinkError(
            f"This link has sent {MAX_PHOTOS_PER_LINK} photos, its limit. Ask for a new link.")
    photo = JobPhoto(job_id=job_row.id, phone_link_id=link.id if link else None,
                     crew_link_id=crew_link.id if crew_link else None,
                     caption=(caption or "").strip()[:140] or None,
                     unit=unit, stage=stage, size_bytes=len(data))
    db.add(photo)
    db.flush()
    path = photo_path(config, job_row, photo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return photo


def measurement_item(form) -> dict:
    """Turn the phone form into one validator-ready item, in feet.
    Feet and inches are combined here (12 ft 6 in = 12.5 ft) so the
    estimate always receives feet."""
    kind = form.get("kind", "")
    if kind not in KINDS:
        raise PhoneLinkError("Choose what you measured.")
    parts, numbered = KINDS[kind]
    part = form.get("part", "")
    if part not in parts:
        raise PhoneLinkError(f"For a {kind}, choose {' or '.join(parts)}.")
    try:
        feet = Decimal(form.get("feet") or "0")
        inches = Decimal(form.get("inches") or "0")
    except InvalidOperation:
        raise PhoneLinkError("Feet and inches must be numbers.") from None
    if feet < 0 or inches < 0 or inches >= 12:
        raise PhoneLinkError("Use whole feet plus 0 to 11.99 inches.")
    value = (feet + inches / Decimal(12)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if value <= 0:
        raise PhoneLinkError("Enter a size greater than zero.")
    method = form.get("method", "manual")
    if method not in ("manual", "laser"):
        method = "manual"
    if numbered:
        try:
            number = int(form.get("number") or "1")
        except ValueError:
            number = 0
        if not 1 <= number <= 30:
            raise PhoneLinkError("Number the item from 1 to 30.")
        key = f"{kind}_{number}.{part}"
        label = f"{kind.title()} {number} - {part}"
    else:
        key = f"{kind}.{part}"
        label = f"{kind.title()} - {part}"
    return {"key": key, "label": label, "value": str(value), "unit": "ft",
            "method": method, "confidence": "medium"}
