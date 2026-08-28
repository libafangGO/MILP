"""Add append-only effective-dated device parameter versions.

Revision ID: 0003_device_parameter_versions
Revises: 0002_widen_telemetry_source
Create Date: 2026-08-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_device_parameter_versions"
down_revision: str | None = "0002_widen_telemetry_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "device_parameter_versions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("park_id", sa.String(64), sa.ForeignKey("parks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("storage_spec", sa.JSON, nullable=False),
        sa.Column("grid_connection", sa.JSON, nullable=False),
        sa.UniqueConstraint("park_id", "version", name="uq_device_parameter_versions_park_version"),
    )
    op.create_index("ix_device_parameter_versions_park_id", "device_parameter_versions", ["park_id"])
    op.create_index("ix_device_parameter_versions_effective_from", "device_parameter_versions", ["effective_from"])


def downgrade() -> None:
    op.drop_index("ix_device_parameter_versions_effective_from", table_name="device_parameter_versions")
    op.drop_index("ix_device_parameter_versions_park_id", table_name="device_parameter_versions")
    op.drop_table("device_parameter_versions")
