"""measure checks: photo measurements checked against a tape

Revision ID: b5d7f9a1c3e2
Revises: e3a7c9b1d5f2
Create Date: 2026-10-15 23:50:00

Adds one table; the downgrade removes exactly that table.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'b5d7f9a1c3e2'
down_revision = 'e3a7c9b1d5f2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('measure_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=True),
    sa.Column('measurement_key', sa.String(length=64), nullable=False),
    sa.Column('label', sa.String(length=255), nullable=False),
    sa.Column('method', sa.String(length=24), nullable=False),
    sa.Column('photo_value', sa.String(length=32), nullable=False),
    sa.Column('tape_value', sa.String(length=32), nullable=False),
    sa.Column('unit', sa.String(length=16), nullable=False),
    sa.Column('error', sa.String(length=32), nullable=False),
    sa.Column('error_pct', sa.String(length=32), nullable=False),
    sa.Column('confidence', sa.String(length=8), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('measure_checks')
