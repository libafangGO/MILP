"""Persist interval-start intraday execution decisions."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_execution_request_source"
down_revision = "0011_intraday_rolling"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intraday_execution_decisions",
        sa.Column("base_plan_id", sa.String(length=64), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("intraday_run_id", sa.String(length=64), nullable=True),
        sa.Column("request_source", sa.String(length=24), nullable=False),
        sa.Column("day_ahead_storage_kw", sa.Float(), nullable=False),
        sa.Column("requested_storage_kw", sa.Float(), nullable=False),
        sa.Column("controller_command_kw", sa.Float(), nullable=False),
        sa.Column("request_execution_deviation_kw", sa.Float(), nullable=False),
        sa.Column("forecast_load_kw", sa.Float(), nullable=False),
        sa.Column("forecast_pv_kw", sa.Float(), nullable=False),
        sa.Column("start_soc_percent", sa.Float(), nullable=False),
        sa.Column("fallback_reason", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(["base_plan_id"], ["dispatch_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["intraday_run_id"], ["intraday_optimization_runs.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("base_plan_id", "ts", name="pk_intraday_execution_decisions"),
    )
    op.create_index(
        "ix_intraday_execution_decisions_run",
        "intraday_execution_decisions",
        ["intraday_run_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_intraday_execution_decisions_run", table_name="intraday_execution_decisions")
    op.drop_table("intraday_execution_decisions")
