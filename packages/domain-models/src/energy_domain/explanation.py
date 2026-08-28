"""策略时点解释所需的结构化执行证据。"""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ExecutionEvidenceSource(StrEnum):
    """执行证据的可追溯来源。"""

    ACTUAL_EXECUTION_REPLAY = "ACTUAL_EXECUTION_REPLAY"
    PLAN_FOLLOW_COMPATIBILITY = "PLAN_FOLLOW_COMPATIBILITY"
    LEGACY_UNKNOWN = "LEGACY_UNKNOWN"


class ExecutionEvidence(BaseModel):
    """一个 15 分钟执行区间的输入、边界和偏差证据。"""

    model_config = ConfigDict(frozen=True)

    actual_load_kw: float = Field(ge=0)
    actual_pv_kw: float = Field(ge=0)
    planned_grid_import_kw: float = Field(ge=0)
    planned_grid_export_kw: float = Field(ge=0)
    actual_grid_import_kw: float = Field(ge=0)
    actual_grid_export_kw: float = Field(ge=0)
    requested_storage_kw: float
    available_charge_kw: float = Field(ge=0)
    available_discharge_kw: float = Field(ge=0)
    physical_min_kw: float
    physical_max_kw: float
    terminal_min_kw: float
    terminal_max_kw: float
    plan_storage_deviation_kw: float
    plan_grid_deviation_kw: float
    business_target_deviation_kw: float

    @field_validator("*", mode="before")
    @classmethod
    def _must_be_finite(cls, value: object) -> object:
        if isinstance(value, (int, float)) and not math.isfinite(float(value)):
            raise ValueError("evidence values must be finite")
        return value

    @model_validator(mode="after")
    def _check_bounds(self) -> Self:
        if self.physical_min_kw > self.physical_max_kw:
            raise ValueError("physical_min_kw must not exceed physical_max_kw")
        if self.terminal_min_kw > self.terminal_max_kw:
            raise ValueError("terminal_min_kw must not exceed terminal_max_kw")
        return self
