"""Dashboard aggregation and benefit APIs."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories.execution_repository import ExecutionPointRecord, ExecutionRepository
from energy_api.repositories.forecast_repository import ForecastRepository
from energy_api.repositories.optimization_repository import (
    OptimizationRepository,
    StoredOptimization,
)
from energy_api.repositories.park_repository import ParkRepository
from energy_api.repositories.telemetry_repository import TelemetryRepository
from energy_api.response import Envelope, ok
from energy_core.errors import NotFoundError
from energy_core.timegrid import (
    PARK_TIMEZONE,
    POINTS_PER_DAY,
    day_grid,
    fixed_demo_day_grid,
    validate_day_grid,
)
from energy_domain import (
    ForecastTarget,
    ObjectiveProfile,
    OptimizationParameters,
    QualityCode,
    SnapshotContent,
    TelemetryPoint,
)
from energy_simulator import dynamic_tariff_curve

from .service import (
    DailyEnergyTotals,
    DisplayIndicators,
    DisplaySeriesPoint,
    DisplayWeather,
    ForecastPlanValues,
    PvAllocation,
    aggregate_day,
    aggregate_energy_day_snapshot,
    build_energy_day_view_timeline,
    recommend_strategy,
)

router = APIRouter(tags=["dashboard"])


class BenefitSummary(BaseModel):
    plan_id: str
    park_id: str
    period_start: date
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
    calculation_note: str


class ParkOverview(BaseModel):
    park_id: str
    sim_time: str
    latest_plan_id: str | None
    load_kw: float
    pv_kw: float
    grid_import_kw: float
    grid_export_kw: float
    soc_percent: float
    net_benefit_yuan: float | None
    data_freshness_seconds: float | None
    risk_notes: list[str]


class EnergyFlowBranch(BaseModel):
    id: str
    from_node: str
    to_node: str
    power_kw: float
    direction: str


class EnergyFlow(BaseModel):
    park_id: str
    branches: list[EnergyFlowBranch]


class DisplaySummary(BaseModel):
    park_id: str
    period_start: datetime
    period_end: datetime
    as_of: datetime
    interval_minutes: int
    weather: DisplayWeather
    energy: DailyEnergyTotals
    pv_allocation: PvAllocation
    indicators: DisplayIndicators
    series: list[DisplaySeriesPoint]


class EnergyDayTimelinePoint(DisplaySeriesPoint):
    source: Literal["ACTUAL_EXECUTION", "FORECAST_PLAN"]


class EnergyDaySnapshot(BaseModel):
    energy: DailyEnergyTotals
    pv_allocation: PvAllocation
    indicators: DisplayIndicators
    flow: EnergyFlow
    pv_kw: float
    pv_status: str
    storage_power_kw: float
    storage_soc_percent: float
    storage_status: Literal["CHARGING", "DISCHARGING", "IDLE"]


class EnergyDayAvailability(BaseModel):
    available: bool
    reason: str | None = None


class EnergyDayView(BaseModel):
    park_id: str
    day: date
    today: date
    day_status: Literal["HISTORY", "TODAY", "FUTURE"]
    interval_minutes: int = 15
    selected_slot_start: datetime
    as_of: datetime
    selection_source: Literal["ACTUAL_EXECUTION", "FORECAST_PLAN"]
    timeline: list[EnergyDayTimelinePoint]
    snapshot: EnergyDaySnapshot | None
    availability: EnergyDayAvailability


class BenefitTrendItem(BaseModel):
    period_start: date
    plan_id: str
    objective_profile: ObjectiveProfile
    gross_benefit_yuan: float
    degradation_cost_yuan: float
    net_benefit_yuan: float


class BenefitTrend(BaseModel):
    park_id: str
    days: int
    source: str
    simulated_month_net_benefit_yuan: float
    items: list[BenefitTrendItem]


class StrategyProfileAvailability(BaseModel):
    objective_profile: ObjectiveProfile
    plan_id: str | None
    plan_date: date | None
    net_benefit_yuan: float | None


class StrategyRecommendation(BaseModel):
    park_id: str
    recommended_profile: ObjectiveProfile
    reason_codes: list[str]
    profiles: list[StrategyProfileAvailability]


class StrategyCurvePoint(BaseModel):
    ts: datetime
    value: float | None


class StrategyInputCurves(BaseModel):
    actual: list[StrategyCurvePoint]
    forecast: list[StrategyCurvePoint]


class StrategyTariffCurves(BaseModel):
    price: list[StrategyCurvePoint]


class StrategyStorageCurves(BaseModel):
    power_actual: list[StrategyCurvePoint]
    power_plan: list[StrategyCurvePoint]
    soc_actual: list[StrategyCurvePoint]
    soc_plan: list[StrategyCurvePoint]


class StrategyDayView(BaseModel):
    park_id: str
    day: date
    today: date
    day_status: Literal["HISTORY", "TODAY", "FUTURE"]
    cutoff_index: int
    plan_id: str | None
    load: StrategyInputCurves
    pv: StrategyInputCurves
    tariff: StrategyTariffCurves
    storage: StrategyStorageCurves


@router.get("/benefits/summary", response_model=Envelope[BenefitSummary])
def get_benefits_summary(
    request_id: RequestIdDep,
    session: SessionDep,
    park_id: str = Query(description="园区 ID"),
    period: str = Query(default="today"),
    day: date | None = Query(default=None),
) -> Envelope[BenefitSummary]:
    plan_date = day if day is not None else None
    stored = OptimizationRepository(session).latest_plan(park_id, plan_date)
    return ok(request_id, _benefit_summary(stored))


@router.get("/parks/{park_id}/overview", response_model=Envelope[ParkOverview])
def get_park_overview(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[ParkOverview]:
    latest = TelemetryRepository(session).latest_by_point_ids(
        [
            "mp_load_total",
            "mp_pv_power",
            "mp_grid_import",
            "mp_grid_export",
            "mp_storage_soc",
        ]
    )
    stored = _latest_plan_or_none(session, park_id)
    latest_ts = max((point.ts for point in latest.values()), default=None)
    freshness = (clock.now() - latest_ts).total_seconds() if latest_ts is not None else None
    return ok(
        request_id,
        ParkOverview(
            park_id=park_id,
            sim_time=clock.now().isoformat(),
            latest_plan_id=stored.plan.id if stored else None,
            load_kw=_latest_value(latest, "mp_load_total"),
            pv_kw=_latest_value(latest, "mp_pv_power"),
            grid_import_kw=_latest_value(latest, "mp_grid_import"),
            grid_export_kw=_latest_value(latest, "mp_grid_export"),
            soc_percent=_latest_value(latest, "mp_storage_soc", default=50.0),
            net_benefit_yuan=stored.benefit.net_benefit_yuan if stored else None,
            data_freshness_seconds=freshness,
            risk_notes=["阶段一为仿真决策，不下发真实控制指令"],
        ),
    )


@router.get("/parks/{park_id}/energy-flow", response_model=Envelope[EnergyFlow])
def get_energy_flow(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[EnergyFlow]:
    latest = TelemetryRepository(session).latest_by_point_ids(
        ["mp_load_total", "mp_pv_power", "mp_grid_import", "mp_storage_power"]
    )
    load_kw = _latest_value(latest, "mp_load_total")
    pv_kw = _latest_value(latest, "mp_pv_power")
    grid_import_kw = _latest_value(latest, "mp_grid_import")
    storage_power_kw = _latest_value(latest, "mp_storage_power")
    branches = [
        EnergyFlowBranch(
            id="pv_to_bus",
            from_node="pv",
            to_node="bus",
            power_kw=max(pv_kw, 0.0),
            direction="OUT",
        ),
        EnergyFlowBranch(
            id="grid_to_bus",
            from_node="grid",
            to_node="bus",
            power_kw=max(grid_import_kw, 0.0),
            direction="IMPORT",
        ),
        EnergyFlowBranch(
            id="storage_to_bus",
            from_node="storage" if storage_power_kw >= 0 else "bus",
            to_node="bus" if storage_power_kw >= 0 else "storage",
            power_kw=abs(storage_power_kw),
            direction="DISCHARGE" if storage_power_kw >= 0 else "CHARGE",
        ),
        EnergyFlowBranch(
            id="bus_to_load",
            from_node="bus",
            to_node="load",
            power_kw=max(load_kw, 0.0),
            direction="LOAD",
        ),
    ]
    return ok(request_id, EnergyFlow(park_id=park_id, branches=branches))


@router.get(
    "/parks/{park_id}/display-summary",
    response_model=Envelope[DisplaySummary],
)
def get_display_summary(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    day: date | None = Query(default=None),
) -> Envelope[DisplaySummary]:
    requested_day = day or clock.now().date()
    period_start = datetime.combine(requested_day, time.min, tzinfo=PARK_TIMEZONE)
    period_end = period_start + timedelta(days=1)
    point_ids = [
        "mp_load_total",
        "mp_pv_power",
        "mp_grid_import",
        "mp_grid_export",
        "mp_storage_power",
        "mp_storage_soc",
        "mp_weather_temperature",
        "mp_weather_cloud_cover",
        "mp_weather_irradiance",
    ]
    points = TelemetryRepository(session).query(
        point_ids=point_ids,
        start=period_start,
        end=period_end,
        limit=1000,
    )
    if not points:
        raise NotFoundError("指定日期尚无运行数据", park_id=park_id, day=requested_day.isoformat())
    park_repo = ParkRepository(session)
    peak_reduction = _peak_reduction_or_none(session, park_id, requested_day)
    points = _merge_execution_storage_points(
        points,
        execution_points=_execution_points_or_empty(session, park_id, requested_day),
    )
    aggregate = aggregate_day(
        points,
        period_start=period_start,
        as_of=period_end if day is not None else min(clock.now(), period_end),
        storage_capacity_kwh=park_repo.get_storage_spec(park_id).capacity_kwh,
        peak_reduction_kw=peak_reduction,
    )
    return ok(
        request_id,
        DisplaySummary(park_id=park_id, **aggregate.model_dump()),
    )


@router.get(
    "/parks/{park_id}/energy-day-view",
    response_model=Envelope[EnergyDayView],
)
def get_energy_day_view(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    day: date = Query(description="能源日视图日期"),
    slot: str | None = Query(default=None, pattern=r"^([01]\d|2[0-3]):(00|15|30|45)$"),
) -> Envelope[EnergyDayView]:
    now = clock.now().astimezone(PARK_TIMEZONE)
    today = now.date()
    status: Literal["HISTORY", "TODAY", "FUTURE"] = (
        "HISTORY" if day < today else "TODAY" if day == today else "FUTURE"
    )
    grid = day_grid(day)
    selected_index = _energy_day_slot_index(slot, status, now, grid)
    stored = _latest_plan_or_none(session, park_id, day)
    if stored is None:
        return ok(
            request_id,
            _unavailable_energy_day_view(
                park_id=park_id,
                day=day,
                today=today,
                status=status,
                grid=grid,
                selected_index=selected_index,
                reason="缺少完整预测或已发布计划",
            ),
        )

    snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
    if (
        len(snapshot.forecast_load_kw) != POINTS_PER_DAY
        or len(snapshot.forecast_pv_kw) != POINTS_PER_DAY
    ):
        return ok(
            request_id,
            _unavailable_energy_day_view(
                park_id=park_id,
                day=day,
                today=today,
                status=status,
                grid=grid,
                selected_index=selected_index,
                reason="缺少完整预测或已发布计划",
            ),
        )
    if len(stored.plan.points) != POINTS_PER_DAY:
        return ok(
            request_id,
            _unavailable_energy_day_view(
                park_id=park_id,
                day=day,
                today=today,
                status=status,
                grid=grid,
                selected_index=selected_index,
                reason="缺少完整预测或已发布计划",
            ),
        )
    try:
        validate_day_grid([point.ts for point in stored.plan.points])
    except ValueError:
        return ok(
            request_id,
            _unavailable_energy_day_view(
                park_id=park_id,
                day=day,
                today=today,
                status=status,
                grid=grid,
                selected_index=selected_index,
                reason="已发布计划时间网格无效",
            ),
        )

    forecast_plan_by_ts = {
        ts: ForecastPlanValues(
            load_kw=snapshot.forecast_load_kw[index],
            pv_kw=snapshot.forecast_pv_kw[index],
            grid_import_kw=stored.plan.points[index].grid_import_kw,
            grid_export_kw=stored.plan.points[index].grid_export_kw,
            storage_power_kw=stored.plan.points[index].storage_power_kw,
            soc_percent=stored.plan.points[index].planned_soc_percent,
        )
        for index, ts in enumerate(grid)
    }
    cutoff_index = POINTS_PER_DAY if status == "HISTORY" else 0
    if status == "TODAY":
        cutoff_index = sum(ts < now for ts in grid)
    actual_by_ts = (
        _energy_day_actual_by_ts(session, park_id, day, grid) if status != "FUTURE" else {}
    )
    timeline = build_energy_day_view_timeline(
        grid=grid,
        actual_by_ts=actual_by_ts,
        forecast_plan_by_ts=forecast_plan_by_ts,
        cutoff_index=cutoff_index,
    )
    snapshot_data = aggregate_energy_day_snapshot(
        timeline=timeline,
        selected_index=selected_index,
        storage_capacity_kwh=ParkRepository(session).get_storage_spec(park_id).capacity_kwh,
        peak_reduction_kw=_peak_reduction_or_none(session, park_id, day),
    )
    return ok(
        request_id,
        EnergyDayView(
            park_id=park_id,
            day=day,
            today=today,
            day_status=status,
            selected_slot_start=snapshot_data.selected_slot_start,
            as_of=snapshot_data.as_of,
            selection_source=timeline[selected_index].source,
            timeline=[
                EnergyDayTimelinePoint.model_validate(point.model_dump()) for point in timeline
            ],
            snapshot=EnergyDaySnapshot(
                **snapshot_data.model_dump(exclude={"selected_slot_start", "as_of", "flow"}),
                flow=EnergyFlow(
                    park_id=park_id,
                    branches=[
                        EnergyFlowBranch(**branch.model_dump())
                        for branch in snapshot_data.flow.branches
                    ],
                ),
            ),
            availability=EnergyDayAvailability(available=True),
        ),
    )


@router.get("/benefits/trend", response_model=Envelope[BenefitTrend])
def get_benefit_trend(
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    park_id: str = Query(description="园区 ID"),
    days: int = Query(default=30, ge=1, le=30),
) -> Envelope[BenefitTrend]:
    end_date = clock.now().date()
    start_date = end_date - timedelta(days=days - 1)
    stored = OptimizationRepository(session).latest_plans_by_day(
        park_id=park_id,
        start_date=start_date,
        end_date=end_date,
    )
    items = [
        BenefitTrendItem(
            period_start=item.benefit.period_start,
            plan_id=item.plan.id,
            objective_profile=item.run.objective_profile,
            gross_benefit_yuan=item.benefit.gross_benefit_yuan,
            degradation_cost_yuan=item.benefit.degradation_cost_yuan,
            net_benefit_yuan=item.benefit.net_benefit_yuan,
        )
        for item in stored
    ]
    return ok(
        request_id,
        BenefitTrend(
            park_id=park_id,
            days=days,
            source="SIMULATION_MILP",
            simulated_month_net_benefit_yuan=sum(item.benefit.net_benefit_yuan for item in stored),
            items=items,
        ),
    )


@router.get(
    "/parks/{park_id}/strategy-recommendation",
    response_model=Envelope[StrategyRecommendation],
)
def get_strategy_recommendation(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    day: date | None = Query(default=None),
) -> Envelope[StrategyRecommendation]:
    repo = OptimizationRepository(session)
    latest = _latest_plan_or_none(session, park_id, day)
    if latest is None:
        parameters = OptimizationParameters()
        forecast_load_kw: list[float] = []
        forecast_pv_kw: list[float] = []
    else:
        snapshot = SnapshotContent.model_validate(latest.snapshot_payload)
        parameters = snapshot.parameters
        forecast_load_kw = snapshot.forecast_load_kw
        forecast_pv_kw = snapshot.forecast_pv_kw
    capacity_kw = ParkRepository(session).get_grid_connection(park_id).capacity_kw
    profile, reasons = recommend_strategy(
        parameters=parameters,
        forecast_load_kw=forecast_load_kw,
        forecast_pv_kw=forecast_pv_kw,
        grid_capacity_kw=capacity_kw,
    )
    selectable_profiles = [
        ObjectiveProfile.ECONOMIC_OPTIMAL,
        ObjectiveProfile.DEMAND_CAPACITY_CONTROL,
        ObjectiveProfile.DEMAND_RESPONSE,
        ObjectiveProfile.COMPREHENSIVE_VALUE,
    ]
    latest_by_profile = repo.latest_plans_by_profile(
        park_id=park_id,
        profiles=selectable_profiles,
        plan_date=day,
    )
    availabilities = [
        StrategyProfileAvailability(
            objective_profile=item_profile,
            plan_id=latest_by_profile[item_profile].plan.id
            if item_profile in latest_by_profile
            else None,
            plan_date=latest_by_profile[item_profile].plan.plan_date
            if item_profile in latest_by_profile
            else None,
            net_benefit_yuan=latest_by_profile[item_profile].benefit.net_benefit_yuan
            if item_profile in latest_by_profile
            else None,
        )
        for item_profile in selectable_profiles
    ]
    return ok(
        request_id,
        StrategyRecommendation(
            park_id=park_id,
            recommended_profile=profile,
            reason_codes=reasons,
            profiles=availabilities,
        ),
    )


@router.get(
    "/parks/{park_id}/strategy-day-view",
    response_model=Envelope[StrategyDayView],
)
def get_strategy_day_view(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    day: date = Query(description="策略视图日期"),
) -> Envelope[StrategyDayView]:
    now = clock.now().astimezone(PARK_TIMEZONE)
    today = now.date()
    day_status: Literal["HISTORY", "TODAY", "FUTURE"]
    if day < today:
        day_status = "HISTORY"
    elif day == today:
        day_status = "TODAY"
    else:
        day_status = "FUTURE"

    grid = fixed_demo_day_grid(day)
    cutoff_index = _strategy_cutoff_index(grid, now, day_status)
    stored = _latest_plan_or_none(session, park_id, day)
    actual_by_ts = (
        _strategy_actual_by_ts(session, park_id, day, cutoff_index)
        if day_status != "FUTURE"
        else {}
    )
    load_forecast = _strategy_forecast_values(session, park_id, day, ForecastTarget.LOAD, stored)
    pv_forecast = _strategy_forecast_values(session, park_id, day, ForecastTarget.PV, stored)
    storage_power_plan = (
        [point.storage_power_kw for point in stored.plan.points]
        if stored is not None
        else [None] * POINTS_PER_DAY
    )
    soc_plan = (
        [point.planned_soc_percent for point in stored.plan.points]
        if stored is not None
        else [None] * POINTS_PER_DAY
    )
    tariff_prices = [
        point.price_yuan_per_kwh for point in dynamic_tariff_curve(park_id, day).points
    ]

    return ok(
        request_id,
        StrategyDayView(
            park_id=park_id,
            day=day,
            today=today,
            day_status=day_status,
            cutoff_index=cutoff_index,
            plan_id=stored.plan.id if stored else None,
            load=StrategyInputCurves(
                actual=_actual_curve(grid, actual_by_ts, "load_kw", cutoff_index),
                forecast=_value_curve(grid, load_forecast),
            ),
            pv=StrategyInputCurves(
                actual=_actual_curve(grid, actual_by_ts, "pv_kw", cutoff_index),
                forecast=_value_curve(grid, pv_forecast),
            ),
            tariff=StrategyTariffCurves(price=_value_curve(grid, tariff_prices)),
            storage=StrategyStorageCurves(
                power_actual=_actual_curve(grid, actual_by_ts, "storage_power_kw", cutoff_index),
                power_plan=_value_curve(grid, storage_power_plan),
                soc_actual=_actual_curve(grid, actual_by_ts, "soc_percent", cutoff_index),
                soc_plan=_value_curve(grid, soc_plan),
            ),
        ),
    )


def _latest_plan_or_none(
    session: SessionDep, park_id: str, plan_date: date | None = None
) -> StoredOptimization | None:
    try:
        return OptimizationRepository(session).latest_plan(park_id, plan_date)
    except NotFoundError:
        return None


def _strategy_cutoff_index(
    grid: list[datetime],
    now: datetime,
    day_status: Literal["HISTORY", "TODAY", "FUTURE"],
) -> int:
    if day_status == "HISTORY":
        return POINTS_PER_DAY
    if day_status == "FUTURE":
        return 0
    return sum(1 for ts in grid if ts < now)


def _strategy_actual_by_ts(
    session: SessionDep,
    park_id: str,
    requested_day: date,
    cutoff_index: int,
) -> dict[datetime, DisplaySeriesPoint]:
    if cutoff_index <= 0:
        return {}
    period_start = datetime.combine(requested_day, time.min, tzinfo=PARK_TIMEZONE)
    period_end = period_start + timedelta(days=1)
    points = TelemetryRepository(session).query(
        point_ids=[
            "mp_load_total",
            "mp_pv_power",
            "mp_grid_import",
            "mp_grid_export",
            "mp_storage_power",
            "mp_storage_soc",
        ],
        start=period_start,
        end=period_end,
        limit=1000,
    )
    points = _merge_execution_storage_points(
        points,
        execution_points=_execution_points_or_empty(session, park_id, requested_day),
    )
    by_ts: dict[datetime, dict[str, float]] = {}
    for point in points:
        by_ts.setdefault(point.ts, {})[point.point_id] = point.value
    series = [_strategy_series_point(ts, values) for ts, values in by_ts.items()]
    return {point.ts: point for point in series}


def _energy_day_slot_index(
    slot: str | None,
    status: Literal["HISTORY", "TODAY", "FUTURE"],
    now: datetime,
    grid: list[datetime],
) -> int:
    if slot is not None:
        hour, minute = (int(value) for value in slot.split(":"))
        return hour * 4 + minute // 15
    if status == "HISTORY":
        return POINTS_PER_DAY - 1
    if status == "FUTURE":
        return 0
    completed = sum(ts < now for ts in grid)
    return max(completed - 1, 0)


def _energy_day_actual_by_ts(
    session: SessionDep,
    park_id: str,
    requested_day: date,
    grid: list[datetime],
) -> dict[datetime, DisplaySeriesPoint]:
    actual = _strategy_actual_by_ts(session, park_id, requested_day, POINTS_PER_DAY)
    fixed_grid = fixed_demo_day_grid(requested_day)
    return {
        grid[index]: actual[fixed_ts].model_copy(update={"ts": grid[index]})
        for index, fixed_ts in enumerate(fixed_grid)
        if fixed_ts in actual
    }


def _unavailable_energy_day_view(
    *,
    park_id: str,
    day: date,
    today: date,
    status: Literal["HISTORY", "TODAY", "FUTURE"],
    grid: list[datetime],
    selected_index: int,
    reason: str,
) -> EnergyDayView:
    selected = grid[selected_index]
    return EnergyDayView(
        park_id=park_id,
        day=day,
        today=today,
        day_status=status,
        selected_slot_start=selected,
        as_of=selected + timedelta(minutes=15),
        selection_source="FORECAST_PLAN",
        timeline=[],
        snapshot=None,
        availability=EnergyDayAvailability(available=False, reason=reason),
    )


def _strategy_forecast_values(
    session: SessionDep,
    park_id: str,
    requested_day: date,
    target: ForecastTarget,
    stored: StoredOptimization | None,
) -> list[float | None]:
    if stored is not None:
        snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
        values = (
            snapshot.forecast_load_kw if target == ForecastTarget.LOAD else snapshot.forecast_pv_kw
        )
        return [float(value) for value in values]

    forecast_repo = ForecastRepository(session)
    for run in forecast_repo.list_runs(park_id):
        if run.target == target and run.horizon_start.date() == requested_day:
            _run, points = forecast_repo.get_run_with_points(run.id)
            return [point.p50 for point in sorted(points, key=lambda item: item.ts)]
    return [None] * POINTS_PER_DAY


def _value_curve(
    grid: list[datetime],
    values: list[float | None],
) -> list[StrategyCurvePoint]:
    padded = values[:POINTS_PER_DAY] + [None] * max(POINTS_PER_DAY - len(values), 0)
    return [StrategyCurvePoint(ts=ts, value=padded[index]) for index, ts in enumerate(grid)]


def _actual_curve(
    grid: list[datetime],
    actual_by_ts: dict[datetime, DisplaySeriesPoint],
    field: str,
    cutoff_index: int,
) -> list[StrategyCurvePoint]:
    points: list[StrategyCurvePoint] = []
    for index, ts in enumerate(grid):
        actual = actual_by_ts.get(ts)
        value = (
            float(getattr(actual, field)) if actual is not None and index < cutoff_index else None
        )
        points.append(StrategyCurvePoint(ts=ts, value=value))
    return points


def _strategy_series_point(ts: datetime, values: dict[str, float]) -> DisplaySeriesPoint:
    return DisplaySeriesPoint(
        ts=ts,
        load_kw=max(values.get("mp_load_total", 0.0), 0.0),
        pv_kw=max(values.get("mp_pv_power", 0.0), 0.0),
        grid_import_kw=max(values.get("mp_grid_import", 0.0), 0.0),
        grid_export_kw=max(values.get("mp_grid_export", 0.0), 0.0),
        storage_power_kw=values.get("mp_storage_power", 0.0),
        soc_percent=min(max(values.get("mp_storage_soc", 50.0), 0.0), 100.0),
    )


def _latest_value(
    latest: Mapping[str, Any],
    point_id: str,
    *,
    default: float = 0.0,
) -> float:
    point = latest.get(point_id)
    return getattr(point, "value", default)


def _peak_reduction_or_none(
    session: SessionDep,
    park_id: str,
    requested_day: date,
) -> float | None:
    try:
        stored = OptimizationRepository(session).latest_plan(park_id, requested_day)
    except NotFoundError:
        return None
    snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
    baseline_peak = max(
        (
            max(load - pv, 0.0)
            for load, pv in zip(
                snapshot.forecast_load_kw,
                snapshot.forecast_pv_kw,
                strict=True,
            )
        ),
        default=0.0,
    )
    optimized_peak = max((point.grid_import_kw for point in stored.plan.points), default=0.0)
    return max(baseline_peak - optimized_peak, 0.0)


def _execution_points_or_empty(
    session: SessionDep,
    park_id: str,
    requested_day: date,
) -> list[ExecutionPointRecord]:
    try:
        stored = OptimizationRepository(session).latest_plan(park_id, requested_day)
    except NotFoundError:
        return []
    execution_points = ExecutionRepository(session).list_by_plan(stored.plan.id)
    if execution_points:
        return execution_points
    return [
        ExecutionPointRecord(
            plan_id=stored.plan.id,
            asset_id=point.asset_id,
            ts=point.ts,
            planned_kw=point.storage_power_kw,
            actual_kw=point.storage_power_kw,
            planned_soc_percent=point.planned_soc_percent,
            actual_soc_percent=point.planned_soc_percent,
            status="PLANNED",
        )
        for point in stored.plan.points
    ]


def _merge_execution_storage_points(
    telemetry_points: list[TelemetryPoint],
    *,
    execution_points: list[ExecutionPointRecord],
) -> list[TelemetryPoint]:
    if not execution_points:
        return telemetry_points

    replacements: dict[tuple[str, datetime], TelemetryPoint] = {}
    for point in execution_points:
        replacements[("mp_storage_power", point.ts)] = TelemetryPoint(
            point_id="mp_storage_power",
            ts=point.ts,
            value=point.actual_kw,
            quality=QualityCode.GOOD,
            source=f"MILP_EXECUTION:{point.plan_id}",
            received_at=point.ts,
        )
        replacements[("mp_storage_soc", point.ts)] = TelemetryPoint(
            point_id="mp_storage_soc",
            ts=point.ts,
            value=point.actual_soc_percent,
            quality=QualityCode.GOOD,
            source=f"MILP_EXECUTION:{point.plan_id}",
            received_at=point.ts,
        )

    merged = [
        replacements.get((point.point_id, point.ts), point)
        for point in telemetry_points
        if (point.point_id, point.ts) not in replacements
        or point.point_id not in {"mp_storage_power", "mp_storage_soc"}
    ]
    existing_keys = {(point.point_id, point.ts) for point in merged}
    merged.extend(
        replacement for key, replacement in replacements.items() if key not in existing_keys
    )
    return merged


def _benefit_summary(stored: StoredOptimization) -> BenefitSummary:
    benefit = stored.benefit
    return BenefitSummary(
        plan_id=stored.plan.id,
        park_id=benefit.park_id,
        period_start=benefit.period_start,
        baseline_cost_yuan=benefit.baseline_cost_yuan,
        optimized_cost_yuan=benefit.optimized_cost_yuan,
        energy_cost_yuan=benefit.energy_cost_yuan,
        export_revenue_yuan=benefit.export_revenue_yuan,
        dr_execution_cost_yuan=benefit.dr_execution_cost_yuan,
        gross_benefit_yuan=benefit.gross_benefit_yuan,
        degradation_cost_yuan=benefit.degradation_cost_yuan,
        net_benefit_yuan=benefit.net_benefit_yuan,
        throughput_kwh=benefit.throughput_kwh,
        equivalent_cycles=benefit.equivalent_cycles,
        calculation_note=benefit.calculation_note,
    )
