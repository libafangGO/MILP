"""Forecast run APIs."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Query
from pydantic import BaseModel
from starlette import status

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories import ForecastRepository, TelemetryRepository
from energy_api.response import Envelope, ok
from energy_core.errors import ValidationError
from energy_core.timegrid import require_aware
from energy_domain import ForecastPoint, ForecastPurpose, ForecastRun, ForecastTarget, RunStatus
from energy_forecasting import forecast_load_same_time_average, forecast_pv_same_time_average

router = APIRouter(tags=["forecasts"])


class CreateForecastRunRequest(BaseModel):
    park_id: str
    target: ForecastTarget
    horizon_start: datetime


class ForecastRunDetail(BaseModel):
    run: ForecastRun
    points: list[ForecastPoint]


class ForecastRunList(BaseModel):
    items: list[ForecastRun]
    total: int


@router.post(
    "/forecasts/runs",
    response_model=Envelope[ForecastRunDetail],
    status_code=status.HTTP_201_CREATED,
)
def create_forecast_run(
    payload: CreateForecastRunRequest,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[ForecastRunDetail]:
    horizon_start = require_aware(payload.horizon_start, field="horizon_start")
    horizon_end = horizon_start + timedelta(days=1)
    run_id = _run_id(payload.target, horizon_start)

    telemetry_repo = TelemetryRepository(session)
    if payload.target == ForecastTarget.LOAD:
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
        if not history:
            raise ValidationError("负荷预测缺少历史负荷时序", target=payload.target.value)
        forecast = forecast_load_same_time_average(
            run_id,
            history,
            horizon_start,
            horizon_end,
            actuals=actuals,
        )
        model_name = "same_time_average"
    elif payload.target == ForecastTarget.PV:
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
        if not history:
            raise ValidationError("光伏预测缺少历史光伏时序", target=payload.target.value)
        forecast = forecast_pv_same_time_average(
            run_id,
            history,
            horizon_start,
            horizon_end,
            actuals=actuals,
        )
        model_name = "pv_same_time_average"
    else:
        raise ValidationError("阶段一不实现电价预测模型", target=payload.target.value)

    now = clock.now()
    run = ForecastRun(
        id=run_id,
        park_id=payload.park_id,
        target=payload.target,
        issue_time=now,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        model_name=model_name,
        model_version="baseline-v1",
        baseline_model=model_name,
        status=RunStatus.SUCCEEDED,
        metrics=forecast.metrics,
        metrics_baseline=forecast.metrics,
        created_at=now,
    )
    created = ForecastRepository(session).create_run(run, forecast.points)
    return ok(request_id, ForecastRunDetail(run=created, points=forecast.points))


@router.get("/forecasts/runs/{run_id}", response_model=Envelope[ForecastRunDetail])
def get_forecast_run(
    run_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[ForecastRunDetail]:
    run, points = ForecastRepository(session).get_run_with_points(run_id)
    return ok(request_id, ForecastRunDetail(run=run, points=points))


@router.get("/forecasts/runs", response_model=Envelope[ForecastRunList])
def list_forecast_runs(
    request_id: RequestIdDep,
    session: SessionDep,
    park_id: str = Query(description="园区 ID"),
    purpose: ForecastPurpose | None = Query(default=None, description="预测用途筛选"),
) -> Envelope[ForecastRunList]:
    runs = ForecastRepository(session).list_runs(park_id, purpose=purpose)
    return ok(request_id, ForecastRunList(items=runs, total=len(runs)))


def _run_id(target: ForecastTarget, horizon_start: datetime) -> str:
    stamp = horizon_start.strftime("%Y%m%d")
    return f"fc_{target.value.lower()}_{stamp}_{uuid.uuid4().hex[:8]}"
