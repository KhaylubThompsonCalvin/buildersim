"""Alembic integration used by the app factory, CLI, and tests."""
from __future__ import annotations

import pathlib

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def alembic_config(database_path: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "webapp" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return cfg


def head_revision(database_path: str) -> str | None:
    script = ScriptDirectory.from_config(alembic_config(database_path))
    return script.get_current_head()


def current_revision(database_path: str) -> str | None:
    engine = create_engine(f"sqlite:///{database_path}")
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()


def upgrade_to_head(database_path: str) -> None:
    command.upgrade(alembic_config(database_path), "head")


def downgrade_to_base(database_path: str) -> None:
    command.downgrade(alembic_config(database_path), "base")
