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
