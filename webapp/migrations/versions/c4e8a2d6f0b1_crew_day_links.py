"""crew day links, step checks, time entries, job issues

Revision ID: c4e8a2d6f0b1
Revises: b7d2e4f1a9c3
Create Date: 2026-10-12 20:00:00

Adds four tables and one nullable column (job_photos.crew_link_id); the
downgrade removes exactly these.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'c4e8a2d6f0b1'
down_revision = 'b7d2e4f1a9c3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('crew_links',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('crew_member_id', sa.Integer(), nullable=False),
    sa.Column('secret_hash', sa.String(length=64), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('revoked_at', sa.DateTime(), nullable=True),
    sa.Column('last_used_at', sa.DateTime(), nullable=True),
    sa.Column('use_count', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['crew_member_id'], ['crew_members.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('public_id'),
    sa.UniqueConstraint('secret_hash')
    )
    op.create_index('ix_crew_links_member', 'crew_links', ['crew_member_id'], unique=False)
    op.create_table('step_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('work_item_uuid', sa.String(length=36), nullable=False),
    sa.Column('step_index', sa.Integer(), nullable=False),
    sa.Column('crew_member_id', sa.Integer(), nullable=True),
    sa.Column('checked_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['crew_member_id'], ['crew_members.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'work_item_uuid', 'step_index', name='uq_step_checks_step')
    )
    op.create_table('time_entries',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('crew_member_id', sa.Integer(), nullable=False),
    sa.Column('started_at', sa.DateTime(), nullable=False),
    sa.Column('ended_at', sa.DateTime(), nullable=True),
    sa.Column('hours', sa.String(length=16), nullable=True),
    sa.Column('actual_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['actual_id'], ['actuals.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['crew_member_id'], ['crew_members.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_time_entries_job', 'time_entries', ['job_id'], unique=False)
    with op.batch_alter_table('job_photos') as batch:
        batch.add_column(sa.Column('crew_link_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_job_photos_crew_link_id_crew_links', 'crew_links',
                                 ['crew_link_id'], ['id'], ondelete='SET NULL')
    op.create_table('job_issues',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('crew_member_id', sa.Integer(), nullable=True),
    sa.Column('note', sa.String(length=500), nullable=False),
    sa.Column('photo_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('resolved_at', sa.DateTime(), nullable=True),
    sa.CheckConstraint("status IN ('open', 'resolved')", name='job_issues_status'),
    sa.ForeignKeyConstraint(['crew_member_id'], ['crew_members.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['photo_id'], ['job_photos.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('public_id')
    )
    op.create_index('ix_job_issues_job', 'job_issues', ['job_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_job_issues_job', table_name='job_issues')
    op.drop_table('job_issues')
    with op.batch_alter_table('job_photos') as batch:
        batch.drop_constraint('fk_job_photos_crew_link_id_crew_links', type_='foreignkey')
        batch.drop_column('crew_link_id')
    op.drop_index('ix_time_entries_job', table_name='time_entries')
    op.drop_table('time_entries')
    op.drop_table('step_checks')
    op.drop_index('ix_crew_links_member', table_name='crew_links')
    op.drop_table('crew_links')
