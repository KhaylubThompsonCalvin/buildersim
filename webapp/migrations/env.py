"""Alembic environment.

Target metadata is the full application schema in webapp.models. SQLite
needs batch mode for most ALTERs, so render_as_batch is on. The database
URL comes from (in order): the BUILDERSIM_DATABASE environment variable,
then alembic.ini's fallback.
"""
from __future__ import annotations

import os

from alembic import context
from sqlalchemy import engine_from_config, pool

from webapp.db import Base
from webapp import models  # noqa: F401  (imports register every table)

config = context.config

env_db = os.environ.get("BUILDERSIM_DATABASE")
if env_db:
    config.set_main_option("sqlalchemy.url", f"sqlite:///{env_db}")

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
