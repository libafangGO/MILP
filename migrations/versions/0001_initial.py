"""初始表结构：主数据、电价、时序

Revision ID: 0001_initial
Revises:
Create Date: 2026-08-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "parks",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Shanghai"),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
    )

    op.create_table(
        "grid_connections",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "park_id",
            sa.String(64),
            sa.ForeignKey("parks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("capacity_kw", sa.Float, nullable=False),
        sa.Column("export_limit_kw", sa.Float, nullable=False),
    )

    op.create_table(
        "assets",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "park_id",
            sa.String(64),
            sa.ForeignKey("parks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("rated_power_kw", sa.Float, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="NORMAL"),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "storage_specs",
        sa.Column(
            "asset_id",
            sa.String(64),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("capacity_kwh", sa.Float, nullable=False),
        sa.Column("soc_min_percent", sa.Float, nullable=False),
        sa.Column("soc_max_percent", sa.Float, nullable=False),
        sa.Column("eta_charge", sa.Float, nullable=False),
        sa.Column("eta_discharge", sa.Float, nullable=False),
        sa.Column("max_charge_kw", sa.Float, nullable=False),
        sa.Column("max_discharge_kw", sa.Float, nullable=False),
        sa.Column("degradation_cost_per_kwh", sa.Float, nullable=False),
    )

    op.create_table(
        "pv_specs",
        sa.Column(
            "asset_id",
            sa.String(64),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("installed_kwp", sa.Float, nullable=False),
        sa.Column("inverter_limit_kw", sa.Float, nullable=False),
    )

    op.create_table(
        "meter_points",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "asset_id",
            sa.String(64),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("metric", sa.String(64), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("external_code", sa.String(128), nullable=True),
        sa.UniqueConstraint("external_code", name="uq_meter_points_external_code"),
    )

    op.create_table(
        "tariff_plans",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "park_id",
            sa.String(64),
            sa.ForeignKey("parks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("export_price_yuan_per_kwh", sa.Float, nullable=False),
        sa.Column("is_demo", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("effective_to", sa.Date, nullable=True),
        sa.Column("source", sa.String(16), nullable=False, server_default="SEED"),
    )

    op.create_table(
        "tariff_periods",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "plan_id",
            sa.String(64),
            sa.ForeignKey("tariff_plans.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("label", sa.String(16), nullable=False),
        sa.Column("start_time", sa.Time, nullable=False),
        sa.Column("end_time", sa.Time, nullable=False),
        sa.Column("price_yuan_per_kwh", sa.Float, nullable=False),
        sa.Column("season", sa.String(32), nullable=True),
    )

    op.create_table(
        "scenarios",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("description", sa.String(512), nullable=False, server_default=""),
        sa.Column("is_builtin", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("seed", sa.Integer, nullable=False),
        sa.Column("parameters", sa.JSON, nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_from", sa.String(64), nullable=True),
    )

    op.create_table(
        "forecast_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "park_id",
            sa.String(64),
            sa.ForeignKey("parks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("target", sa.String(16), nullable=False, index=True),
        sa.Column("issue_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("horizon_start", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("horizon_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interval_minutes", sa.Integer, nullable=False, server_default="15"),
        sa.Column("model_name", sa.String(64), nullable=False),
        sa.Column("model_version", sa.String(32), nullable=False),
        sa.Column("baseline_model", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("metrics", sa.JSON, nullable=False),
        sa.Column("metrics_baseline", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "forecast_points",
        sa.Column(
            "run_id",
            sa.String(64),
            sa.ForeignKey("forecast_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("p50", sa.Float, nullable=False),
        sa.Column("p10", sa.Float, nullable=True),
        sa.Column("p90", sa.Float, nullable=True),
        sa.Column("confidence", sa.String(16), nullable=False),
        sa.Column("confidence_score", sa.Float, nullable=False),
        sa.PrimaryKeyConstraint("run_id", "ts", name="pk_forecast_points"),
    )
    op.create_index("ix_forecast_points_ts", "forecast_points", ["ts"])

    op.create_table(
        "snapshots",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "park_id",
            sa.String(64),
            sa.ForeignKey("parks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sim_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checksum", sa.String(128), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
    )

    op.create_table(
        "optimization_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "snapshot_id",
            sa.String(64),
            sa.ForeignKey("snapshots.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "park_id",
            sa.String(64),
            sa.ForeignKey("parks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("objective_profile", sa.String(32), nullable=False),
        sa.Column("solver", sa.String(32), nullable=False),
        sa.Column("solver_version", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, index=True),
        sa.Column("gap", sa.Float, nullable=True),
        sa.Column("solve_seconds", sa.Float, nullable=False),
        sa.Column("code_version", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("infeasibility_diagnosis", sa.JSON, nullable=True),
    )

    op.create_table(
        "dispatch_plans",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(64),
            sa.ForeignKey("optimization_runs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "park_id",
            sa.String(64),
            sa.ForeignKey("parks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("plan_date", sa.Date, nullable=False, index=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("status", sa.String(32), nullable=False, index=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("park_id", "plan_date", "version", name="uq_dispatch_plan_version"),
    )

    op.create_table(
        "dispatch_points",
        sa.Column(
            "plan_id",
            sa.String(64),
            sa.ForeignKey("dispatch_plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("asset_id", sa.String(64), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("charge_kw", sa.Float, nullable=False),
        sa.Column("discharge_kw", sa.Float, nullable=False),
        sa.Column("planned_soc_percent", sa.Float, nullable=False),
        sa.Column("grid_import_kw", sa.Float, nullable=False),
        sa.Column("grid_export_kw", sa.Float, nullable=False),
        sa.Column("pv_curtail_kw", sa.Float, nullable=False, server_default="0"),
        sa.Column("dr_kw", sa.Float, nullable=False, server_default="0"),
        sa.Column("reason_codes", sa.JSON, nullable=False),
        sa.Column("marginal_benefit_yuan", sa.Float, nullable=False),
        sa.PrimaryKeyConstraint("plan_id", "ts", name="pk_dispatch_points"),
    )
    op.create_index("ix_dispatch_points_ts", "dispatch_points", ["ts"])

    op.create_table(
        "benefit_results",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "plan_id",
            sa.String(64),
            sa.ForeignKey("dispatch_plans.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
            index=True,
        ),
        sa.Column(
            "park_id",
            sa.String(64),
            sa.ForeignKey("parks.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("period_start", sa.Date, nullable=False, index=True),
        sa.Column("baseline_cost_yuan", sa.Float, nullable=False),
        sa.Column("optimized_cost_yuan", sa.Float, nullable=False),
        sa.Column("energy_cost_yuan", sa.Float, nullable=False),
        sa.Column("export_revenue_yuan", sa.Float, nullable=False),
        sa.Column("dr_execution_cost_yuan", sa.Float, nullable=False, server_default="0"),
        sa.Column("degradation_cost_yuan", sa.Float, nullable=False),
        sa.Column("gross_benefit_yuan", sa.Float, nullable=False),
        sa.Column("net_benefit_yuan", sa.Float, nullable=False),
        sa.Column("throughput_kwh", sa.Float, nullable=False),
        sa.Column("equivalent_cycles", sa.Float, nullable=False),
        sa.Column("calculation_note", sa.String(512), nullable=False),
    )

    op.create_table(
        "execution_points",
        sa.Column(
            "plan_id",
            sa.String(64),
            sa.ForeignKey("dispatch_plans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("asset_id", sa.String(64), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("planned_kw", sa.Float, nullable=False),
        sa.Column("actual_kw", sa.Float, nullable=False),
        sa.Column("planned_soc_percent", sa.Float, nullable=False),
        sa.Column("actual_soc_percent", sa.Float, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.PrimaryKeyConstraint("plan_id", "ts", name="pk_execution_points"),
    )
    op.create_index("ix_execution_points_ts", "execution_points", ["ts"])

    op.create_table(
        "telemetry",
        sa.Column("point_id", sa.String(64), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column("quality", sa.String(16), nullable=False, server_default="GOOD"),
        sa.Column("source", sa.String(128), nullable=False, server_default="SIMULATOR"),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("point_id", "ts", name="pk_telemetry"),
    )
    op.create_index("ix_telemetry_ts", "telemetry", ["ts"])

    op.create_table(
        "ingest_batches",
        sa.Column("idempotency_key", sa.String(128), primary_key=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("point_count", sa.Integer, nullable=False),
        sa.Column("accepted_count", sa.Integer, nullable=False),
        sa.Column("rejected_count", sa.Integer, nullable=False),
    )

    _enable_timescale()


def _enable_timescale() -> None:
    """PostgreSQL 下把 telemetry 转为 hypertable。其他方言（如测试用 SQLite）跳过。"""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
    op.execute(
        "SELECT create_hypertable('telemetry', 'ts', "
        "chunk_time_interval => INTERVAL '30 days', if_not_exists => TRUE)"
    )


def downgrade() -> None:
    op.drop_table("ingest_batches")
    op.drop_index("ix_telemetry_ts", table_name="telemetry")
    op.drop_table("telemetry")
    op.drop_index("ix_execution_points_ts", table_name="execution_points")
    op.drop_table("execution_points")
    op.drop_table("benefit_results")
    op.drop_index("ix_dispatch_points_ts", table_name="dispatch_points")
    op.drop_table("dispatch_points")
    op.drop_table("dispatch_plans")
    op.drop_table("optimization_runs")
    op.drop_table("snapshots")
    op.drop_index("ix_forecast_points_ts", table_name="forecast_points")
    op.drop_table("forecast_points")
    op.drop_table("forecast_runs")
    op.drop_table("scenarios")
    op.drop_table("tariff_periods")
    op.drop_table("tariff_plans")
    op.drop_table("meter_points")
    op.drop_table("pv_specs")
    op.drop_table("storage_specs")
    op.drop_table("assets")
    op.drop_table("grid_connections")
    op.drop_table("parks")
