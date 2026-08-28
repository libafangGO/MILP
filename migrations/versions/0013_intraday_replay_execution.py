"""Persist append-only historical intraday replay execution outcomes."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013_intraday_replay_execution"
down_revision = "0012_execution_request_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intraday_replay_executions",
        sa.Column("intraday_run_id", sa.String(length=64), nullable=False),
        sa.Column("base_plan_id", sa.String(length=64), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("command_kw", sa.Float(), nullable=False),
        sa.Column("start_soc_percent", sa.Float(), nullable=False),
        sa.Column("end_soc_percent", sa.Float(), nullable=False),
        sa.Column("actual_load_kw", sa.Float(), nullable=False),
        sa.Column("actual_pv_kw", sa.Float(), nullable=False),
        sa.Column("grid_import_kw", sa.Float(), nullable=False),
        sa.Column("grid_export_kw", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(
            ["intraday_run_id"], ["intraday_optimization_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["base_plan_id"], ["dispatch_plans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("intraday_run_id", name="pk_intraday_replay_executions"),
    )
    op.create_index(
        "ix_intraday_replay_execution_plan_ts",
        "intraday_replay_executions",
        ["base_plan_id", "ts"],
    )


def downgrade() -> None:
    op.drop_index("ix_intraday_replay_execution_plan_ts", table_name="intraday_replay_executions")
    op.drop_table("intraday_replay_executions")
