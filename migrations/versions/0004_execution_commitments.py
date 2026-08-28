"""Add explicit DR reference-plan marker.

Revision ID: 0004_execution_commitments
Revises: 0003_device_parameter_versions
Create Date: 2026-08-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_execution_commitments"
down_revision: str | None = "0003_device_parameter_versions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dispatch_plans",
        sa.Column("is_dr_reference", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index(
        "ix_dispatch_plans_is_dr_reference", "dispatch_plans", ["is_dr_reference"]
    )


def downgrade() -> None:
    op.drop_index("ix_dispatch_plans_is_dr_reference", table_name="dispatch_plans")
    op.drop_column("dispatch_plans", "is_dr_reference")
