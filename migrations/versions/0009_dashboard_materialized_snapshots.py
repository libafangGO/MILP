"""Materialize dashboard benefit and energy statistics snapshots."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_dashboard_snapshots"
down_revision: str | None = "0008_cny_tariff_unification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dashboard_benefit_snapshots",
        sa.Column("id", sa.String(length=128), nullable=False),
        sa.Column("park_id", sa.String(length=64), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("plan_id", sa.String(length=64), nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column("objective_profile", sa.String(length=32), nullable=False),
        sa.Column("gross_benefit_yuan", sa.Float(), nullable=False),
        sa.Column("degradation_cost_yuan", sa.Float(), nullable=False),
        sa.Column("net_benefit_yuan", sa.Float(), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["park_id"], ["parks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("park_id", "period_start", name="uq_dashboard_benefit_snapshot_day"),
    )
    op.create_index(
        "ix_dashboard_benefit_snapshot_park_day",
        "dashboard_benefit_snapshots",
        ["park_id", "period_start"],
    )
    op.create_table(
        "energy_statistics_snapshots",
        sa.Column("id", sa.String(length=160), nullable=False),
        sa.Column("park_id", sa.String(length=64), nullable=False),
        sa.Column("period", sa.String(length=16), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("load_kwh", sa.Float(), nullable=False),
        sa.Column("pv_generation_kwh", sa.Float(), nullable=False),
        sa.Column("grid_import_kwh", sa.Float(), nullable=False),
        sa.Column("grid_export_kwh", sa.Float(), nullable=False),
        sa.Column("storage_charge_kwh", sa.Float(), nullable=False),
        sa.Column("storage_discharge_kwh", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["park_id"], ["parks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "park_id",
            "period",
            "period_start",
            name="uq_energy_statistics_snapshot_period",
        ),
    )
    op.create_index(
        "ix_energy_statistics_snapshot_lookup",
        "energy_statistics_snapshots",
        ["park_id", "period", "period_start"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_energy_statistics_snapshot_lookup",
        table_name="energy_statistics_snapshots",
    )
    op.drop_table("energy_statistics_snapshots")
    op.drop_index(
        "ix_dashboard_benefit_snapshot_park_day",
        table_name="dashboard_benefit_snapshots",
    )
    op.drop_table("dashboard_benefit_snapshots")
