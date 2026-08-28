"""Persist storage charge/discharge start accounting."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_start_cost_breakdown"
down_revision: str | None = "0009_dashboard_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "benefit_results",
        sa.Column("charge_start_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "benefit_results",
        sa.Column("discharge_start_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "benefit_results",
        sa.Column("charge_start_cost_yuan", sa.Float(), nullable=False, server_default="0"),
    )
    op.add_column(
        "benefit_results",
        sa.Column("discharge_start_cost_yuan", sa.Float(), nullable=False, server_default="0"),
    )
    op.add_column(
        "benefit_results",
        sa.Column("storage_start_cost_yuan", sa.Float(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("benefit_results", "storage_start_cost_yuan")
    op.drop_column("benefit_results", "discharge_start_cost_yuan")
    op.drop_column("benefit_results", "charge_start_cost_yuan")
    op.drop_column("benefit_results", "discharge_start_count")
    op.drop_column("benefit_results", "charge_start_count")
