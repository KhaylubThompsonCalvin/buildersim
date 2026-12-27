"""draft reviews: what the contractor kept, removed, and changed in each AI draft

Revision ID: c6e8a1b3d5f7
Revises: b5d7f9a1c3e2
Create Date: 2026-12-26 21:30:00

Adds one table (AI accuracy rule); the downgrade removes exactly it.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'c6e8a1b3d5f7'
down_revision = 'b5d7f9a1c3e2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('draft_reviews',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=True),
    sa.Column('drafted', sa.Integer(), nullable=False),
    sa.Column('kept', sa.Integer(), nullable=False),
    sa.Column('removed', sa.Integer(), nullable=False),
    sa.Column('sizes_changed', sa.Integer(), nullable=False),
    sa.Column('questions', sa.Integer(), nullable=False),
    sa.Column('detail_json', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('draft_reviews')
