"""Stage-one workflow orchestration APIs."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from starlette import status

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories import ForecastRepository, TelemetryRepository
from energy_api.repositories.execution_repository import ExecutionRepository
from energy_api.repositories.optimization_repository import (
    OptimizationRepository,
    StoredOptimization,
)
from energy_api.repositories.park_repository import ParkRepository
from energy_api.repositories.tariff_repository import TariffRepository
from energy_api.response import Envelope, ok
from energy_api.services.execution_replay import (
    execution_record_from_replay_point,
    replay_execution,
)
from energy_core.errors import NotFoundError
from energy_core.timegrid import POINTS_PER_DAY, fixed_demo_day_grid, validate_day_grid
from energy_domain import (
    ExecutionCommitments,
    ForecastRun,
    ForecastTarget,
    ObjectiveProfile,
    OptimizationParameters,
    RunStatus,
    SnapshotContent,
    TerminalSocPolicy,
)
from energy_forecasting import forecast_load_same_time_average, forecast_pv_same_time_average
from energy_optimizer import solve_dispatch
from energy_simulator import dynamic_price_series

router = APIRouter(prefix="/workflows", tags=["workflows"])


class DayAheadWorkflowRequest(BaseModel):
    park_id: str
    plan_date: date | None = None
    initial_soc_percent: float = Field(default=50.0, ge=0, le=100)
    run_days: int = Field(default=1, ge=1, le=30)


class DayAheadWorkflowResult(BaseModel):
    park_id: str
    plan_date: date
    load_forecast_run_id: str
    pv_forecast_run_id: str
    optimization_run_id: str
    plan_id: str
    plan_status: str
    point_count: int
    execution_point_count: int
    net_benefit_yuan: float
    run_days: int
    days: list[DayAheadWorkflowDayResult]


class DayAheadWorkflowDayResult(BaseModel):
    park_id: str
    plan_date: date
    load_forecast_run_id: str
    pv_forecast_run_id: str
    optimization_run_id: str
    plan_id: str
    plan_status: str
    point_count: int
    execution_point_count: int
    final_soc_percent: float
    net_benefit_yuan: float


@router.post(
    "/day-ahead:run",
    response_model=Envelope[DayAheadWorkflowResult],
    status_code=status.HTTP_201_CREATED,
    operation_id="run_day_ahead_workflow",
)
@router.post(
    "/day-ahead/run",
    response_model=Envelope[DayAheadWorkflowResult],
    status_code=status.HTTP_201_CREATED,
    operation_id="run_day_ahead_workflow_alias",
)
def run_day_ahead_workflow(
    payload: DayAheadWorkflowRequest,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[DayAheadWorkflowResult]:
    start_date = payload.plan_date or clock.now().date()
    days: list[DayAheadWorkflowDayResult] = []
    previous_day_soc = _latest_previous_day_final_soc(
        session=session,
        park_id=payload.park_id,
        plan_date=start_date,
    )
    current_soc = (
        previous_day_soc if previous_day_soc is not None else payload.initial_soc_percent
    )
    for index in range(payload.run_days):
        day = _run_one_day(
            session=session,
            clock_now=clock.now(),
            park_id=payload.park_id,
            plan_date=start_date + timedelta(days=index),
            initial_soc_percent=current_soc,
        )
        days.append(day)
        current_soc = day.final_soc_percent
    return ok(
        request_id,
        DayAheadWorkflowResult(
            park_id=days[0].park_id,
            plan_date=days[0].plan_date,
            load_forecast_run_id=days[0].load_forecast_run_id,
            pv_forecast_run_id=days[0].pv_forecast_run_id,
            optimization_run_id=days[0].optimization_run_id,
            plan_id=days[0].plan_id,
            plan_status=days[0].plan_status,
            point_count=days[0].point_count,
            execution_point_count=days[0].execution_point_count,
            net_benefit_yuan=days[0].net_benefit_yuan,
            run_days=payload.run_days,
            days=days,
        ),
    )


def _latest_previous_day_final_soc(
    *,
    session: SessionDep,
    park_id: str,
    plan_date: date,
) -> float | None:
    """Use the previous day's executed terminal SOC when continuing a workflow.

    A workflow may be triggered once per day instead of with ``run_days > 1``.
    In that case the request default must not reset the physical state to 50%.
    Published plans remain immutable; this only supplies the next optimization's
    initial condition.
    """
    try:
        previous = OptimizationRepository(session).latest_plan(
            park_id=park_id,
            plan_date=plan_date - timedelta(days=1),
        )
    except NotFoundError:
        return None

    execution_points = ExecutionRepository(session).list_by_plan(previous.plan.id)
    if execution_points:
        return execution_points[-1].actual_soc_percent
    if previous.plan.points:
        return previous.plan.points[-1].planned_soc_percent
    return None


def _run_one_day(
    *,
    session: SessionDep,
    clock_now: datetime,
    park_id: str,
    plan_date: date,
    initial_soc_percent: float,
) -> DayAheadWorkflowDayResult:
    load_run_id = _create_forecast_run(
        session=session,
        clock_now=clock_now,
        park_id=park_id,
        target=ForecastTarget.LOAD,
        plan_date=plan_date,
    )
    pv_run_id = _create_forecast_run(
        session=session,
        clock_now=clock_now,
        park_id=park_id,
        target=ForecastTarget.PV,
        plan_date=plan_date,
    )
    stored = _create_and_publish_plan(
        session=session,
        clock_now=clock_now,
        park_id=park_id,
        plan_date=plan_date,
        load_run_id=load_run_id,
        pv_run_id=pv_run_id,
        initial_soc_percent=initial_soc_percent,
    )
    snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
    actual_load_kw = _actual_series_for_day(
        session=session,
        point_id="mp_load_total",
        plan_date=plan_date,
    )
    actual_pv_kw = _actual_series_for_day(
        session=session,
        point_id="mp_pv_power",
        plan_date=plan_date,
    )
    if actual_load_kw is None or actual_pv_kw is None:
        execution = ExecutionRepository(session).upsert_from_plan(
            stored.plan,
            storage_spec=snapshot.storage_spec,
            initial_soc_percent=snapshot.initial_soc_percent,
        )
    else:
        replay = replay_execution(
            stored.plan,
            storage_spec=snapshot.storage_spec,
            initial_soc_percent=snapshot.initial_soc_percent,
            actual_load_kw=actual_load_kw,
            actual_pv_kw=actual_pv_kw,
            available_charge_kw=snapshot.available_charge_kw,
            available_discharge_kw=snapshot.available_discharge_kw,
            commitments=snapshot.execution_commitments,
        )
        execution = ExecutionRepository(session).upsert_records(
            [
                execution_record_from_replay_point(plan_id=stored.plan.id, point=point)
                for point in replay.points
            ]
        )
    return DayAheadWorkflowDayResult(
        park_id=park_id,
        plan_date=plan_date,
        load_forecast_run_id=load_run_id,
        pv_forecast_run_id=pv_run_id,
        optimization_run_id=stored.run.id,
        plan_id=stored.plan.id,
        plan_status=stored.plan.status.value,
        point_count=len(stored.plan.points),
        execution_point_count=execution.point_count,
        final_soc_percent=execution.final_soc_percent,
        net_benefit_yuan=stored.benefit.net_benefit_yuan,
    )


def _actual_series_for_day(
    *,
    session: SessionDep,
    point_id: str,
    plan_date: date,
) -> list[float] | None:
    grid = fixed_demo_day_grid(plan_date)
    points = TelemetryRepository(session).query(
        point_ids=[point_id],
        start=grid[0],
        end=grid[-1] + timedelta(minutes=15),
        limit=10_000,
    )
    by_ts = {point.ts: point.value for point in points}
    values = [by_ts.get(ts) for ts in grid]
    if any(value is None for value in values):
        return None
    return [float(value) for value in values if value is not None]


def _create_forecast_run(
    *,
    session: SessionDep,
    clock_now: datetime,
    park_id: str,
    target: ForecastTarget,
    plan_date: date,
) -> str:
    horizon = fixed_demo_day_grid(plan_date)
    horizon_start = horizon[0]
    horizon_end = horizon[-1] + timedelta(minutes=15)
    run_id = f"fc_{target.value.lower()}_{plan_date.strftime('%Y%m%d')}_{uuid.uuid4().hex[:8]}"
    telemetry_repo = TelemetryRepository(session)
    if target == ForecastTarget.LOAD:
        history = telemetry_repo.query(
            point_ids=["mp_load_total"],
            start=horizon_start - timedelta(days=14),
            end=horizon_start,
            limit=20_000,
        )
        actuals = telemetry_repo.query(
            point_ids=["mp_load_total"],
            start=horizon_start,
            end=horizon_end,
            limit=10_000,
        )
        forecast = forecast_load_same_time_average(
            run_id,
            history,
            horizon_start,
            horizon_end,
            actuals=actuals,
        )
        model_name = "same_time_average"
    else:
        history = telemetry_repo.query(
            point_ids=["mp_pv_power"],
            start=horizon_start - timedelta(days=14),
            end=horizon_start,
            limit=20_000,
        )
        actuals = telemetry_repo.query(
            point_ids=["mp_pv_power"],
            start=horizon_start,
            end=horizon_end,
            limit=10_000,
        )
        forecast = forecast_pv_same_time_average(
            run_id,
            history,
            horizon_start,
            horizon_end,
            actuals=actuals,
        )
        model_name = "pv_same_time_average"

    run = ForecastRun(
        id=run_id,
        park_id=park_id,
        target=target,
        issue_time=clock_now,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        model_name=model_name,
        model_version="baseline-v1",
        baseline_model=model_name,
        status=RunStatus.SUCCEEDED,
        metrics=forecast.metrics,
        metrics_baseline=forecast.metrics,
        created_at=clock_now,
    )
    ForecastRepository(session).create_run(run, forecast.points)
    return run_id


def _create_and_publish_plan(
    *,
    session: SessionDep,
    clock_now: datetime,
    park_id: str,
    plan_date: date,
    load_run_id: str,
    pv_run_id: str,
    initial_soc_percent: float,
) -> StoredOptimization:
    snapshot = _snapshot_from_forecasts(
        session=session,
        park_id=park_id,
        plan_date=plan_date,
        load_run_id=load_run_id,
        pv_run_id=pv_run_id,
        initial_soc_percent=initial_soc_percent,
    )
    result = solve_dispatch(snapshot)
    repo = OptimizationRepository(session)
    version = repo.next_version(park_id=park_id, plan_date=plan_date)
    snapshot_id = f"snap_{plan_date.strftime('%Y%m%d')}_{uuid.uuid4().hex[:8]}"
    stored = repo.create_success(
        result=result,
        snapshot_id=snapshot_id,
        snapshot_checksum=_checksum(snapshot.model_dump(mode="json")),
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=clock_now,
        version=version,
        is_dr_reference=True,
    )
    return repo.publish_plan(stored.plan.id, published_at=clock_now)


def _snapshot_from_forecasts(
    *,
    session: SessionDep,
    park_id: str,
    plan_date: date,
    load_run_id: str,
    pv_run_id: str,
    initial_soc_percent: float,
) -> SnapshotContent:
    grid = fixed_demo_day_grid(plan_date)
    validate_day_grid(grid)
    forecast_repo = ForecastRepository(session)
    load_run, load_points = forecast_repo.get_run_with_points(load_run_id)
    pv_run, pv_points = forecast_repo.get_run_with_points(pv_run_id)
    if load_run.target != ForecastTarget.LOAD or pv_run.target != ForecastTarget.PV:
        raise ValueError("预测任务类型不匹配")
    tariff = TariffRepository(session).get_effective_plan(park_id, plan_date)
    park_repo = ParkRepository(session)
    storage_spec = park_repo.get_storage_spec(park_id)
    grid_connection = park_repo.get_grid_connection(park_id)
    return SnapshotContent(
        park_id=park_id,
        plan_date=plan_date,
        timestamps=grid,
        forecast_load_kw=[point.p50 for point in load_points],
        forecast_pv_kw=[point.p50 for point in pv_points],
        tariff_price_yuan_per_kwh=dynamic_price_series(plan_date),
        export_price_yuan_per_kwh=tariff.export_price_yuan_per_kwh,
        storage_spec=storage_spec,
        grid_connection=grid_connection,
        initial_soc_percent=initial_soc_percent,
        available_charge_kw=[storage_spec.max_charge_kw] * POINTS_PER_DAY,
        available_discharge_kw=[storage_spec.max_discharge_kw] * POINTS_PER_DAY,
        parameters=OptimizationParameters(
            objective_profile=ObjectiveProfile.STAGE_1_ARBITRAGE,
            terminal_soc_policy=TerminalSocPolicy.EQUAL_INITIAL,
            terminal_soc_tolerance_percent=5.0,
            solver_time_limit_seconds=180.0,
            parameter_version="opt-param-v3",
        ),
        execution_commitments=ExecutionCommitments(
            terminal_soc_target_percent=initial_soc_percent,
            terminal_soc_tolerance_percent=5.0,
        ),
    )


def _checksum(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
