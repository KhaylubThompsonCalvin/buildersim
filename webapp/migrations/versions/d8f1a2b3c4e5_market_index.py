"""market index observations

Revision ID: d8f1a2b3c4e5
Revises: c4e8a2d6f0b1
Create Date: 2026-10-14 06:40:00

Adds one table; the downgrade removes exactly that table and its index.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'd8f1a2b3c4e5'
down_revision = 'c4e8a2d6f0b1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('market_index_observations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('series_id', sa.String(length=32), nullable=False),
    sa.Column('observation_date', sa.Date(), nullable=False),
    sa.Column('value', sa.String(length=32), nullable=False),
    sa.Column('source', sa.String(length=64), nullable=False),
    sa.Column('source_url', sa.String(length=255), nullable=True),
    sa.Column('file_name', sa.String(length=80), nullable=True),
    sa.Column('file_sha256', sa.String(length=64), nullable=True),
    sa.Column('imported_by_id', sa.Integer(), nullable=True),
    sa.Column('imported_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['imported_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('series_id', 'observation_date', name='uq_market_index_series_date')
    )
    op.create_index('ix_market_index_series', 'market_index_observations', ['series_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_market_index_series', table_name='market_index_observations')
    op.drop_table('market_index_observations')
