"""Authentication and request-security primitives.

- Passwords: Argon2id via argon2-cffi. Modern memory-hard KDF with sane
  defaults; no custom cryptography anywhere in this module.
- One-time tokens: 256-bit urlsafe secrets handed to the user exactly once;
  the database stores only a SHA-256 digest plus purpose/expiry metadata,
  so a database read cannot mint a working link.
- Sessions: Flask's signed cookie carries (user public_id, session_epoch).
  Bumping users.session_epoch invalidates every outstanding session, which
  password reset and disable both do. Login rotates the session (fixation).
- CSRF: a per-session random token; every state-changing request must echo
  it in the _csrf form field or the X-CSRF-Token header (HTMX sends the
  header via hx-headers on <body>).
- Throttling: per-email failed-login lockout persisted on the user row,
  plus an in-process per-IP window for unknown emails.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import timedelta
from functools import wraps
from urllib.parse import urlparse

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import (
    abort, current_app, g, redirect, request, session, url_for,
)

from webapp.db import utcnow
from webapp.models import AuthToken, User

_hasher = PasswordHasher()  # argon2id, library defaults

MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)
TOKEN_TTL = {"invite": timedelta(days=7), "verify": timedelta(days=2),
             "reset": timedelta(hours=2)}

# In-process throttle for unknown-email attempts, keyed by remote address.
_ip_window: dict[str, list[float]] = {}
_IP_LIMIT, _IP_WINDOW_S = 20, 900


# --- passwords ---------------------------------------------------------------

def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


# --- one-time tokens ---------------------------------------------------------

def issue_token(db, user: User, purpose: str) -> str:
    """Create a one-time token; prior live tokens for the same purpose are
    revoked so only the newest link works. Returns the RAW token (shown to
    the caller exactly once); only its digest persists."""
    now = utcnow()
    for old in db.query(AuthToken).filter_by(user_id=user.id, purpose=purpose):
        if old.consumed_at is None and old.revoked_at is None:
            old.revoked_at = now
    raw = secrets.token_urlsafe(32)
    db.add(AuthToken(
        user_id=user.id, purpose=purpose,
        token_hash=hashlib.sha256(raw.encode()).hexdigest(),
        issued_at=now, expires_at=now + TOKEN_TTL[purpose],
    ))
    return raw


def consume_token(db, raw: str, purpose: str) -> User | None:
    """Validate and consume a one-time token. Purpose-bound, time-limited,
    single-use; returns the owning user or None (with no reason leaked)."""
    digest = hashlib.sha256(raw.encode()).hexdigest()
    token = db.query(AuthToken).filter_by(token_hash=digest).one_or_none()
    if token is None or token.purpose != purpose:
        return None
    now = utcnow()
    if token.consumed_at or token.revoked_at or token.expires_at < now:
        return None
    token.consumed_at = now
    return db.get(User, token.user_id)


def peek_token(db, raw: str, purpose: str) -> User | None:
    """Validate without consuming (to render the set-password form)."""
    digest = hashlib.sha256(raw.encode()).hexdigest()
    token = db.query(AuthToken).filter_by(token_hash=digest).one_or_none()
    if token is None or token.purpose != purpose:
        return None
    if token.consumed_at or token.revoked_at or token.expires_at < utcnow():
        return None
    return db.get(User, token.user_id)


# --- login / sessions --------------------------------------------------------

def login_user(user: User) -> None:
    session.clear()  # session-fixation protection: fresh session on login
    session["uid"] = user.public_id
    session["epoch"] = user.session_epoch
    session.permanent = True


def logout_user() -> None:
    session.clear()


def load_current_user(db) -> User | None:
    uid = session.get("uid")
    if not uid:
        return None
    user = db.query(User).filter_by(public_id=uid).one_or_none()
    if user is None or user.status != "active":
        return None
    if session.get("epoch") != user.session_epoch:
        return None  # invalidated (password change / reset / disable)
    return user


def throttle_check(db, user: User | None) -> bool:
    """True when this attempt may proceed."""
    if user is not None:
        if user.locked_until and user.locked_until > utcnow():
            return False
        return True
    ip = request.remote_addr or "?"
    now = time.monotonic()
    hits = [t for t in _ip_window.get(ip, []) if now - t < _IP_WINDOW_S]
    hits.append(now)
    _ip_window[ip] = hits
    return len(hits) <= _IP_LIMIT


def record_login_failure(db, user: User | None) -> None:
    if user is None:
        return
    user.failed_logins += 1
    if user.failed_logins >= MAX_FAILED_LOGINS:
        user.locked_until = utcnow() + LOCKOUT
        user.failed_logins = 0


def record_login_success(user: User) -> None:
    user.failed_logins = 0
    user.locked_until = None


# --- CSRF --------------------------------------------------------------------

def csrf_token() -> str:
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


def verify_csrf() -> None:
    sent = (request.form.get("_csrf")
            or request.headers.get("X-CSRF-Token") or "")
    expected = session.get("_csrf") or ""
    if not expected or not hmac.compare_digest(sent, expected):
        abort(400, description="Invalid or missing CSRF token.")


# --- decorators --------------------------------------------------------------

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("current_user") is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = g.get("current_user")
        if user is None:
            return redirect(url_for("auth.login", next=request.path))
        if user.role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def safe_next(target: str | None) -> str | None:
    """Open-redirect protection: only same-app relative paths survive."""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/"):
        return None
    if target.startswith("//") or "\\" in target:
        return None
    return target
