"""per-unit invoices

Revision ID: a8d3f5c7e9b1
Revises: f2c6d8a1b3e7
Create Date: 2026-10-16 00:30:00

Adds one table (brother pilot, per-unit invoices); the downgrade removes exactly that table and its index.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'a8d3f5c7e9b1'
down_revision = 'f2c6d8a1b3e7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('invoices',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('unit', sa.String(length=24), nullable=False),
    sa.Column('revision_number', sa.Integer(), nullable=False),
    sa.Column('item_ids_json', sa.Text(), nullable=False),
    sa.Column('lines_json', sa.Text(), nullable=False),
    sa.Column('total', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('issued_on', sa.Date(), nullable=False),
    sa.Column('due_on', sa.Date(), nullable=False),
    sa.Column('paid_on', sa.Date(), nullable=True),
    sa.Column('paid_note', sa.String(length=140), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('number'),
    sa.UniqueConstraint('public_id')
    )
    with op.batch_alter_table('invoices', schema=None) as batch_op:
        batch_op.create_index('ix_invoices_job', ['job_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as batch_op:
        batch_op.drop_index('ix_invoices_job')
    op.drop_table('invoices')
