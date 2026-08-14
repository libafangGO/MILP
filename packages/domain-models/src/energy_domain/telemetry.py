"""时序与电价模型。

实测（telemetry）、预测（forecast）、计划（dispatch）三者物理隔离，
本模块只承载实测与电价，禁止用于承载预测或计划值。
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Self

from pydantic import BaseModel, Field, field_validator, model_validator

from energy_core.timegrid import require_aware
from energy_domain.enums import QualityCode, TariffLabel


class TelemetryPoint(BaseModel):
    """一条实测（含仿真产生的实测）时序点。唯一键为 (point_id, ts)。"""

    point_id: str
    ts: datetime = Field(description="仿真时间，代表 15 分钟区间的起始时刻")
    value: float
    quality: QualityCode = QualityCode.GOOD
    source: str = "SIMULATOR"
    received_at: datetime = Field(description="真实时间")

    @field_validator("ts", "received_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return require_aware(value)


class TariffPeriod(BaseModel):
    plan_id: str
    label: TariffLabel
    start_time: time
    end_time: time
    price_yuan_per_kwh: float = Field(ge=0)
    season: str | None = None

    def covers(self, moment: time) -> bool:
        """判断时刻是否落在本时段内。支持跨零点时段（如 23:00—07:00）。"""
        if self.start_time <= self.end_time:
            return self.start_time <= moment < self.end_time
        return moment >= self.start_time or moment < self.end_time


class TariffPlan(BaseModel):
    """分时电价方案。

    真实电价由使用方通过 /tariffs 接口写入（docs/07 ADR-008）。
    演示电价必须保持 is_demo=True，避免被当作结算依据。
    方案带生效期且只增不改，历史计划仍按当时生效的方案复算。
    """

    id: str
    park_id: str
    name: str
    periods: list[TariffPeriod]
    export_price_yuan_per_kwh: float = Field(ge=0)
    is_demo: bool = Field(default=False, description="演示电价，非真实结算依据")
    effective_from: date = Field(default_factory=lambda: date(2020, 1, 1))
    effective_to: date | None = None
    source: str = Field(default="SEED", description="SEED / API / IMPORT")

    @model_validator(mode="after")
    def _check_full_day_coverage(self) -> Self:
        """电价时段必须覆盖全天 96 个时点，否则某些时段无价可用。"""
        if not self.periods:
            raise ValueError("电价方案至少包含一个时段")

        uncovered = [
            f"{hour:02d}:{minute:02d}"
            for hour in range(24)
            for minute in (0, 15, 30, 45)
            if not any(period.covers(time(hour, minute)) for period in self.periods)
        ]
        if uncovered:
            raise ValueError(f"电价时段未覆盖以下时点：{uncovered[:8]}（共 {len(uncovered)} 个）")
        return self

    @model_validator(mode="after")
    def _check_effective_range(self) -> Self:
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError(
                f"effective_to({self.effective_to}) 必须晚于 effective_from({self.effective_from})"
            )
        return self

    def is_effective_on(self, day: date) -> bool:
        if day < self.effective_from:
            return False
        return self.effective_to is None or day < self.effective_to

    def price_at(self, moment: time) -> float:
        for period in self.periods:
            if period.covers(moment):
                return period.price_yuan_per_kwh
        raise ValueError(f"电价方案 {self.id} 未覆盖时刻 {moment}")

    def label_at(self, moment: time) -> TariffLabel:
        for period in self.periods:
            if period.covers(moment):
                return period.label
        raise ValueError(f"电价方案 {self.id} 未覆盖时刻 {moment}")
