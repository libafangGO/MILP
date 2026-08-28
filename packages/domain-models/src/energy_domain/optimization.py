"""优化输入快照、求解运行与调度计划。"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, field_validator, model_validator

from energy_core.timegrid import POINTS_PER_DAY, require_aware, validate_day_grid
from energy_domain.enums import (
    ObjectiveProfile,
    PlanStatus,
    ReasonCode,
    SolveStatus,
    TerminalSocPolicy,
)
from energy_domain.park import GridConnection, StorageSpec


class DrBaselineSource(StrEnum):
    EXTERNAL = "EXTERNAL"
    REFERENCE_PLAN = "REFERENCE_PLAN"


class DemandResponseCommitment(BaseModel):
    start_time: str
    end_time: str
    baseline_grid_import_kw: list[float]
    required_reduction_kw: float = Field(gt=0)
    baseline_source: DrBaselineSource
    reference_plan_id: str | None = None

    @field_validator("baseline_grid_import_kw")
    @classmethod
    def _baseline_grid(cls, value: list[float]) -> list[float]:
        if len(value) != POINTS_PER_DAY:
            raise ValueError(f"baseline_grid_import_kw 必须为 {POINTS_PER_DAY} 点")
        if any(point < 0 for point in value):
            raise ValueError("baseline_grid_import_kw 不得为负")
        return value

    @model_validator(mode="after")
    def _validate_baseline_source(self) -> Self:
        if _time_of_day_minutes(self.end_time) <= _time_of_day_minutes(self.start_time):
            raise ValueError("需求响应结束时间必须晚于开始时间")
        if self.baseline_source is DrBaselineSource.EXTERNAL and self.reference_plan_id:
            raise ValueError("EXTERNAL 基线不得携带 reference_plan_id")
        if self.baseline_source is DrBaselineSource.REFERENCE_PLAN and not self.reference_plan_id:
            raise ValueError("REFERENCE_PLAN 基线必须提供 reference_plan_id")
        return self


class ExecutionCommitments(BaseModel):
    grid_import_cap_kw: float | None = Field(default=None, ge=0)
    demand_response: DemandResponseCommitment | None = None
    reserve_soc_percent: float | None = Field(default=None, ge=0, le=100)
    terminal_soc_target_percent: float = Field(default=50.0, ge=0, le=100)
    terminal_soc_tolerance_percent: float = Field(default=5.0, ge=0, le=10)


class OptimizationParameters(BaseModel):
    objective_profile: ObjectiveProfile = ObjectiveProfile.STAGE_1_ARBITRAGE
    terminal_soc_policy: TerminalSocPolicy = TerminalSocPolicy.EQUAL_INITIAL
    terminal_soc_tolerance_percent: float = Field(default=5.0, ge=0, le=10)
    solver_time_limit_seconds: float = Field(default=60.0, gt=0)
    mip_gap: float = Field(default=0.0, ge=0, le=1)
    parameter_version: str = "opt-param-v3"
    grid_import_cap_kw: float | None = Field(default=None, ge=0)
    demand_price_yuan_per_kw_day: float | None = Field(default=None, ge=0)
    dr_start_time: str | None = None
    dr_end_time: str | None = None
    dr_max_kw: float | None = Field(default=None, ge=0)
    dr_energy_kwh: float | None = Field(default=None, ge=0)
    dr_execution_cost_yuan_per_kwh: float | None = Field(default=None, ge=0)
    storage_switch_cost_yuan_per_transition: float = Field(default=25.0, ge=0)
    dispatch_reserve_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    min_charge_kw: float = Field(default=0.0, ge=0.0)
    min_discharge_kw: float = Field(default=0.0, ge=0.0)
    charge_start_cost_yuan_per_start: float | None = Field(default=None, ge=0.0)
    discharge_start_cost_yuan_per_start: float | None = Field(default=None, ge=0.0)

    @property
    def effective_charge_start_cost_yuan_per_start(self) -> float:
        return (
            self.charge_start_cost_yuan_per_start
            if self.charge_start_cost_yuan_per_start is not None
            else self.storage_switch_cost_yuan_per_transition
        )

    @property
    def effective_discharge_start_cost_yuan_per_start(self) -> float:
        return (
            self.discharge_start_cost_yuan_per_start
            if self.discharge_start_cost_yuan_per_start is not None
            else self.storage_switch_cost_yuan_per_transition
        )


class SnapshotContent(BaseModel):
    """优化输入的不可变冻结内容。

    优化器只接受快照，不回查数据库；这是历史计划可复算的前提。
    """

    park_id: str
    plan_date: date
    timestamps: list[datetime]
    forecast_load_kw: list[float]
    forecast_pv_kw: list[float]
    tariff_price_yuan_per_kwh: list[float]
    export_price_yuan_per_kwh: float = Field(ge=0)
    storage_spec: StorageSpec
    grid_connection: GridConnection
    initial_soc_percent: float = Field(ge=0, le=100)
    available_charge_kw: list[float]
    available_discharge_kw: list[float]
    parameters: OptimizationParameters = Field(default_factory=OptimizationParameters)
    execution_commitments: ExecutionCommitments = Field(default_factory=ExecutionCommitments)

    @field_validator("timestamps")
    @classmethod
    def _grid(cls, value: list[datetime]) -> list[datetime]:
        validate_day_grid(value)
        return value

    @model_validator(mode="after")
    def _check_series_length(self) -> Self:
        series = {
            "forecast_load_kw": self.forecast_load_kw,
            "forecast_pv_kw": self.forecast_pv_kw,
            "tariff_price_yuan_per_kwh": self.tariff_price_yuan_per_kwh,
            "available_charge_kw": self.available_charge_kw,
            "available_discharge_kw": self.available_discharge_kw,
        }
        for name, values in series.items():
            if len(values) != POINTS_PER_DAY:
                raise ValueError(f"{name} 必须为 {POINTS_PER_DAY} 点，收到 {len(values)} 点")
        if any(value < 0 for value in self.forecast_pv_kw):
            raise ValueError("光伏预测不得为负")
        if any(value < 0 for value in self.forecast_load_kw):
            raise ValueError("负荷预测不得为负")
        da_charge_max = self.storage_spec.max_charge_kw * (
            1.0 - self.parameters.dispatch_reserve_ratio
        )
        da_discharge_max = self.storage_spec.max_discharge_kw * (
            1.0 - self.parameters.dispatch_reserve_ratio
        )
        if self.parameters.min_charge_kw > da_charge_max:
            raise ValueError("min_charge_kw 不得超过 PCS 日前充电上限")
        if self.parameters.min_discharge_kw > da_discharge_max:
            raise ValueError("min_discharge_kw 不得超过 PCS 日前放电上限")
        return self


def _time_of_day_minutes(value: str) -> int:
    if len(value) != 5 or value[2] != ":" or not value[:2].isdigit() or not value[3:].isdigit():
        raise ValueError("需求响应时间必须采用 HH:MM 格式")
    hour = int(value[:2])
    minute = int(value[3:])
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("需求响应时间必须采用 HH:MM 格式")
    return hour * 60 + minute


class Snapshot(BaseModel):
    id: str
    park_id: str
    created_at: datetime
    sim_time: datetime
    checksum: str
    content: SnapshotContent

    model_config = {"frozen": True}


class OptimizationRun(BaseModel):
    id: str
    snapshot_id: str
    park_id: str
    objective_profile: ObjectiveProfile = ObjectiveProfile.STAGE_1_ARBITRAGE
    solver: str
    solver_version: str
    status: SolveStatus
    gap: float | None = None
    solve_seconds: float = Field(ge=0)
    code_version: str
    created_at: datetime
    infeasibility_diagnosis: dict[str, object] | None = None


class DispatchPoint(BaseModel):
    """一个 15 分钟时点的调度结果。

    charge_kw 与 discharge_kw 是求解器变量，storage_power_kw 是展示用合成值
    （正放负充）。二者不得在同一时点同时大于 0。
    """

    plan_id: str
    asset_id: str
    ts: datetime
    charge_kw: float = Field(ge=0)
    discharge_kw: float = Field(ge=0)
    planned_soc_percent: float = Field(ge=0, le=100)
    grid_import_kw: float = Field(ge=0)
    grid_export_kw: float = Field(ge=0)
    pv_curtail_kw: float = Field(default=0.0, ge=0)
    dr_kw: float = Field(default=0.0, ge=0)
    reason_codes: list[ReasonCode] = Field(min_length=1)
    marginal_benefit_yuan: float = 0.0

    @field_validator("ts")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return require_aware(value)

    @model_validator(mode="after")
    def _check_exclusive(self) -> Self:
        if self.charge_kw > 0 and self.discharge_kw > 0:
            raise ValueError(
                f"{self.ts.isoformat()} 违反充放互斥："
                f"charge_kw={self.charge_kw}, discharge_kw={self.discharge_kw}"
            )
        if self.grid_import_kw > 0 and self.grid_export_kw > 0:
            raise ValueError(
                f"{self.ts.isoformat()} 同时购电与上网："
                f"import={self.grid_import_kw}, export={self.grid_export_kw}"
            )
        return self

    @property
    def storage_power_kw(self) -> float:
        return self.discharge_kw - self.charge_kw


class DispatchPlan(BaseModel):
    id: str
    run_id: str
    park_id: str
    plan_date: date
    version: int = Field(ge=1)
    status: PlanStatus = PlanStatus.DRAFT
    points: list[DispatchPoint]
    published_at: datetime | None = None

    @model_validator(mode="after")
    def _check_grid(self) -> Self:
        validate_day_grid([point.ts for point in self.points])
        return self
