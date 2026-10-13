"""tier 1: work item input sources and proposal approvals

Additive only: one nullable column on work_items and one new table. The
downgrade removes exactly these, so earlier revisions are unaffected.

Revision ID: 3a9e1c7d5b20
Revises: 10deb2c5bab1
Create Date: 2026-10-12 19:30:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '3a9e1c7d5b20'
down_revision = '10deb2c5bab1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('work_items', schema=None) as batch_op:
        batch_op.add_column(sa.Column('input_sources_json', sa.Text(), nullable=True))

    op.create_table('proposal_approvals',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('revision_number', sa.Integer(), nullable=False),
    sa.Column('total', sa.String(length=32), nullable=True),
    sa.Column('signer_user_id', sa.Integer(), nullable=True),
    sa.Column('signer_name', sa.String(length=128), nullable=False),
    sa.Column('approved_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['signer_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('public_id')
    )
    with op.batch_alter_table('proposal_approvals', schema=None) as batch_op:
        batch_op.create_index('ix_proposal_approvals_job', ['job_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('proposal_approvals', schema=None) as batch_op:
        batch_op.drop_index('ix_proposal_approvals_job')
    op.drop_table('proposal_approvals')

    with op.batch_alter_table('work_items', schema=None) as batch_op:
        batch_op.drop_column('input_sources_json')
