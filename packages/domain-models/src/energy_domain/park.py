"""主数据模型：园区、并网点、资产、储能/光伏规格、测点。"""

from __future__ import annotations

from datetime import datetime
from typing import Self

from pydantic import BaseModel, Field, model_validator

from energy_domain.enums import AssetStatus, AssetType, MetricCode, ParkStatus


class Park(BaseModel):
    id: str
    code: str
    name: str
    timezone: str = "Europe/Berlin"
    status: ParkStatus = ParkStatus.ACTIVE


class GridConnection(BaseModel):
    id: str
    park_id: str
    capacity_kw: float = Field(gt=0, description="变压器容量")
    export_limit_kw: float = Field(ge=0, description="上网功率限值")


class Asset(BaseModel):
    id: str
    park_id: str
    type: AssetType
    name: str
    rated_power_kw: float = Field(ge=0)
    status: AssetStatus = AssetStatus.NORMAL
    effective_from: datetime
    effective_to: datetime | None = None

    @property
    def is_available(self) -> bool:
        return self.status in {AssetStatus.NORMAL, AssetStatus.DERATED}


class StorageSpec(BaseModel):
    """储能参数。

    符号约定见 docs/03 §1.1：storage.power 正值放电、负值充电。
    本模型中的 max_charge_kw / max_discharge_kw 均为非负的功率上限。
    """

    asset_id: str
    capacity_kwh: float = Field(gt=0)
    soc_min_percent: float = Field(ge=0, le=100)
    soc_max_percent: float = Field(ge=0, le=100)
    eta_charge: float = Field(gt=0, le=1)
    eta_discharge: float = Field(gt=0, le=1)
    max_charge_kw: float = Field(ge=0)
    max_discharge_kw: float = Field(ge=0)
    degradation_cost_per_kwh: float = Field(ge=0, description="单位吞吐衰减成本，元/kWh")

    @model_validator(mode="after")
    def _check_soc_range(self) -> Self:
        if self.soc_min_percent >= self.soc_max_percent:
            raise ValueError(
                f"soc_min_percent({self.soc_min_percent}) 必须小于 "
                f"soc_max_percent({self.soc_max_percent})"
            )
        return self

    @property
    def usable_energy_kwh(self) -> float:
        return self.capacity_kwh * (self.soc_max_percent - self.soc_min_percent) / 100.0

    def energy_at(self, soc_percent: float) -> float:
        return self.capacity_kwh * soc_percent / 100.0

    def soc_at(self, energy_kwh: float) -> float:
        return energy_kwh / self.capacity_kwh * 100.0


class DeviceParameterVersion(BaseModel):
    id: str
    park_id: str
    version: int = Field(ge=0)
    effective_from: datetime
    created_at: datetime
    storage_spec: StorageSpec
    grid_connection: GridConnection

    @model_validator(mode="after")
    def _check_grid_limits(self) -> Self:
        if self.grid_connection.export_limit_kw > self.grid_connection.capacity_kw:
            raise ValueError("export_limit_kw must not exceed capacity_kw")
        return self


class PvSpec(BaseModel):
    asset_id: str
    installed_kwp: float = Field(gt=0)
    inverter_limit_kw: float = Field(gt=0)


class MeterPoint(BaseModel):
    """测点定义。

    external_code 用于外部系统编码到内部 point_id 的映射，
    真实数据经 /telemetry:batch-ingest 接入时据此定位测点（docs/07 ADR-008）。
    """

    id: str
    asset_id: str
    code: str
    metric: MetricCode
    unit: str
    external_code: str | None = None
