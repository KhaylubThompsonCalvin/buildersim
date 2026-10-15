"""photo proof: unit and stage on job photos

Revision ID: f2c6d8a1b3e7
Revises: e3a7c1b9d2f4
Create Date: 2026-10-15 23:30:00

Adds two nullable columns (brother pilot, photo proof per unit); the downgrade removes exactly them.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'f2c6d8a1b3e7'
down_revision = 'e3a7c1b9d2f4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('job_photos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('unit', sa.String(length=24), nullable=True))
        batch_op.add_column(sa.Column('stage', sa.String(length=12), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('job_photos', schema=None) as batch_op:
        batch_op.drop_column('stage')
        batch_op.drop_column('unit')
