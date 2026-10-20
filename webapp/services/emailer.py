"""Email delivery behind a provider abstraction.

Providers implement one method and report HONESTLY: an email's recorded
status is what the provider actually did (queued / sent / failed), never an
invented delivery confirmation.

- OutboxProvider (development/tests): no external mail ever leaves the
  machine; "sent" means "stored in the development outbox". The admin-only
  dev outbox page renders these events.
- SmtpProvider (production): real SMTP submission; credentials come from
  environment variables only and are never persisted in email records.
"""
from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Protocol

from webapp.db import utcnow
from webapp.models import EmailEvent


class EmailProvider(Protocol):
    name: str

    def send(self, to: str, subject: str, body: str) -> tuple[str, str | None]:
        """Return (status, error): status in {'sent', 'failed'}."""


class OutboxProvider:
    """Development/test provider. Nothing leaves the machine."""

    name = "outbox"

    def send(self, to: str, subject: str, body: str) -> tuple[str, str | None]:
        return "sent", None


class SmtpProvider:
    name = "smtp"

    def __init__(self, host: str, port: int, username: str | None,
                 password: str | None, sender: str, use_tls: bool = True,
                 sender_name: str | None = None) -> None:
        self.host, self.port = host, port
        self.username, self.password = username, password
        self.sender, self.use_tls = sender, use_tls
        self.sender_name = sender_name

    def build_message(self, to: str, subject: str, body: str) -> EmailMessage:
        msg = EmailMessage()
        if self.sender_name:
            from email.headerregistry import Address
            local, _sep, domain = self.sender.rpartition("@")
            msg["From"] = Address(self.sender_name, local, domain)
        else:
            msg["From"] = self.sender
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        return msg

    def send(self, to: str, subject: str, body: str) -> tuple[str, str | None]:
        try:
            msg = self.build_message(to, subject, body)
        except Exception as exc:  # e.g. header injection attempt refused
            return "failed", f"invalid message envelope: {exc}"
        try:
            with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
                if self.use_tls:
                    smtp.starttls()
                if self.username:
                    smtp.login(self.username, self.password or "")
                smtp.send_message(msg)
            return "sent", None
        except Exception as exc:  # honest failure, recorded verbatim
            return "failed", str(exc)


class FailingProvider:
    """Test double proving failure states are recorded honestly."""

    name = "failing"

    def send(self, to: str, subject: str, body: str) -> tuple[str, str | None]:
        return "failed", "provider rejected the message (test double)"


def deliver(db, provider: EmailProvider, *, to: str, subject: str,
            template: str, body: str, message_id: int | None = None) -> EmailEvent:
    """Record the attempt, call the provider, record the outcome.

    The development outbox IS the recipient's mailbox, so its stored
    bodies keep working links. For any real provider the recipient gets
    the link but the audit record does not: one-time token links are
    redacted before storage, so a database read can never mint one."""
    import re as _re
    stored_body = body
    if provider.name != "outbox":
        stored_body = _re.sub(
            r"(/auth/(?:verify|reset|accept)/)[A-Za-z0-9_\-]+",
            r"\1[redacted]", body)
    event = EmailEvent(
        message_id=message_id, to_email=to, subject=subject,
        template=template, body=stored_body, status="queued",
        provider=provider.name,
    )
    db.add(event)
    db.flush()
    status, error = provider.send(to, subject, body)
    event.status = status
    event.provider_error = error
    if status == "sent":
        event.sent_at = utcnow()
    return event
