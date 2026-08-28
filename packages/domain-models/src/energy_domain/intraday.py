"""阶段二日内滚动优化的不可变输入与输出模型。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from enum import StrEnum
from itertools import pairwise
from typing import Self

from pydantic import BaseModel, Field, field_validator, model_validator

from energy_core.timegrid import (
    DEMO_FIXED_TIMEZONE,
    INTERVAL_MINUTES,
    PARK_TIMEZONE,
    require_aware,
)
from energy_domain.enums import ReasonCode, SolveStatus
from energy_domain.optimization import ExecutionCommitments, OptimizationParameters
from energy_domain.park import GridConnection, StorageSpec


class StorageOperatingState(StrEnum):
    CHARGE = "CHARGE"
    DISCHARGE = "DISCHARGE"
    IDLE = "IDLE"


class IntradayRequestSource(StrEnum):
    INTRADAY_MILP = "INTRADAY_MILP"
    DAY_AHEAD_FALLBACK = "DAY_AHEAD_FALLBACK"


class IntradayOptimizationParameters(BaseModel):
    parameter_version: str = "intraday-opt-v1"
    intraday_reserve_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    day_ahead_deviation_penalty_yuan_per_kwh: float = Field(default=0.01, ge=0.0)
    solver_time_limit_seconds: float = Field(default=30.0, gt=0.0)
    mip_gap: float = Field(default=0.0, ge=0.0, le=1.0)


class IntradaySnapshotContent(BaseModel):
    """一次剩余日滚动求解的完整、不可变输入。"""

    base_plan_id: str
    base_snapshot_checksum: str
    issue_time: datetime
    data_cutoff_time: datetime
    actual_data_end_time: datetime | None = None
    timestamps: list[datetime]
    load_forecast_run_id: str
    pv_forecast_run_id: str
    forecast_load_kw: list[float]
    forecast_pv_kw: list[float]
    tariff_price_yuan_per_kwh: list[float]
    day_ahead_storage_power_kw: list[float]
    day_ahead_soc_percent: list[float]
    current_soc_percent: float = Field(ge=0.0, le=100.0)
    previous_storage_state: StorageOperatingState
    available_charge_kw: list[float]
    available_discharge_kw: list[float]
    realized_grid_import_peak_kw: float = Field(ge=0.0)
    remaining_dr_energy_kwh: float = Field(ge=0.0)
    storage_spec: StorageSpec
    grid_connection: GridConnection
    parameters: IntradayOptimizationParameters = Field(
        default_factory=IntradayOptimizationParameters
    )
    day_ahead_parameters: OptimizationParameters
    execution_commitments: ExecutionCommitments

    @field_validator("issue_time", "data_cutoff_time", "actual_data_end_time")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        return require_aware(value) if value is not None else None

    @field_validator("timestamps")
    @classmethod
    def _remaining_grid(cls, value: list[datetime]) -> list[datetime]:
        if not 1 <= len(value) <= 96:
            raise ValueError("日内滚动时域必须为 1 至 96 个点")
        for index, timestamp in enumerate(value):
            require_aware(timestamp, field=f"timestamps[{index}]")
        expected_step = timedelta(minutes=INTERVAL_MINUTES)
        if any(
            current - previous != expected_step
            for previous, current in pairwise(value)
        ):
            raise ValueError("日内滚动时间戳必须连续且间隔 15 分钟")
        local_dates = {timestamp.astimezone(PARK_TIMEZONE).date() for timestamp in value}
        fixed_demo_dates = {
            timestamp.astimezone(DEMO_FIXED_TIMEZONE).date() for timestamp in value
        }
        if len(local_dates) != 1 and len(fixed_demo_dates) != 1:
            raise ValueError("日内滚动时域不得跨越本地自然日")
        return value

    @model_validator(mode="after")
    def _validate_content(self) -> Self:
        if self.issue_time != self.data_cutoff_time:
            raise ValueError("issue_time 必须等于 data_cutoff_time")
        if self.timestamps[0] != self.issue_time:
            raise ValueError("timestamps 首点必须等于 issue_time")
        if (
            self.actual_data_end_time is not None
            and self.actual_data_end_time >= self.data_cutoff_time
        ):
            raise ValueError("actual_data_end_time 必须早于 data_cutoff_time")
        series = {
            "forecast_load_kw": self.forecast_load_kw,
            "forecast_pv_kw": self.forecast_pv_kw,
            "tariff_price_yuan_per_kwh": self.tariff_price_yuan_per_kwh,
            "day_ahead_storage_power_kw": self.day_ahead_storage_power_kw,
            "day_ahead_soc_percent": self.day_ahead_soc_percent,
            "available_charge_kw": self.available_charge_kw,
            "available_discharge_kw": self.available_discharge_kw,
        }
        count = len(self.timestamps)
        for name, values in series.items():
            if len(values) != count:
                raise ValueError(f"{name} 长度必须与 timestamps 相同")
        if any(value < 0.0 for value in self.forecast_load_kw):
            raise ValueError("forecast_load_kw 不得为负")
        if any(value < 0.0 for value in self.forecast_pv_kw):
            raise ValueError("forecast_pv_kw 不得为负")
        if any(value < 0.0 for value in self.available_charge_kw):
            raise ValueError("available_charge_kw 不得为负")
        if any(value < 0.0 for value in self.available_discharge_kw):
            raise ValueError("available_discharge_kw 不得为负")
        if not (
            self.storage_spec.soc_min_percent
            <= self.current_soc_percent
            <= self.storage_spec.soc_max_percent
        ):
            raise ValueError("current_soc_percent 必须位于储能 SOC 范围内")
        return self


class IntradayOptimizationRun(BaseModel):
    id: str
    park_id: str
    plan_date: date
    base_plan_id: str | None = None
    snapshot_id: str | None = None
    issue_time: datetime
    data_cutoff_time: datetime
    status: SolveStatus
    solver: str | None = None
    solver_version: str | None = None
    gap: float | None = None
    solve_seconds: float = Field(default=0.0, ge=0.0)
    fallback_reason: str | None = None
    created_at: datetime

    @field_validator("issue_time", "data_cutoff_time", "created_at")
    @classmethod
    def _run_times_aware(cls, value: datetime) -> datetime:
        return require_aware(value)


class IntradayDispatchProposalPoint(BaseModel):
    run_id: str
    asset_id: str
    ts: datetime
    charge_kw: float = Field(ge=0.0)
    discharge_kw: float = Field(ge=0.0)
    planned_soc_percent: float = Field(ge=0.0, le=100.0)
    grid_import_kw: float = Field(ge=0.0)
    grid_export_kw: float = Field(ge=0.0)
    pv_curtail_kw: float = Field(default=0.0, ge=0.0)
    dr_kw: float = Field(default=0.0, ge=0.0)
    day_ahead_deviation_kw: float = 0.0
    reason_codes: list[ReasonCode] = Field(default_factory=list)

    @field_validator("ts")
    @classmethod
    def _point_time_aware(cls, value: datetime) -> datetime:
        return require_aware(value)

    @model_validator(mode="after")
    def _exclusive(self) -> Self:
        if self.charge_kw > 0.0 and self.discharge_kw > 0.0:
            raise ValueError("日内提案不得同时充电和放电")
        if self.grid_import_kw > 0.0 and self.grid_export_kw > 0.0:
            raise ValueError("日内提案不得同时购电和上网")
        return self

    @property
    def storage_power_kw(self) -> float:
        return self.discharge_kw - self.charge_kw


class IntradayDispatchProposal(BaseModel):
    run_id: str
    points: list[IntradayDispatchProposalPoint]

    @model_validator(mode="after")
    def _continuous_points(self) -> Self:
        if not self.points:
            raise ValueError("日内提案至少需要一个点")
        timestamps = [point.ts for point in self.points]
        expected_step = timedelta(minutes=INTERVAL_MINUTES)
        if any(
            current - previous != expected_step
            for previous, current in pairwise(timestamps)
        ):
            raise ValueError("日内提案时间戳必须连续且间隔 15 分钟")
        return self
