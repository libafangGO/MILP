"""收益核算与执行对比模型。

收益勾稽是阶段一验收的硬指标，因此在模型层面就强制校验，
避免各处各自计算导致口径漂移。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, Field, model_validator

from energy_domain.enums import ExecutionStatus

_TOLERANCE_YUAN = 0.01


class ExecutionPoint(BaseModel):
    plan_id: str
    asset_id: str
    ts: datetime
    planned_kw: float
    actual_kw: float
    planned_soc_percent: float = Field(ge=0, le=100)
    actual_soc_percent: float = Field(ge=0, le=100)
    status: ExecutionStatus = ExecutionStatus.ON_TRACK


class BenefitResult(BaseModel):
    """日收益结果。

    勾稽关系（docs/03 §2.7）：
        gross_benefit = baseline_cost - optimized_cost
        net_benefit   = gross_benefit - degradation_cost - storage_start_cost
    """

    id: str
    park_id: str
    period_start: date
    baseline_cost_yuan: float
    optimized_cost_yuan: float
    energy_cost_yuan: float
    export_revenue_yuan: float
    dr_execution_cost_yuan: float = Field(default=0.0, ge=0)
    degradation_cost_yuan: float = Field(ge=0)
    charge_start_count: int = Field(default=0, ge=0)
    discharge_start_count: int = Field(default=0, ge=0)
    charge_start_cost_yuan: float = Field(default=0.0, ge=0)
    discharge_start_cost_yuan: float = Field(default=0.0, ge=0)
    storage_start_cost_yuan: float = Field(default=0.0, ge=0)
    gross_benefit_yuan: float
    net_benefit_yuan: float
    throughput_kwh: float = Field(ge=0)
    equivalent_cycles: float = Field(ge=0)
    calculation_note: str = ""

    @model_validator(mode="after")
    def _check_reconciliation(self) -> Self:
        expected_gross = self.baseline_cost_yuan - self.optimized_cost_yuan
        if abs(expected_gross - self.gross_benefit_yuan) > _TOLERANCE_YUAN:
            raise ValueError(
                "毛收益不勾稽："
                f"baseline({self.baseline_cost_yuan}) - optimized({self.optimized_cost_yuan})"
                f" = {expected_gross}，但 gross_benefit_yuan = {self.gross_benefit_yuan}"
            )

        expected_start_cost = self.charge_start_cost_yuan + self.discharge_start_cost_yuan
        if abs(expected_start_cost - self.storage_start_cost_yuan) > _TOLERANCE_YUAN:
            raise ValueError(
                "启动成本不勾稽："
                f"charge_start({self.charge_start_cost_yuan})"
                f" + discharge_start({self.discharge_start_cost_yuan})"
                f" = {expected_start_cost}，但 storage_start_cost_yuan = "
                f"{self.storage_start_cost_yuan}"
            )

        expected_net = (
            self.gross_benefit_yuan
            - self.degradation_cost_yuan
            - self.storage_start_cost_yuan
        )
        if abs(expected_net - self.net_benefit_yuan) > _TOLERANCE_YUAN:
            raise ValueError(
                "净收益不勾稽："
                f"gross({self.gross_benefit_yuan}) - degradation({self.degradation_cost_yuan})"
                f" - storage_start({self.storage_start_cost_yuan})"
                f" = {expected_net}，但 net_benefit_yuan = {self.net_benefit_yuan}"
            )

        expected_optimized = (
            self.energy_cost_yuan - self.export_revenue_yuan + self.dr_execution_cost_yuan
        )
        if abs(expected_optimized - self.optimized_cost_yuan) > _TOLERANCE_YUAN:
            raise ValueError(
                "优化后成本不勾稽："
                f"energy_cost({self.energy_cost_yuan}) - export_revenue({self.export_revenue_yuan})"
                f" + dr_execution({self.dr_execution_cost_yuan})"
                f" = {expected_optimized}，但 optimized_cost_yuan = {self.optimized_cost_yuan}"
            )
        return self
