"""change orders

Revision ID: e3a7c1b9d2f4
Revises: d8f1a2b3c4e5
Create Date: 2026-10-15 20:30:00

Adds one table (brother pilot slice 3); the downgrade removes exactly that table and its index.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'e3a7c1b9d2f4'
down_revision = 'd8f1a2b3c4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('change_orders',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('from_revision', sa.Integer(), nullable=False),
    sa.Column('to_revision', sa.Integer(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('delta', sa.String(length=32), nullable=False),
    sa.Column('lines_json', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('decided_at', sa.DateTime(), nullable=True),
    sa.Column('signer_user_id', sa.Integer(), nullable=True),
    sa.Column('signer_name', sa.String(length=128), nullable=True),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['signer_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'number', name='uq_change_orders_job_number'),
    sa.UniqueConstraint('public_id')
    )
    with op.batch_alter_table('change_orders', schema=None) as batch_op:
        batch_op.create_index('ix_change_orders_job', ['job_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('change_orders', schema=None) as batch_op:
        batch_op.drop_index('ix_change_orders_job')
    op.drop_table('change_orders')
