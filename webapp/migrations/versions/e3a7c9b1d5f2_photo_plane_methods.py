"""photo plane measurement methods

Revision ID: e3a7c9b1d5f2
Revises: a8d3f5c7e9b1
Create Date: 2026-10-14 21:00:00

Adds the methods photo_marker_plane (printed ChArUco board found
automatically) and photo_reference_taps (four tapped reference corners), and
the provider type photo_plane. Photo measurements were filed as
rgb_metric_depth before; that value stays allowed so old rows remain valid.
The downgrade maps the new values back to rgb_metric_depth (the label they
had before) and restores the old CHECK constraints.
"""
from __future__ import annotations

from alembic import op


revision = 'e3a7c9b1d5f2'
down_revision = 'a8d3f5c7e9b1'
branch_labels = None
depends_on = None

OLD_METHODS = ("manual", "laser", "lidar_roomplan", "arcore_depth",
               "rgb_metric_depth", "imported_plan")
NEW_METHODS = OLD_METHODS + ("photo_marker_plane", "photo_reference_taps")
OLD_TYPES = ("manual", "laser", "lidar_roomplan", "arcore_depth",
             "rgb_metric_depth", "imported_plan", "external_device", "simulated")
NEW_TYPES = OLD_TYPES + ("photo_plane",)


def _set_checks(methods, types) -> None:
    with op.batch_alter_table('measurements', schema=None) as batch_op:
        batch_op.drop_constraint('measurements_method', type_='check')
        batch_op.create_check_constraint('measurements_method', f"method IN {methods!r}")
    with op.batch_alter_table('capture_sessions', schema=None) as batch_op:
        batch_op.drop_constraint('capture_sessions_provider_type', type_='check')
        batch_op.create_check_constraint('capture_sessions_provider_type',
                                         f"provider_type IN {types!r}")


def upgrade() -> None:
    _set_checks(NEW_METHODS, NEW_TYPES)


def downgrade() -> None:
    op.execute("UPDATE measurements SET method = 'rgb_metric_depth' "
               "WHERE method IN ('photo_marker_plane', 'photo_reference_taps')")
    op.execute("UPDATE capture_sessions SET provider_type = 'rgb_metric_depth' "
               "WHERE provider_type = 'photo_plane'")
    _set_checks(OLD_METHODS, OLD_TYPES)
