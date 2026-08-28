"""SQLAlchemy ORM 表定义。

表结构对应 docs/03 的领域模型。ORM 只负责持久化，
业务逻辑与不变量校验仍归 `energy_domain` 的 Pydantic 模型。
"""

from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class ParkRow(Base):
    __tablename__ = "parks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Berlin")
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")


class GridConnectionRow(Base):
    __tablename__ = "grid_connections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    capacity_kw: Mapped[float] = mapped_column(Float)
    export_limit_kw: Mapped[float] = mapped_column(Float)


class DeviceParameterVersionRow(Base):
    __tablename__ = "device_parameter_versions"
    __table_args__ = (
        UniqueConstraint(
            "park_id", "version", name="uq_device_parameter_versions_park_version"
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    storage_spec: Mapped[dict[str, object]] = mapped_column(JSON)
    grid_connection: Mapped[dict[str, object]] = mapped_column(JSON)


class AssetRow(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(128))
    rated_power_kw: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="NORMAL")
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    meter_points: Mapped[list[MeterPointRow]] = relationship(
        back_populates="asset", cascade="all, delete-orphan"
    )


class StorageSpecRow(Base):
    __tablename__ = "storage_specs"

    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True
    )
    capacity_kwh: Mapped[float] = mapped_column(Float)
    soc_min_percent: Mapped[float] = mapped_column(Float)
    soc_max_percent: Mapped[float] = mapped_column(Float)
    eta_charge: Mapped[float] = mapped_column(Float)
    eta_discharge: Mapped[float] = mapped_column(Float)
    max_charge_kw: Mapped[float] = mapped_column(Float)
    max_discharge_kw: Mapped[float] = mapped_column(Float)
    degradation_cost_per_kwh: Mapped[float] = mapped_column(Float)


class PvSpecRow(Base):
    __tablename__ = "pv_specs"

    asset_id: Mapped[str] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True
    )
    installed_kwp: Mapped[float] = mapped_column(Float)
    inverter_limit_kw: Mapped[float] = mapped_column(Float)


class MeterPointRow(Base):
    __tablename__ = "meter_points"
    __table_args__ = (UniqueConstraint("external_code", name="uq_meter_points_external_code"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    metric: Mapped[str] = mapped_column(String(64))
    unit: Mapped[str] = mapped_column(String(16))
    external_code: Mapped[str | None] = mapped_column(String(128), nullable=True)

    asset: Mapped[AssetRow] = relationship(back_populates="meter_points")


class TariffPlanRow(Base):
    __tablename__ = "tariff_plans"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    export_price_yuan_per_kwh: Mapped[float] = mapped_column(Float)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="SEED")

    periods: Mapped[list[TariffPeriodRow]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="TariffPeriodRow.start_time"
    )


class TariffPeriodRow(Base):
    __tablename__ = "tariff_periods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[str] = mapped_column(
        ForeignKey("tariff_plans.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str] = mapped_column(String(16))
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    price_yuan_per_kwh: Mapped[float] = mapped_column(Float)
    season: Mapped[str | None] = mapped_column(String(32), nullable=True)

    plan: Mapped[TariffPlanRow] = relationship(back_populates="periods")


class ScenarioRow(Base):
    __tablename__ = "scenarios"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(String(512), default="")
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    seed: Mapped[int] = mapped_column(Integer)
    parameters: Mapped[dict[str, object]] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_from: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ForecastRunRow(Base):
    __tablename__ = "forecast_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    target: Mapped[str] = mapped_column(String(16), index=True)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False, default="DAY_AHEAD")
    issue_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data_cutoff_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    base_plan_id: Mapped[str | None] = mapped_column(
        ForeignKey("dispatch_plans.id", ondelete="SET NULL"), nullable=True, index=True
    )
    horizon_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    horizon_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    interval_minutes: Mapped[int] = mapped_column(Integer, default=15)
    model_name: Mapped[str] = mapped_column(String(64))
    model_version: Mapped[str] = mapped_column(String(32))
    baseline_model: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    metrics: Mapped[dict[str, object]] = mapped_column(JSON)
    metrics_baseline: Mapped[dict[str, object]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    points: Mapped[list[ForecastPointRow]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="ForecastPointRow.ts"
    )


class ForecastPointRow(Base):
    __tablename__ = "forecast_points"
    __table_args__ = (
        PrimaryKeyConstraint("run_id", "ts", name="pk_forecast_points"),
        Index("ix_forecast_points_ts", "ts"),
    )

    run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.id", ondelete="CASCADE"))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    p50: Mapped[float] = mapped_column(Float)
    p10: Mapped[float | None] = mapped_column(Float, nullable=True)
    p90: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[str] = mapped_column(String(16))
    confidence_score: Mapped[float] = mapped_column(Float)

    run: Mapped[ForecastRunRow] = relationship(back_populates="points")


class SnapshotRow(Base):
    __tablename__ = "snapshots"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sim_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    checksum: Mapped[str] = mapped_column(String(128))
    payload: Mapped[dict[str, object]] = mapped_column(JSON)


class OptimizationRunRow(Base):
    __tablename__ = "optimization_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("snapshots.id", ondelete="CASCADE"), index=True
    )
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    objective_profile: Mapped[str] = mapped_column(String(32))
    solver: Mapped[str] = mapped_column(String(32))
    solver_version: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), index=True)
    gap: Mapped[float | None] = mapped_column(Float, nullable=True)
    solve_seconds: Mapped[float] = mapped_column(Float)
    code_version: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    infeasibility_diagnosis: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)

    snapshot: Mapped[SnapshotRow] = relationship()
    plans: Mapped[list[DispatchPlanRow]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class IntradayOptimizationRunRow(Base):
    __tablename__ = "intraday_optimization_runs"
    __table_args__ = (
        UniqueConstraint("park_id", "issue_time", name="uq_intraday_run_park_issue_time"),
        Index("ix_intraday_run_park_issue_time", "park_id", "issue_time"),
        Index("ix_intraday_run_base_plan", "base_plan_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    plan_date: Mapped[date] = mapped_column(Date, index=True)
    base_plan_id: Mapped[str | None] = mapped_column(
        ForeignKey("dispatch_plans.id", ondelete="SET NULL"), nullable=True
    )
    snapshot_id: Mapped[str | None] = mapped_column(
        ForeignKey("snapshots.id", ondelete="SET NULL"), nullable=True
    )
    issue_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data_cutoff_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), index=True)
    solver: Mapped[str | None] = mapped_column(String(32), nullable=True)
    solver_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gap: Mapped[float | None] = mapped_column(Float, nullable=True)
    solve_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fallback_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    points: Mapped[list[IntradayDispatchProposalPointRow]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="IntradayDispatchProposalPointRow.ts",
    )


class DispatchPlanRow(Base):
    __tablename__ = "dispatch_plans"
    __table_args__ = (
        UniqueConstraint("park_id", "plan_date", "version", name="uq_dispatch_plan_version"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("optimization_runs.id", ondelete="CASCADE"), index=True
    )
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    plan_date: Mapped[date] = mapped_column(Date, index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_dr_reference: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    run: Mapped[OptimizationRunRow] = relationship(back_populates="plans")
    points: Mapped[list[DispatchPointRow]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="DispatchPointRow.ts"
    )
    benefit: Mapped[BenefitResultRow] = relationship(
        back_populates="plan", cascade="all, delete-orphan", uselist=False
    )


class DispatchPointRow(Base):
    __tablename__ = "dispatch_points"
    __table_args__ = (
        PrimaryKeyConstraint("plan_id", "ts", name="pk_dispatch_points"),
        Index("ix_dispatch_points_ts", "ts"),
    )

    plan_id: Mapped[str] = mapped_column(ForeignKey("dispatch_plans.id", ondelete="CASCADE"))
    asset_id: Mapped[str] = mapped_column(String(64))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    charge_kw: Mapped[float] = mapped_column(Float)
    discharge_kw: Mapped[float] = mapped_column(Float)
    planned_soc_percent: Mapped[float] = mapped_column(Float)
    grid_import_kw: Mapped[float] = mapped_column(Float)
    grid_export_kw: Mapped[float] = mapped_column(Float)
    pv_curtail_kw: Mapped[float] = mapped_column(Float, default=0.0)
    dr_kw: Mapped[float] = mapped_column(Float, default=0.0)
    reason_codes: Mapped[list[str]] = mapped_column(JSON)
    marginal_benefit_yuan: Mapped[float] = mapped_column(Float)

    plan: Mapped[DispatchPlanRow] = relationship(back_populates="points")


class IntradayDispatchProposalPointRow(Base):
    __tablename__ = "intraday_dispatch_proposal_points"
    __table_args__ = (
        PrimaryKeyConstraint("run_id", "ts", name="pk_intraday_dispatch_proposal_points"),
        Index("ix_intraday_dispatch_proposal_points_ts", "ts"),
    )

    run_id: Mapped[str] = mapped_column(
        ForeignKey("intraday_optimization_runs.id", ondelete="CASCADE")
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    asset_id: Mapped[str] = mapped_column(String(64))
    charge_kw: Mapped[float] = mapped_column(Float)
    discharge_kw: Mapped[float] = mapped_column(Float)
    planned_soc_percent: Mapped[float] = mapped_column(Float)
    grid_import_kw: Mapped[float] = mapped_column(Float)
    grid_export_kw: Mapped[float] = mapped_column(Float)
    pv_curtail_kw: Mapped[float] = mapped_column(Float, default=0.0)
    dr_kw: Mapped[float] = mapped_column(Float, default=0.0)
    day_ahead_deviation_kw: Mapped[float] = mapped_column(Float, default=0.0)
    reason_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    run: Mapped[IntradayOptimizationRunRow] = relationship(back_populates="points")


class BenefitResultRow(Base):
    __tablename__ = "benefit_results"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    plan_id: Mapped[str] = mapped_column(
        ForeignKey("dispatch_plans.id", ondelete="CASCADE"), unique=True, index=True
    )
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    period_start: Mapped[date] = mapped_column(Date, index=True)
    baseline_cost_yuan: Mapped[float] = mapped_column(Float)
    optimized_cost_yuan: Mapped[float] = mapped_column(Float)
    energy_cost_yuan: Mapped[float] = mapped_column(Float)
    export_revenue_yuan: Mapped[float] = mapped_column(Float)
    dr_execution_cost_yuan: Mapped[float] = mapped_column(Float, default=0.0)
    degradation_cost_yuan: Mapped[float] = mapped_column(Float)
    charge_start_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    discharge_start_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    charge_start_cost_yuan: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    discharge_start_cost_yuan: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    storage_start_cost_yuan: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    gross_benefit_yuan: Mapped[float] = mapped_column(Float)
    net_benefit_yuan: Mapped[float] = mapped_column(Float)
    throughput_kwh: Mapped[float] = mapped_column(Float)
    equivalent_cycles: Mapped[float] = mapped_column(Float)
    calculation_note: Mapped[str] = mapped_column(String(512))

    plan: Mapped[DispatchPlanRow] = relationship(back_populates="benefit")


class DashboardBenefitSnapshotRow(Base):
    __tablename__ = "dashboard_benefit_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "park_id", "period_start", name="uq_dashboard_benefit_snapshot_day"
        ),
        Index("ix_dashboard_benefit_snapshot_park_day", "park_id", "period_start"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    period_start: Mapped[date] = mapped_column(Date)
    plan_id: Mapped[str] = mapped_column(String(64))
    plan_version: Mapped[int] = mapped_column(Integer)
    objective_profile: Mapped[str] = mapped_column(String(32))
    gross_benefit_yuan: Mapped[float] = mapped_column(Float)
    degradation_cost_yuan: Mapped[float] = mapped_column(Float)
    net_benefit_yuan: Mapped[float] = mapped_column(Float)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EnergyStatisticsSnapshotRow(Base):
    __tablename__ = "energy_statistics_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "park_id", "period", "period_start", name="uq_energy_statistics_snapshot_period"
        ),
        Index(
            "ix_energy_statistics_snapshot_lookup",
            "park_id",
            "period",
            "period_start",
        ),
    )

    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    park_id: Mapped[str] = mapped_column(ForeignKey("parks.id", ondelete="CASCADE"), index=True)
    period: Mapped[str] = mapped_column(String(16))
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(32), default="TELEMETRY_AGGREGATION")
    load_kwh: Mapped[float] = mapped_column(Float)
    pv_generation_kwh: Mapped[float] = mapped_column(Float)
    grid_import_kwh: Mapped[float] = mapped_column(Float)
    grid_export_kwh: Mapped[float] = mapped_column(Float)
    storage_charge_kwh: Mapped[float] = mapped_column(Float)
    storage_discharge_kwh: Mapped[float] = mapped_column(Float)


class ExecutionPointRow(Base):
    __tablename__ = "execution_points"
    __table_args__ = (
        PrimaryKeyConstraint("plan_id", "ts", name="pk_execution_points"),
        Index("ix_execution_points_ts", "ts"),
    )

    plan_id: Mapped[str] = mapped_column(ForeignKey("dispatch_plans.id", ondelete="CASCADE"))
    asset_id: Mapped[str] = mapped_column(String(64))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    planned_kw: Mapped[float] = mapped_column(Float)
    actual_kw: Mapped[float] = mapped_column(Float)
    planned_soc_percent: Mapped[float] = mapped_column(Float)
    actual_soc_percent: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16))
    reason_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    commitment_deviation_kw: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    terminal_soc_deviation_percent: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    evidence_source: Mapped[str] = mapped_column(
        String(40), nullable=False, default="LEGACY_UNKNOWN", server_default="LEGACY_UNKNOWN"
    )
    evidence_payload: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    execution_mode: Mapped[str | None] = mapped_column(String(24), nullable=True)


class IntradayExecutionDecisionRow(Base):
    """区间开始时的控制请求；预测输入不属于实测执行证据。"""

    __tablename__ = "intraday_execution_decisions"
    __table_args__ = (
        PrimaryKeyConstraint("base_plan_id", "ts", name="pk_intraday_execution_decisions"),
        Index("ix_intraday_execution_decisions_run", "intraday_run_id"),
    )

    base_plan_id: Mapped[str] = mapped_column(
        ForeignKey("dispatch_plans.id", ondelete="CASCADE")
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    intraday_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("intraday_optimization_runs.id", ondelete="SET NULL"), nullable=True
    )
    request_source: Mapped[str] = mapped_column(String(24))
    day_ahead_storage_kw: Mapped[float] = mapped_column(Float)
    requested_storage_kw: Mapped[float] = mapped_column(Float)
    controller_command_kw: Mapped[float] = mapped_column(Float)
    request_execution_deviation_kw: Mapped[float] = mapped_column(Float)
    forecast_load_kw: Mapped[float] = mapped_column(Float)
    forecast_pv_kw: Mapped[float] = mapped_column(Float)
    start_soc_percent: Mapped[float] = mapped_column(Float)
    fallback_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)


class IntradayReplayExecutionRow(Base):
    """历史闭环回放的已完成区间，不覆盖既有执行证据。"""

    __tablename__ = "intraday_replay_executions"
    __table_args__ = (
        Index("ix_intraday_replay_execution_plan_ts", "base_plan_id", "ts"),
    )

    intraday_run_id: Mapped[str] = mapped_column(
        ForeignKey("intraday_optimization_runs.id", ondelete="CASCADE"), primary_key=True
    )
    base_plan_id: Mapped[str] = mapped_column(
        ForeignKey("dispatch_plans.id", ondelete="CASCADE"), index=True
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    command_kw: Mapped[float] = mapped_column(Float)
    start_soc_percent: Mapped[float] = mapped_column(Float)
    end_soc_percent: Mapped[float] = mapped_column(Float)
    actual_load_kw: Mapped[float] = mapped_column(Float)
    actual_pv_kw: Mapped[float] = mapped_column(Float)
    grid_import_kw: Mapped[float] = mapped_column(Float)
    grid_export_kw: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16))


class TelemetryRow(Base):
    """实测时序。

    唯一键 (point_id, ts) 保证批量接入可幂等 upsert。
    PostgreSQL 下该表在迁移中转为 TimescaleDB hypertable。
    """

    __tablename__ = "telemetry"
    __table_args__ = (
        PrimaryKeyConstraint("point_id", "ts", name="pk_telemetry"),
        Index("ix_telemetry_ts", "ts"),
    )

    point_id: Mapped[str] = mapped_column(String(64))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    value: Mapped[float] = mapped_column(Float)
    quality: Mapped[str] = mapped_column(String(16), default="GOOD")
    source: Mapped[str] = mapped_column(String(128), default="SIMULATOR")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class IngestBatchRow(Base):
    """批量接入的幂等记录。

    同一 Idempotency-Key 重复提交时直接返回首次结果，不重复写入。
    """

    __tablename__ = "ingest_batches"

    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    point_count: Mapped[int] = mapped_column(Integer)
    accepted_count: Mapped[int] = mapped_column(Integer)
    rejected_count: Mapped[int] = mapped_column(Integer)
