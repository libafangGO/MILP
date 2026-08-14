"""优化小闭环返回模型。"""

from __future__ import annotations

from pydantic import BaseModel

from energy_domain import BenefitResult, DispatchPlan, OptimizationRun


class OptimizationResult(BaseModel):
    run: OptimizationRun
    plan: DispatchPlan
    benefit: BenefitResult
