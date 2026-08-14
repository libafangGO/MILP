"""场景模型。

同一 (scenario_id, seed, version) 必须生成完全一致的数据，
这是阶段一可复现性验收（docs/00 G-07）的基础。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ScenarioParameters(BaseModel):
    weather_type: str = "PARTLY_CLOUDY"
    temperature_offset_c: float = 0.0
    load_growth_factor: float = Field(default=1.0, gt=0)
    pv_availability: float = Field(default=1.0, ge=0, le=1)
    storage_available_capacity_ratio: float = Field(default=1.0, ge=0, le=1)
    storage_available_power_ratio: float = Field(default=1.0, ge=0, le=1)
    tariff_plan_id: str | None = None


class Scenario(BaseModel):
    id: str
    name: str
    description: str = ""
    is_builtin: bool = False
    seed: int
    parameters: ScenarioParameters = Field(default_factory=ScenarioParameters)
    version: int = 1
    created_from: str | None = None

    @property
    def fingerprint(self) -> str:
        """用于校验可复现性的指纹。"""
        return f"{self.id}:{self.seed}:{self.version}"
