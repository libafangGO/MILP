"""Persist immutable intraday rolling optimization runs and proposals."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_intraday_rolling"
down_revision: str | None = "0010_start_cost_breakdown"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "forecast_runs",
        sa.Column("purpose", sa.String(length=16), nullable=False, server_default="DAY_AHEAD"),
    )
    op.add_column(
        "forecast_runs",
        sa.Column("data_cutoff_time", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "forecast_runs",
        sa.Column("base_plan_id", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_forecast_runs_base_plan_id", "forecast_runs", ["base_plan_id"])

    op.create_table(
        "intraday_optimization_runs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("park_id", sa.String(length=64), nullable=False),
        sa.Column("plan_date", sa.Date(), nullable=False),
        sa.Column("base_plan_id", sa.String(length=64), nullable=True),
        sa.Column("snapshot_id", sa.String(length=64), nullable=True),
        sa.Column("issue_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data_cutoff_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("solver", sa.String(length=32), nullable=True),
        sa.Column("solver_version", sa.String(length=64), nullable=True),
        sa.Column("gap", sa.Float(), nullable=True),
        sa.Column("solve_seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("fallback_reason", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["park_id"], ["parks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["base_plan_id"], ["dispatch_plans.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["snapshot_id"], ["snapshots.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("park_id", "issue_time", name="uq_intraday_run_park_issue_time"),
    )
    op.create_index(
        "ix_intraday_run_park_issue_time",
        "intraday_optimization_runs",
        ["park_id", "issue_time"],
    )
    op.create_index(
        "ix_intraday_run_base_plan",
        "intraday_optimization_runs",
        ["base_plan_id"],
    )
    op.create_table(
        "intraday_dispatch_proposal_points",
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("asset_id", sa.String(length=64), nullable=False),
        sa.Column("charge_kw", sa.Float(), nullable=False),
        sa.Column("discharge_kw", sa.Float(), nullable=False),
        sa.Column("planned_soc_percent", sa.Float(), nullable=False),
        sa.Column("grid_import_kw", sa.Float(), nullable=False),
        sa.Column("grid_export_kw", sa.Float(), nullable=False),
        sa.Column("pv_curtail_kw", sa.Float(), nullable=False, server_default="0"),
        sa.Column("dr_kw", sa.Float(), nullable=False, server_default="0"),
        sa.Column("day_ahead_deviation_kw", sa.Float(), nullable=False, server_default="0"),
        sa.Column("reason_codes", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["intraday_optimization_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("run_id", "ts", name="pk_intraday_dispatch_proposal_points"),
    )
    op.create_index(
        "ix_intraday_dispatch_proposal_points_ts",
        "intraday_dispatch_proposal_points",
        ["ts"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_intraday_dispatch_proposal_points_ts",
        table_name="intraday_dispatch_proposal_points",
    )
    op.drop_table("intraday_dispatch_proposal_points")
    op.drop_index("ix_intraday_run_base_plan", table_name="intraday_optimization_runs")
    op.drop_index("ix_intraday_run_park_issue_time", table_name="intraday_optimization_runs")
    op.drop_table("intraday_optimization_runs")
    op.drop_index("ix_forecast_runs_base_plan_id", table_name="forecast_runs")
    op.drop_column("forecast_runs", "base_plan_id")
    op.drop_column("forecast_runs", "data_cutoff_time")
    op.drop_column("forecast_runs", "purpose")
