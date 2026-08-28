"""预测模型。

阶段一只产出 P50；p10/p90 字段现在就建好并恒为 None，
阶段二启用时无需改表（见 docs/07 ADR-004）。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

from energy_core.timegrid import require_aware
from energy_domain.enums import Confidence, ForecastTarget, RunStatus


class ForecastMetrics(BaseModel):
    mae: float | None = None
    rmse: float | None = None
    wape: float | None = None
    sample_count: int = 0


class ForecastPurpose(StrEnum):
    DAY_AHEAD = "DAY_AHEAD"
    INTRADAY = "INTRADAY"


class ForecastPoint(BaseModel):
    run_id: str
    ts: datetime
    p50: float
    p10: float | None = Field(default=None, description="阶段二启用")
    p90: float | None = Field(default=None, description="阶段二启用")
    confidence: Confidence = Confidence.MEDIUM
    confidence_score: float = Field(default=0.5, ge=0, le=1)

    @field_validator("ts")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return require_aware(value)


class ForecastRun(BaseModel):
    id: str
    park_id: str
    target: ForecastTarget
    purpose: ForecastPurpose = ForecastPurpose.DAY_AHEAD
    issue_time: datetime = Field(description="仿真时间")
    data_cutoff_time: datetime | None = None
    base_plan_id: str | None = None
    horizon_start: datetime
    horizon_end: datetime
    interval_minutes: int = 15
    model_name: str
    model_version: str
    baseline_model: str = Field(description="对照的朴素基线名称")
    status: RunStatus = RunStatus.PENDING
    metrics: ForecastMetrics = Field(default_factory=ForecastMetrics)
    metrics_baseline: ForecastMetrics = Field(default_factory=ForecastMetrics)
    created_at: datetime

    @field_validator("issue_time", "data_cutoff_time", "horizon_start", "horizon_end", "created_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        return require_aware(value) if value is not None else None

    @model_validator(mode="after")
    def _intraday_cutoff(self) -> ForecastRun:
        if self.purpose is ForecastPurpose.INTRADAY:
            if self.data_cutoff_time is None:
                raise ValueError("日内预测必须提供 data_cutoff_time")
            if self.base_plan_id is None:
                raise ValueError("日内预测必须关联 base_plan_id")
            if self.horizon_start != self.data_cutoff_time:
                raise ValueError("日内预测 horizon_start 必须等于 data_cutoff_time")
        return self

    def beats_baseline(self, min_improvement: float = 0.15) -> bool:
        """增强模型未优于基线时不得标记为生产版本（docs/00 G-08）。"""
        current = self.metrics.wape
        baseline = self.metrics_baseline.wape
        if current is None or baseline is None or baseline <= 0:
            return False
        return (baseline - current) / baseline >= min_improvement
