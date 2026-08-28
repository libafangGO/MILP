"""Daily execution review APIs."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel

from energy_api.deps import RequestIdDep, SessionDep
from energy_api.repositories.execution_repository import ExecutionPointRecord, ExecutionRepository
from energy_api.repositories.optimization_repository import (
    OptimizationRepository,
    StoredOptimization,
)
from energy_api.response import Envelope, ok

router = APIRouter(prefix="/reviews", tags=["reviews"])


class ExecutionPointResponse(BaseModel):
    time: datetime
    planned_kw: float
    actual_kw: float
    planned_soc_percent: float
    actual_soc_percent: float
    status: str


class ReviewBenefitResponse(BaseModel):
    baseline_cost_yuan: float
    optimized_cost_yuan: float
    dr_execution_cost_yuan: float = 0.0
    gross_benefit_yuan: float
    degradation_cost_yuan: float
    charge_start_count: int
    discharge_start_count: int
    charge_start_cost_yuan: float
    discharge_start_cost_yuan: float
    storage_start_cost_yuan: float
    net_benefit_yuan: float
    throughput_kwh: float
    equivalent_cycles: float
    calculation_note: str


class DailyReviewResponse(BaseModel):
    park_id: str
    day: date
    plan_id: str
    plan_status: str
    execution_points: list[ExecutionPointResponse]
    benefit: ReviewBenefitResponse


@router.get("/daily", response_model=Envelope[DailyReviewResponse])
def get_daily_review(
    request_id: RequestIdDep,
    session: SessionDep,
    park_id: str = Query(description="园区 ID"),
    day: date = Query(description="复盘日期"),
) -> Envelope[DailyReviewResponse]:
    stored = OptimizationRepository(session).latest_plan(park_id=park_id, plan_date=day)
    execution_points = ExecutionRepository(session).list_by_plan(stored.plan.id)
    return ok(request_id, _to_response(stored, execution_points))


def _to_response(
    stored: StoredOptimization,
    execution_points: list[ExecutionPointRecord],
) -> DailyReviewResponse:
    return DailyReviewResponse(
        park_id=stored.plan.park_id,
        day=stored.plan.plan_date,
        plan_id=stored.plan.id,
        plan_status=stored.plan.status.value,
        execution_points=[
            ExecutionPointResponse(
                time=point.ts,
                planned_kw=point.planned_kw,
                actual_kw=point.actual_kw,
                planned_soc_percent=point.planned_soc_percent,
                actual_soc_percent=point.actual_soc_percent,
                status=point.status,
            )
            for point in execution_points
        ],
        benefit=ReviewBenefitResponse(
            baseline_cost_yuan=stored.benefit.baseline_cost_yuan,
            optimized_cost_yuan=stored.benefit.optimized_cost_yuan,
            dr_execution_cost_yuan=stored.benefit.dr_execution_cost_yuan,
            gross_benefit_yuan=stored.benefit.gross_benefit_yuan,
            degradation_cost_yuan=stored.benefit.degradation_cost_yuan,
            charge_start_count=stored.benefit.charge_start_count,
            discharge_start_count=stored.benefit.discharge_start_count,
            charge_start_cost_yuan=stored.benefit.charge_start_cost_yuan,
            discharge_start_cost_yuan=stored.benefit.discharge_start_cost_yuan,
            storage_start_cost_yuan=stored.benefit.storage_start_cost_yuan,
            net_benefit_yuan=stored.benefit.net_benefit_yuan,
            throughput_kwh=stored.benefit.throughput_kwh,
            equivalent_cycles=stored.benefit.equivalent_cycles,
            calculation_note=stored.benefit.calculation_note,
        ),
    )
