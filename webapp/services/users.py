"""Identity lifecycle: invite, self-register, verify, activate,
authenticate, reset.

Accounts come from two doors. Admin invitation (any role) verifies the
email by consuming the invite token and setting a password. Public
self-service signup creates END-USER accounts ONLY: the password is
chosen up front, the account stays pending until the emailed
verification link is opened, and the server, never the browser, decides
the role. Responses never reveal whether an arbitrary email exists.
"""
from __future__ import annotations

from webapp import security
from webapp.db import utcnow
from webapp.models import Job, Message, User
from webapp.services.emailer import EmailProvider, deliver


class UserError(Exception):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_email_address(email: str) -> None:
    """Reject anything that is not a plausible single mailbox. The control
    and whitespace check also closes SMTP header injection: an address can
    never smuggle CR, LF, or extra headers into an outbound message."""
    if (not email or "@" not in email or len(email) > 255
            or any(c.isspace() or ord(c) < 32 for c in email)
            or email.count("@") != 1):
        raise UserError("Enter a valid email address.")


def invite_user(db, provider: EmailProvider, *, email: str, role: str,
                invited_by: User, base_url: str) -> tuple[User, str]:
    """Create an invited user and send the invitation email.
    Returns (user, raw_token). The raw token exists only in the email."""
    email = normalize_email(email)
    validate_email_address(email)
    if db.query(User).filter_by(email=email).one_or_none():
        raise UserError("A user with that email already exists.")
    user = User(email=email, role=role, status="invited",
                invited_by_id=invited_by.id)
    db.add(user)
    db.flush()
    raw = security.issue_token(db, user, "invite")
    link = f"{base_url}/auth/accept/{raw}"
    message = Message(
        user_id=user.id, kind="invitation",
        subject="You are invited to Manors.ai BuilderSim",
        body=(f"You have been invited to Manors.ai BuilderSim.\n\n"
              f"Open this link to verify your email and set a password:\n"
              f"{link}\n\nThe link is single-use and expires in 7 days."),
        created_by_id=invited_by.id,
    )
    db.add(message)
    db.flush()
    deliver(db, provider, to=email, subject=message.subject,
            template="invitation", body=message.body, message_id=message.id)
    return user, raw


def resend_invitation(db, provider: EmailProvider, *, user: User,
                      invited_by: User, base_url: str) -> str:
    if user.status != "invited":
        raise UserError("Only a pending invitation can be resent.")
    raw = security.issue_token(db, user, "invite")  # revokes prior links
    link = f"{base_url}/auth/accept/{raw}"
    body = (f"Your Manors.ai BuilderSim invitation was resent.\n\n"
            f"Open this link to verify your email and set a password:\n"
            f"{link}\n\nEarlier links no longer work. Expires in 7 days.")
    message = Message(user_id=user.id, kind="invitation",
                      subject="Your invitation (resent)", body=body,
                      created_by_id=invited_by.id)
    db.add(message)
    db.flush()
    deliver(db, provider, to=user.email, subject=message.subject,
            template="invitation", body=body, message_id=message.id)
    return raw


def revoke_invitation(db, user: User) -> None:
    if user.status != "invited":
        raise UserError("Only a pending invitation can be revoked.")
    now = utcnow()
    for token in user.tokens:
        if token.consumed_at is None and token.revoked_at is None:
            token.revoked_at = now
    user.status = "disabled"
    user.disabled_at = now


def accept_invitation(db, raw_token: str, password: str) -> User | None:
    """Consume the invite token, verify the email, set the password,
    activate the account. Single use; returns None on any invalid token."""
    if len(password) < 10:
        raise UserError("Use at least 10 characters.")
    user = security.consume_token(db, raw_token, "invite")
    if user is None or user.status != "invited":
        return None
    user.password_hash = security.hash_password(password)
    user.status = "active"
    user.verified_at = utcnow()
    return user


def _send_verification(db, provider: EmailProvider, user: User, raw: str,
                       base_url: str):
    link = f"{base_url}/auth/verify/{raw}"
    body = (f"Welcome to Manors.ai BuilderSim.\n\n"
            f"Someone (hopefully you) created an account with this email "
            f"address. Open this link to verify your email and activate "
            f"the account:\n{link}\n\n"
            f"The link is single-use and expires in 2 days. If you did not "
            f"create this account, you can safely ignore this email; the "
            f"account cannot be used without this verification.")
    # No Message row: messages are the admin-to-user audit trail, and this
    # is a system email. The EmailEvent is the honest record (and what the
    # development outbox renders).
    return deliver(db, provider, to=user.email, subject="Verify your email",
                   template="verification", body=body)


def self_register(db, provider: EmailProvider, *, email: str, password: str,
                  confirm: str, base_url: str):
    """Public self-service signup. Creates a pending END-USER account that
    cannot log in until the emailed verification link is opened. The role
    is fixed here on the server; nothing the browser sends can change it.

    Enumeration-safe by contract: validation problems raise UserError, but
    an already-taken email returns None and the caller shows the same
    generic response either way. An existing active, disabled, or
    admin-invited account is NEVER modified from this public form. The one
    retry case: a prior SELF-signup that was never verified may be
    re-attempted, replacing its password and verification link, because
    only the true owner of the mailbox can ever activate it."""
    email = normalize_email(email)
    validate_email_address(email)
    if password != confirm:
        raise UserError("Passwords do not match.")
    if len(password) < 10:
        raise UserError("Use at least 10 characters.")
    existing = db.query(User).filter_by(email=email).one_or_none()
    if existing is not None:
        if _is_pending_self_signup(existing):
            existing.password_hash = security.hash_password(password)
            raw = security.issue_token(db, existing, "verify")
            return _send_verification(db, provider, existing, raw, base_url)
        return None
    user = User(email=email, role="end_user", status="invited",
                password_hash=security.hash_password(password))
    db.add(user)
    db.flush()
    raw = security.issue_token(db, user, "verify")
    return _send_verification(db, provider, user, raw, base_url)


def _is_pending_self_signup(user: User) -> bool:
    """A self-registered account awaiting verification: end user, still
    invited-status, and the password was already chosen at signup (which
    is what distinguishes it from an admin-invited pending account)."""
    return (user.role == "end_user" and user.status == "invited"
            and user.password_hash is not None)


def resend_verification(db, provider: EmailProvider, *, email: str,
                        base_url: str):
    """Re-send the verification link for a pending SELF-signup account.
    Anything else (active, disabled, admin, admin-invited, unknown) does
    nothing; the caller shows the same generic response either way. The
    new link revokes every prior one (newest wins)."""
    email = normalize_email(email)
    try:
        validate_email_address(email)
    except UserError:
        return None
    user = db.query(User).filter_by(email=email).one_or_none()
    if user is None or not _is_pending_self_signup(user):
        return None
    raw = security.issue_token(db, user, "verify")
    return _send_verification(db, provider, user, raw, base_url)


def complete_email_verification(db, raw_token: str) -> User | None:
    """Consume a self-signup verification token and activate the account.
    Only a pending end-user account with a password already set qualifies;
    anything else (wrong purpose, expired, replayed, revoked, or a token
    somehow pointing at a different kind of account) returns None."""
    user = security.consume_token(db, raw_token, "verify")
    if (user is None or user.status != "invited"
            or user.role != "end_user" or not user.password_hash):
        return None
    user.status = "active"
    user.verified_at = utcnow()
    return user


def authenticate(db, email: str, password: str) -> User | None:
    """Generic failure semantics: the caller learns valid/invalid, never
    which part failed or whether the account exists."""
    email = normalize_email(email)
    user = db.query(User).filter_by(email=email).one_or_none()
    if not security.throttle_check(db, user):
        return None
    if (user is None or user.status != "active"
            or not user.password_hash
            or not security.verify_password(user.password_hash, password)):
        security.record_login_failure(db, user)
        return None
    security.record_login_success(user)
    return user


def start_password_reset(db, provider: EmailProvider, *, email: str,
                         base_url: str) -> None:
    """Always succeeds from the caller's perspective (no enumeration)."""
    email = normalize_email(email)
    user = db.query(User).filter_by(email=email).one_or_none()
    if user is None or user.status != "active":
        return
    raw = security.issue_token(db, user, "reset")
    link = f"{base_url}/auth/reset/{raw}"
    body = (f"A password reset was requested for your Manors.ai BuilderSim "
            f"account.\n\nSet a new password here:\n{link}\n\n"
            f"The link is single-use and expires in 2 hours. If you did not "
            f"request this, you can ignore this email.")
    message = Message(user_id=user.id, kind="password_reset",
                      subject="Password reset", body=body)
    db.add(message)
    db.flush()
    deliver(db, provider, to=user.email, subject=message.subject,
            template="password_reset", body=body, message_id=message.id)


def notify_password_changed(db, provider: EmailProvider, user: User) -> None:
    """Account-security notice after a password actually changed. Never
    contains the password; recorded honestly as an EmailEvent (system
    email, so no admin Message row)."""
    body = ("The password for your Manors.ai BuilderSim account was just "
            "changed and every other signed-in session was logged out.\n\n"
            "If you made this change, no action is needed. If you did NOT, "
            "use Forgot password to take back control, or contact your "
            "administrator.")
    deliver(db, provider, to=user.email, subject="Your password was changed",
            template="password_changed", body=body)


def complete_password_reset(db, raw_token: str, password: str) -> User | None:
    if len(password) < 10:
        raise UserError("Use at least 10 characters.")
    user = security.consume_token(db, raw_token, "reset")
    if user is None or user.status != "active":
        return None
    user.password_hash = security.hash_password(password)
    user.session_epoch += 1  # invalidate every outstanding session
    return user


def delete_own_account(db, provider: EmailProvider, *, user: User,
                       password: str, confirmed: bool) -> None:
    """Self-service END-USER account deletion: deactivate and ANONYMIZE
    the login identity rather than hard-deleting the row.

    Why not DELETE: messages.user_id is ON DELETE CASCADE (a hard delete
    would silently erase the contractor's message audit trail) and jobs,
    actuals, and capture sessions reference the user for business
    history. Tombstoning the row removes the personal identifier (the
    email) and all access while every business record stays consistent.

    Effects: confirmation email to the real address first, then all live
    tokens revoked, email replaced with a tombstone, password hash
    cleared, status disabled, and every session invalidated. Jobs,
    messages, and past email_events are retained (email_events keep the
    honest record of what was actually sent)."""
    if user.role != "end_user":
        raise UserError("Only customer accounts can be deleted here.")
    if not confirmed:
        raise UserError("Tick the confirmation box to delete your account.")
    if (not user.password_hash
            or not security.verify_password(user.password_hash, password)):
        raise UserError("That password is not correct.")
    deliver(db, provider, to=user.email,
            subject="Your Manors.ai account was deleted",
            template="account_deleted",
            body=("Your Manors.ai BuilderSim account was deleted at your "
                  "request. You can no longer log in, and your email "
                  "address has been removed from the account.\n\n"
                  "Project records held by your contractor are retained "
                  "for their business history.\n\n"
                  "If you did not request this, contact your contractor."))
    now = utcnow()
    for token in user.tokens:
        if token.consumed_at is None and token.revoked_at is None:
            token.revoked_at = now
    user.email = f"deleted-{user.public_id}@account.invalid"
    user.password_hash = None
    user.status = "disabled"
    user.disabled_at = now
    user.session_epoch += 1


def disable_user(db, user: User) -> None:
    user.status = "disabled"
    user.disabled_at = utcnow()
    user.session_epoch += 1


def reactivate_user(db, user: User) -> None:
    if user.password_hash:
        user.status = "active"
        user.disabled_at = None
    else:
        user.status = "invited"
        user.disabled_at = None


MAX_CUSTOMER_MESSAGE = 4000


def send_customer_message(db, *, user: User, body: str,
                          job: Job | None = None) -> Message:
    """A customer writes to their contractor. The sender is ALWAYS the
    authenticated customer (created_by_id == user_id is the direction
    marker); nothing from the form can change attribution. No email is
    generated: the contractor reads it in Communications and on the
    user's page (an admin notification email is a documented future
    enhancement, which also rules out any recursion with the existing
    admin-to-customer email)."""
    if user.role != "end_user":
        raise UserError("Only customer accounts can send messages here.")
    body = (body or "").strip()
    if not body:
        raise UserError("Write a message first.")
    if len(body) > MAX_CUSTOMER_MESSAGE:
        raise UserError("Keep messages under 4,000 characters.")
    message = Message(user_id=user.id, job_id=job.id if job else None,
                      kind="custom", subject="", body=body,
                      created_by_id=user.id)
    db.add(message)
    db.flush()
    return message


def send_admin_message(db, provider: EmailProvider, *, user: User,
                       admin: User, subject: str, body: str,
                       kind: str = "custom", job: Job | None = None) -> Message:
    if not subject.strip() or not body.strip():
        raise UserError("Subject and message are both required.")
    message = Message(
        user_id=user.id, job_id=job.id if job else None, kind=kind,
        subject=subject.strip(), body=body, created_by_id=admin.id,
    )
    db.add(message)
    db.flush()
    deliver(db, provider, to=user.email, subject=message.subject,
            template=kind, body=body, message_id=message.id)
    return message
