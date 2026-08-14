"""Optimization run and dispatch plan APIs."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from starlette import status

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories.forecast_repository import ForecastRepository
from energy_api.repositories.optimization_repository import (
    OptimizationRepository,
    StoredOptimization,
)
from energy_api.repositories.park_repository import ParkRepository
from energy_api.repositories.tariff_repository import TariffRepository
from energy_api.response import Envelope, ok
from energy_core.errors import ValidationError
from energy_core.timegrid import POINTS_PER_DAY, require_aware, validate_day_grid
from energy_domain import (
    DispatchPoint,
    ForecastTarget,
    ObjectiveProfile,
    OptimizationParameters,
    SnapshotContent,
    TerminalSocPolicy,
)
from energy_optimizer import solve_dispatch
from energy_simulator import dynamic_price_series

router = APIRouter(tags=["optimization"])


class ForecastRunIds(BaseModel):
    load: str
    pv: str


class CreateOptimizationRunRequest(BaseModel):
    park_id: str
    mode: Literal["DAY_AHEAD"]
    start_time: datetime
    interval_minutes: int = Field(default=15)
    forecast_run_ids: ForecastRunIds
    tariff_plan_id: str
    objective_profile: ObjectiveProfile = ObjectiveProfile.STAGE_1_ARBITRAGE
    parameter_version: str = "opt-param-v1"
    initial_soc_percent: float = Field(ge=0, le=100)
    terminal_soc_policy: TerminalSocPolicy = TerminalSocPolicy.EQUAL_INITIAL
    terminal_soc_tolerance_percent: float = Field(default=1.0, ge=0, le=10)
    grid_import_cap_kw: float | None = Field(default=None, ge=0)
    demand_price_yuan_per_kw_day: float | None = Field(default=None, ge=0)
    dr_start_time: str | None = None
    dr_end_time: str | None = None
    dr_max_kw: float | None = Field(default=None, ge=0)
    dr_energy_kwh: float | None = Field(default=None, ge=0)
    dr_execution_cost_yuan_per_kwh: float | None = Field(default=None, ge=0)


class RecalculateDispatchPlanRequest(BaseModel):
    initial_soc_percent: float | None = Field(default=None, ge=0, le=100)
    terminal_soc_tolerance_percent: float | None = Field(default=None, ge=0, le=10)
    solver_time_limit_seconds: float | None = Field(default=None, gt=0)
    mip_gap: float | None = Field(default=None, ge=0, le=1)


class DispatchPointResponse(BaseModel):
    time: datetime
    charge_kw: float
    discharge_kw: float
    storage_power_kw: float
    planned_soc_percent: float
    grid_import_kw: float
    grid_export_kw: float
    pv_curtail_kw: float = 0.0
    dr_kw: float = 0.0
    reason_codes: list[str]
    marginal_benefit_yuan: float


class BenefitSummaryResponse(BaseModel):
    baseline_cost_yuan: float
    optimized_cost_yuan: float
    energy_cost_yuan: float
    export_revenue_yuan: float
    dr_execution_cost_yuan: float = 0.0
    gross_benefit_yuan: float
    degradation_cost_yuan: float
    net_benefit_yuan: float
    throughput_kwh: float
    equivalent_cycles: float


class OptimizationDetailResponse(BaseModel):
    run_id: str
    snapshot_id: str
    plan_id: str
    park_id: str
    plan_date: date
    version: int
    objective_profile: ObjectiveProfile
    status: str
    plan_status: str
    solver: str
    gap: float | None
    solve_seconds: float
    summary: BenefitSummaryResponse
    points: list[DispatchPointResponse]


class DispatchPlanListResponse(BaseModel):
    items: list[OptimizationDetailResponse]
    total: int


@router.post(
    "/optimization/runs",
    response_model=Envelope[OptimizationDetailResponse],
    status_code=status.HTTP_201_CREATED,
)
def create_optimization_run(
    payload: CreateOptimizationRunRequest,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[OptimizationDetailResponse]:
    snapshot = _snapshot_from_request(payload, session)
    result = solve_dispatch(snapshot)
    repo = OptimizationRepository(session)
    version = repo.next_version(park_id=snapshot.park_id, plan_date=snapshot.plan_date)
    snapshot_id = _snapshot_id(snapshot.plan_date)
    stored = repo.create_success(
        result=result,
        snapshot_id=snapshot_id,
        snapshot_checksum=_checksum(snapshot.model_dump(mode="json")),
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=clock.now(),
        version=version,
    )
    return ok(request_id, _to_detail(stored))


@router.get(
    "/optimization/runs/{run_id}",
    response_model=Envelope[OptimizationDetailResponse],
)
def get_optimization_run(
    run_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[OptimizationDetailResponse]:
    repo = OptimizationRepository(session)
    run = repo.get_run(run_id)
    plans = repo.list_plans(park_id=run.park_id)
    for stored in plans:
        if stored.run.id == run_id:
            return ok(request_id, _to_detail(stored))
    raise ValidationError("优化任务尚未生成计划", run_id=run_id)


@router.get(
    "/dispatch-plans/{plan_id}",
    response_model=Envelope[OptimizationDetailResponse],
)
def get_dispatch_plan(
    plan_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[OptimizationDetailResponse]:
    stored = OptimizationRepository(session).get_plan(plan_id)
    return ok(request_id, _to_detail(stored))


@router.get("/dispatch-plans", response_model=Envelope[DispatchPlanListResponse])
def list_dispatch_plans(
    request_id: RequestIdDep,
    session: SessionDep,
    park_id: str = Query(description="园区 ID"),
    plan_date: date | None = Query(default=None),
) -> Envelope[DispatchPlanListResponse]:
    plans = OptimizationRepository(session).list_plans(park_id=park_id, plan_date=plan_date)
    items = [_to_detail(plan) for plan in plans]
    return ok(request_id, DispatchPlanListResponse(items=items, total=len(items)))


@router.post(
    "/dispatch-plans/{plan_id}:publish",
    response_model=Envelope[OptimizationDetailResponse],
)
def publish_dispatch_plan(
    plan_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[OptimizationDetailResponse]:
    stored = OptimizationRepository(session).publish_plan(plan_id, published_at=clock.now())
    return ok(request_id, _to_detail(stored))


@router.post(
    "/dispatch-plans/{plan_id}:recalculate",
    response_model=Envelope[OptimizationDetailResponse],
    status_code=status.HTTP_201_CREATED,
)
def recalculate_dispatch_plan(
    plan_id: str,
    payload: RecalculateDispatchPlanRequest,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[OptimizationDetailResponse]:
    repo = OptimizationRepository(session)
    stored = repo.get_plan(plan_id)
    snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
    snapshot = _apply_recalculate_overrides(snapshot, payload)
    result = solve_dispatch(snapshot)
    version = repo.next_version(park_id=snapshot.park_id, plan_date=snapshot.plan_date)
    snapshot_id = _snapshot_id(snapshot.plan_date)
    created = repo.create_success(
        result=result,
        snapshot_id=snapshot_id,
        snapshot_checksum=_checksum(snapshot.model_dump(mode="json")),
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=clock.now(),
        version=version,
    )
    return ok(request_id, _to_detail(created))


def _snapshot_from_request(
    payload: CreateOptimizationRunRequest,
    session: SessionDep,
) -> SnapshotContent:
    if payload.interval_minutes != 15:
        raise ValidationError(
            "阶段一优化只支持 15 分钟粒度",
            interval_minutes=payload.interval_minutes,
        )
    start_time = require_aware(payload.start_time, field="start_time")
    grid = [start_time + timedelta(minutes=15 * index) for index in range(POINTS_PER_DAY)]
    validate_day_grid(grid)

    forecast_repo = ForecastRepository(session)
    load_run, load_points = forecast_repo.get_run_with_points(payload.forecast_run_ids.load)
    pv_run, pv_points = forecast_repo.get_run_with_points(payload.forecast_run_ids.pv)
    if load_run.park_id != payload.park_id or pv_run.park_id != payload.park_id:
        raise ValidationError("预测任务园区与优化请求不一致", park_id=payload.park_id)
    if load_run.target != ForecastTarget.LOAD or pv_run.target != ForecastTarget.PV:
        raise ValidationError("预测任务类型不匹配")
    if [point.ts for point in load_points] != grid or [point.ts for point in pv_points] != grid:
        raise ValidationError("预测点必须与优化日期 96 点网格一致")

    tariff = TariffRepository(session).get_plan(payload.tariff_plan_id)
    if tariff.park_id != payload.park_id:
        raise ValidationError("电价方案园区与优化请求不一致", tariff_plan_id=tariff.id)
    park_repo = ParkRepository(session)
    storage_spec = park_repo.get_storage_spec(payload.park_id)
    grid_connection = park_repo.get_grid_connection(payload.park_id)
    prices = dynamic_price_series(start_time.date())
    return SnapshotContent(
        park_id=payload.park_id,
        plan_date=start_time.date(),
        timestamps=grid,
        forecast_load_kw=[point.p50 for point in load_points],
        forecast_pv_kw=[point.p50 for point in pv_points],
        tariff_price_yuan_per_kwh=prices,
        export_price_yuan_per_kwh=tariff.export_price_yuan_per_kwh,
        storage_spec=storage_spec,
        grid_connection=grid_connection,
        initial_soc_percent=payload.initial_soc_percent,
        available_charge_kw=[storage_spec.max_charge_kw] * POINTS_PER_DAY,
        available_discharge_kw=[storage_spec.max_discharge_kw] * POINTS_PER_DAY,
        parameters=OptimizationParameters(
            objective_profile=payload.objective_profile,
            terminal_soc_policy=payload.terminal_soc_policy,
            terminal_soc_tolerance_percent=payload.terminal_soc_tolerance_percent,
            parameter_version=payload.parameter_version,
            grid_import_cap_kw=payload.grid_import_cap_kw,
            demand_price_yuan_per_kw_day=payload.demand_price_yuan_per_kw_day,
            dr_start_time=payload.dr_start_time,
            dr_end_time=payload.dr_end_time,
            dr_max_kw=payload.dr_max_kw,
            dr_energy_kwh=payload.dr_energy_kwh,
            dr_execution_cost_yuan_per_kwh=payload.dr_execution_cost_yuan_per_kwh,
        ),
    )


def _apply_recalculate_overrides(
    snapshot: SnapshotContent,
    payload: RecalculateDispatchPlanRequest,
) -> SnapshotContent:
    parameters = snapshot.parameters.model_copy(
        update={
            key: value
            for key, value in {
                "terminal_soc_tolerance_percent": payload.terminal_soc_tolerance_percent,
                "solver_time_limit_seconds": payload.solver_time_limit_seconds,
                "mip_gap": payload.mip_gap,
            }.items()
            if value is not None
        }
    )
    updates: dict[str, Any] = {"parameters": parameters}
    if payload.initial_soc_percent is not None:
        updates["initial_soc_percent"] = payload.initial_soc_percent
    return snapshot.model_copy(update=updates, deep=True)


def _to_detail(stored: StoredOptimization) -> OptimizationDetailResponse:
    return OptimizationDetailResponse(
        run_id=stored.run.id,
        snapshot_id=stored.run.snapshot_id,
        plan_id=stored.plan.id,
        park_id=stored.plan.park_id,
        plan_date=stored.plan.plan_date,
        version=stored.plan.version,
        objective_profile=stored.run.objective_profile,
        status=stored.run.status.value,
        plan_status=stored.plan.status.value,
        solver=stored.run.solver,
        gap=stored.run.gap,
        solve_seconds=stored.run.solve_seconds,
        summary=BenefitSummaryResponse(
            baseline_cost_yuan=stored.benefit.baseline_cost_yuan,
            optimized_cost_yuan=stored.benefit.optimized_cost_yuan,
            energy_cost_yuan=stored.benefit.energy_cost_yuan,
            export_revenue_yuan=stored.benefit.export_revenue_yuan,
            dr_execution_cost_yuan=stored.benefit.dr_execution_cost_yuan,
            gross_benefit_yuan=stored.benefit.gross_benefit_yuan,
            degradation_cost_yuan=stored.benefit.degradation_cost_yuan,
            net_benefit_yuan=stored.benefit.net_benefit_yuan,
            throughput_kwh=stored.benefit.throughput_kwh,
            equivalent_cycles=stored.benefit.equivalent_cycles,
        ),
        points=[_point_response(point) for point in stored.plan.points],
    )


def _point_response(point: DispatchPoint) -> DispatchPointResponse:
    return DispatchPointResponse(
        time=point.ts,
        charge_kw=point.charge_kw,
        discharge_kw=point.discharge_kw,
        storage_power_kw=point.storage_power_kw,
        planned_soc_percent=point.planned_soc_percent,
        grid_import_kw=point.grid_import_kw,
        grid_export_kw=point.grid_export_kw,
        pv_curtail_kw=point.pv_curtail_kw,
        dr_kw=point.dr_kw,
        reason_codes=[code.value for code in point.reason_codes],
        marginal_benefit_yuan=point.marginal_benefit_yuan,
    )


def _snapshot_id(plan_date: date) -> str:
    return f"snap_{plan_date.strftime('%Y%m%d')}_{uuid.uuid4().hex[:8]}"


def _checksum(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
