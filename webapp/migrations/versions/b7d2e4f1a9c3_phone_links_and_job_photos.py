"""phone links and job photos

Revision ID: b7d2e4f1a9c3
Revises: 3a9e1c7d5b20
Create Date: 2026-10-12 19:20:00

Adds two tables only (phone capture links and job photos); the downgrade
removes exactly these, so earlier revisions are unaffected.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'b7d2e4f1a9c3'
down_revision = '3a9e1c7d5b20'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('phone_links',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('secret_hash', sa.String(length=64), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('revoked_at', sa.DateTime(), nullable=True),
    sa.Column('last_used_at', sa.DateTime(), nullable=True),
    sa.Column('use_count', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('public_id'),
    sa.UniqueConstraint('secret_hash')
    )
    op.create_index('ix_phone_links_job', 'phone_links', ['job_id'], unique=False)
    op.create_table('job_photos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('phone_link_id', sa.Integer(), nullable=True),
    sa.Column('caption', sa.String(length=140), nullable=True),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['phone_link_id'], ['phone_links.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('public_id')
    )
    op.create_index('ix_job_photos_job', 'job_photos', ['job_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_job_photos_job', table_name='job_photos')
    op.drop_table('job_photos')
    op.drop_index('ix_phone_links_job', table_name='phone_links')
    op.drop_table('phone_links')
