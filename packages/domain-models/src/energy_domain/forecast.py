"""预测模型。

阶段一只产出 P50；p10/p90 字段现在就建好并恒为 None，
阶段二启用时无需改表（见 docs/07 ADR-004）。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from energy_core.timegrid import require_aware
from energy_domain.enums import Confidence, ForecastTarget, RunStatus


class ForecastMetrics(BaseModel):
    mae: float | None = None
    rmse: float | None = None
    wape: float | None = None
    sample_count: int = 0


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
    issue_time: datetime = Field(description="仿真时间")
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

    @field_validator("issue_time", "horizon_start", "horizon_end", "created_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return require_aware(value)

    def beats_baseline(self, min_improvement: float = 0.15) -> bool:
        """增强模型未优于基线时不得标记为生产版本（docs/00 G-08）。"""
        current = self.metrics.wape
        baseline = self.metrics_baseline.wape
        if current is None or baseline is None or baseline <= 0:
            return False
        return (baseline - current) / baseline >= min_improvement
