"""SQLAlchemy 2.x database core.

- SQLite file lives in instance/ (path supplied by the app factory).
- Foreign keys are enforced on EVERY connection via PRAGMA; SQLite ships
  with them off, and the schema's integrity rules assume they are on.
- The engine/ package never imports this module; the database wraps the
  domain engine, never the reverse (tests/test_architecture.py).
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    """Naive UTC timestamp: consistent, comparable SQLite storage."""
    return datetime.now(UTC).replace(tzinfo=None)


#: The business's own time zone (owner report 2026-10-20: Today showed Wednesday on Tuesday evening because
#: "today" came from UTC). Storage stays naive UTC; every business date and every time shown uses this zone.
DEFAULT_TIMEZONE = "America/Los_Angeles"


def business_tz():
    import os
    from zoneinfo import ZoneInfo
    name = os.environ.get("BUILDERSIM_TIMEZONE") or DEFAULT_TIMEZONE
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo(DEFAULT_TIMEZONE)


def to_local(dt: datetime | None) -> datetime | None:
    """A stored naive-UTC timestamp as an aware datetime in the business time zone."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(business_tz())


def local_date(dt: datetime | None = None):
    """The business's calendar date for a naive-UTC timestamp (default: now)."""
    return to_local(dt if dt is not None else utcnow()).date()


def short_day(d, today=None, year: bool = False) -> str:
    """'Oct 17' this year, 'Oct 17, 2025' otherwise (or always, with year=True). A datetime is a stored UTC
    timestamp and becomes the business day first; a plain date is already a business date."""
    if d is None or d == "":
        return ""
    if isinstance(d, datetime):
        d = local_date(d)
    text = f"{d:%b} {d.day}"
    return f"{text}, {d.year}" if year or d.year != (today or local_date()).year else text


def make_engine(database_path: str) -> Engine:
    engine = create_engine(
        f"sqlite:///{database_path}",
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enforce_foreign_keys(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, future=True, expire_on_commit=False)
