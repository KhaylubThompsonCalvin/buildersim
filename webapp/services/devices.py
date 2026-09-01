"""Device credentials for measurement capture clients.

Bearer format: bsd_<public_id>.<secret>. The secret exists exactly once,
in the creation response; the database stores only its SHA-256 digest.
A device credential authenticates the device API blueprint ONLY: it is
never a login and can never mint a session.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import timedelta

from webapp.db import utcnow
from webapp.models import DeviceCredential, User

TOKEN_PREFIX = "bsd_"

# Per-credential in-process rate limiting (same approach and documented
# limitation as the login throttle: resets on restart).
_windows: dict[int, list[float]] = {}
RATE_LIMIT, RATE_WINDOW_S = 60, 300


class DeviceAuthError(Exception):
    """Generic, non-enumerating authentication failure."""


def create_credential(db, *, label: str, created_by: User,
                      expires_days: int | None = None,
                      ) -> tuple[DeviceCredential, str]:
    """Returns (credential, raw_token). The raw token is shown once."""
    label = label.strip()
    if not label or len(label) > 128:
        raise ValueError("A device label (max 128 chars) is required.")
    secret = secrets.token_urlsafe(32)
    credential = DeviceCredential(
        label=label,
        secret_hash=hashlib.sha256(secret.encode()).hexdigest(),
        created_by_id=created_by.id if created_by else None,
        expires_at=(utcnow() + timedelta(days=expires_days))
        if expires_days else None,
    )
    db.add(credential)
    db.flush()
    return credential, f"{TOKEN_PREFIX}{credential.public_id}.{secret}"


def revoke_credential(db, credential: DeviceCredential) -> None:
    if credential.revoked_at is None:
        credential.revoked_at = utcnow()
        db.flush()


def authenticate(db, authorization_header: str | None,
                 required_scope: str = "measurements:ingest",
                 ) -> DeviceCredential:
    """Resolve a bearer header to an active credential or raise a generic
    DeviceAuthError (missing, malformed, unknown, revoked, and expired all
    look identical to the caller)."""
    if not authorization_header or not authorization_header.startswith("Bearer "):
        raise DeviceAuthError()
    token = authorization_header[len("Bearer "):].strip()
    if not token.startswith(TOKEN_PREFIX) or "." not in token:
        raise DeviceAuthError()
    public_id, _, secret = token[len(TOKEN_PREFIX):].partition(".")
    credential = (db.query(DeviceCredential)
                  .filter_by(public_id=public_id).one_or_none())
    if credential is None:
        # burn comparable time so unknown ids are not distinguishable
        hmac.compare_digest("x" * 64,
                            hashlib.sha256(secret.encode()).hexdigest())
        raise DeviceAuthError()
    digest = hashlib.sha256(secret.encode()).hexdigest()
    if not hmac.compare_digest(credential.secret_hash, digest):
        raise DeviceAuthError()
    now = utcnow()
    if credential.revoked_at is not None:
        raise DeviceAuthError()
    if credential.expires_at is not None and credential.expires_at < now:
        raise DeviceAuthError()
    if credential.scope != required_scope:
        raise DeviceScopeError()
    hits = [t for t in _windows.get(credential.id, [])
            if time.monotonic() - t < RATE_WINDOW_S]
    if len(hits) >= RATE_LIMIT:
        raise DeviceRateLimited()
    hits.append(time.monotonic())
    _windows[credential.id] = hits
    credential.last_used_at = now
    credential.use_count += 1
    db.flush()
    return credential


class DeviceScopeError(Exception):
    pass


class DeviceRateLimited(Exception):
    pass
