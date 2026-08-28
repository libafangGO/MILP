"""Dashboard aggregation and benefit APIs."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories.dashboard_statistics_repository import DashboardStatisticsRepository
from energy_api.repositories.execution_repository import ExecutionPointRecord, ExecutionRepository
from energy_api.repositories.forecast_repository import ForecastRepository
from energy_api.repositories.intraday_repository import (
    IntradayOptimizationRepository,
    IntradayReplayExecutionRecord,
    StoredIntradayOptimization,
)
from energy_api.repositories.optimization_repository import (
    OptimizationRepository,
    StoredOptimization,
)
from energy_api.repositories.park_repository import ParkRepository
from energy_api.repositories.telemetry_repository import TelemetryRepository
from energy_api.response import Envelope, ok
from energy_api.services.dashboard_snapshot_builder import energy_statistics_bounds
from energy_api.services.execution_evidence_backfill import ensure_actual_execution_replay
from energy_core.errors import NotFoundError, ValidationError
from energy_core.timegrid import (
    PARK_TIMEZONE,
    POINTS_PER_DAY,
    day_grid,
    fixed_demo_day_grid,
    validate_day_grid,
)
from energy_domain import (
    ExecutionEvidenceSource,
    ForecastTarget,
    IntradaySnapshotContent,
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
    aggregate_period,
    build_energy_day_view_timeline,
    recommend_strategy,
)
from .strategy_explanation import (
    DayAheadExplanationInput,
    ExecutionExplanationInput,
    StrategyPointExplanation,
    explain_day_ahead,
    explain_execution,
    unavailable_execution,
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
    charge_start_count: int
    discharge_start_count: int
    charge_start_cost_yuan: float
    discharge_start_cost_yuan: float
    storage_start_cost_yuan: float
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


class EnergyStatistics(BaseModel):
    park_id: str
    period: Literal["day", "month", "quarter"]
    period_start: datetime
    period_end: datetime
    as_of: datetime
    source: Literal["TELEMETRY_AGGREGATION"]
    energy: DailyEnergyTotals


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
    execution: list[StrategyExecutionPoint]


class StrategyGridCurves(BaseModel):
    power_actual: list[StrategyCurvePoint]
    import_actual: list[StrategyCurvePoint]
    import_plan: list[StrategyCurvePoint]
    export_actual: list[StrategyCurvePoint]
    export_plan: list[StrategyCurvePoint]


class StrategyExecutionPoint(BaseModel):
    ts: datetime
    planned_kw: float
    executed_kw: float
    status: str
    reason_codes: list[str]
    commitment_deviation_kw: float
    terminal_soc_deviation_percent: float


class StrategyDayView(BaseModel):
    park_id: str
    day: date
    today: date
    day_status: Literal["HISTORY", "TODAY", "FUTURE"]
    cutoff_index: int
    plan_id: str | None
    plan_version: int | None = None
    snapshot_id: str | None = None
    intraday_run_id: str | None = None
    intraday_issue_time: datetime | None = None
    intraday_data_cutoff_time: datetime | None = None
    intraday_status: str | None = None
    intraday_storage_power_kw: list[float | None]
    intraday_storage_soc_percent: list[float | None]
    intraday_grid_power_kw: list[float | None]
    execution_source: Literal[
        "SIMULATED_INTRADAY_REPLAY", "EXECUTION_RECORD", "UNAVAILABLE"
    ]
    request_source: list[str | None]
    request_execution_deviation_kw: list[float | None]
    load: StrategyInputCurves
    pv: StrategyInputCurves
    tariff: StrategyTariffCurves
    storage: StrategyStorageCurves
    grid: StrategyGridCurves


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
    as_of = clock.now()
    latest = TelemetryRepository(session).latest_by_point_ids(
        [
            "mp_load_total",
            "mp_pv_power",
            "mp_grid_import",
            "mp_grid_export",
            "mp_storage_soc",
        ],
        as_of=as_of,
    )
    stored = _latest_plan_or_none(session, park_id)
    latest_ts = max((point.ts for point in latest.values()), default=None)
    freshness = (as_of - latest_ts).total_seconds() if latest_ts is not None else None
    return ok(
        request_id,
        ParkOverview(
            park_id=park_id,
            sim_time=as_of.isoformat(),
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
    clock: ClockDep,
) -> Envelope[EnergyFlow]:
    as_of = clock.now()
    latest = TelemetryRepository(session).latest_by_point_ids(
        ["mp_load_total", "mp_pv_power", "mp_grid_import", "mp_storage_power"],
        as_of=as_of,
    )
    load_kw = _latest_value(latest, "mp_load_total")
    pv_kw = _latest_value(latest, "mp_pv_power")
    grid_import_kw = _latest_value(latest, "mp_grid_import")
    storage_power_kw = _latest_value(latest, "mp_storage_power")
    execution_power_kw = _latest_execution_power_at(
        _execution_points_or_empty(session, park_id, as_of.date()),
        as_of=as_of,
    )
    if execution_power_kw is not None:
        storage_power_kw = execution_power_kw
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
    now = clock.now().astimezone(PARK_TIMEZONE)
    requested_day = day or now.date()
    period_start = datetime.combine(requested_day, time.min, tzinfo=PARK_TIMEZONE)
    period_end = period_start + timedelta(days=1)
    if requested_day < now.date():
        as_of = period_end
    elif requested_day == now.date():
        as_of = min(now, period_end)
    else:
        as_of = period_start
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
        as_of=as_of,
        storage_capacity_kwh=park_repo.get_storage_spec(park_id).capacity_kwh,
        peak_reduction_kw=peak_reduction,
    )
    return ok(
        request_id,
        DisplaySummary(park_id=park_id, **aggregate.model_dump()),
    )


@router.get(
    "/parks/{park_id}/energy-statistics",
    response_model=Envelope[EnergyStatistics],
)
def get_energy_statistics(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    period: Literal["day", "month", "quarter"] = Query(default="month"),
    anchor: date | None = Query(default=None),
) -> Envelope[EnergyStatistics]:
    now = clock.now().astimezone(PARK_TIMEZONE)
    requested_day = anchor or now.date()
    period_start, _period_end = energy_statistics_bounds(requested_day, period)
    snapshot = DashboardStatisticsRepository(session).get_energy(
        park_id=park_id,
        period=period,
        period_start=period_start,
    )
    if snapshot is None:
        raise NotFoundError(
            "指定周期暂无预计算电量快照",
            park_id=park_id,
            period=period,
            anchor=requested_day.isoformat(),
        )
    return ok(
        request_id,
        EnergyStatistics(
            park_id=park_id,
            period=period,
            period_start=snapshot.period_start,
            period_end=snapshot.period_end,
            as_of=snapshot.as_of,
            source=snapshot.source,
            energy=DailyEnergyTotals(
                load_kwh=snapshot.load_kwh,
                pv_generation_kwh=snapshot.pv_generation_kwh,
                grid_import_kwh=snapshot.grid_import_kwh,
                grid_export_kwh=snapshot.grid_export_kwh,
                storage_charge_kwh=snapshot.storage_charge_kwh,
                storage_discharge_kwh=snapshot.storage_discharge_kwh,
            ),
        ),
    )
    period_start, period_end = _energy_statistics_bounds(requested_day, period)
    as_of = (
        period_start
        if period_start >= now
        else min(now, period_end)
    )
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
        limit=100_000,
    )
    if not points:
        raise NotFoundError(
            "指定周期暂无运行数据",
            park_id=park_id,
            period=period,
            anchor=requested_day.isoformat(),
        )

    execution_points = _execution_points_for_period(
        session,
        park_id,
        start_date=period_start.date(),
        end_date=period_end.date() - timedelta(days=1),
    )
    points = _merge_execution_storage_points(points, execution_points=execution_points)
    aggregate = aggregate_period(
        points,
        period_start=period_start,
        period_end=period_end,
        as_of=as_of,
        storage_capacity_kwh=ParkRepository(session).get_storage_spec(park_id).capacity_kwh,
        peak_reduction_kw=None,
    )
    return ok(
        request_id,
        EnergyStatistics(
            park_id=park_id,
            period=period,
            period_start=period_start,
            period_end=period_end,
            as_of=as_of,
            source="TELEMETRY_AGGREGATION",
            energy=aggregate.energy,
        ),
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
    days: int = Query(default=30, ge=1, le=400),
) -> Envelope[BenefitTrend]:
    end_date = clock.now().date()
    start_date = end_date - timedelta(days=days - 1)
    stored = DashboardStatisticsRepository(session).list_benefits(
        park_id=park_id,
        start_date=start_date,
        end_date=end_date,
    )
    items = [
        BenefitTrendItem(
            period_start=item.period_start,
            plan_id=item.plan_id,
            objective_profile=item.objective_profile,
            gross_benefit_yuan=item.gross_benefit_yuan,
            degradation_cost_yuan=item.degradation_cost_yuan,
            net_benefit_yuan=item.net_benefit_yuan,
        )
        for item in stored
    ]
    return ok(
        request_id,
        BenefitTrend(
            park_id=park_id,
            days=days,
            source="SIMULATION_MILP",
            simulated_month_net_benefit_yuan=sum(item.net_benefit_yuan for item in stored),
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
    plan_id: str | None = Query(default=None),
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

    grid = day_grid(day)
    cutoff_index = _strategy_cutoff_index(grid, now, day_status)
    stored = _strategy_plan_or_none(session, park_id, day, plan_id)
    actual_by_ts = (
        _energy_day_actual_by_ts(
            session,
            park_id,
            day,
            grid,
            plan_id=stored.plan.id if stored is not None else None,
        )
        if day_status != "FUTURE"
        else {}
    )
    replay_execution = (
        IntradayOptimizationRepository(session).list_replay_execution_by_plan(stored.plan.id)
        if stored is not None and day_status != "FUTURE"
        else []
    )
    if replay_execution:
        actual_by_ts = _overlay_replay_execution(grid, actual_by_ts, replay_execution)
    load_forecast = _strategy_forecast_values(session, park_id, day, ForecastTarget.LOAD, stored)
    pv_forecast = _strategy_forecast_values(session, park_id, day, ForecastTarget.PV, stored)
    storage_power_plan = (
        [point.storage_power_kw for point in stored.plan.points]
        if stored is not None
        else [None] * POINTS_PER_DAY
    )
    initial_soc_percent = (
        SnapshotContent.model_validate(stored.snapshot_payload).initial_soc_percent
        if stored is not None
        else None
    )
    soc_grid = _aligned_display_grid(grid)
    soc_plan = _soc_plan_values(stored, initial_soc_percent)
    execution = _execution_points_or_empty(
        session,
        park_id,
        day,
        plan_id=stored.plan.id if stored is not None else None,
    )
    tariff_prices = [
        point.price_yuan_per_kwh for point in dynamic_tariff_curve(park_id, day).points
    ]
    intraday = _latest_intraday_or_none(session, stored, now)
    intraday_curves = (
        _historical_intraday_proposal_curves(
            session,
            stored,
            initial_soc_percent=initial_soc_percent,
        )
        if day_status == "HISTORY" and stored is not None and replay_execution
        else _intraday_proposal_curves(
            intraday,
            initial_soc_percent=initial_soc_percent,
        )
    )
    execution_source: Literal[
        "SIMULATED_INTRADAY_REPLAY", "EXECUTION_RECORD", "UNAVAILABLE"
    ] = (
        "SIMULATED_INTRADAY_REPLAY"
        if replay_execution
        else "EXECUTION_RECORD"
        if day_status != "FUTURE" and stored is not None
        else "UNAVAILABLE"
    )

    return ok(
        request_id,
        StrategyDayView(
            park_id=park_id,
            day=day,
            today=today,
            day_status=day_status,
            cutoff_index=cutoff_index,
            plan_id=stored.plan.id if stored else None,
            plan_version=stored.plan.version if stored else None,
            snapshot_id=stored.run.snapshot_id if stored else None,
            intraday_run_id=intraday.run.id if intraday else None,
            intraday_issue_time=intraday.run.issue_time if intraday else None,
            intraday_data_cutoff_time=intraday.run.data_cutoff_time if intraday else None,
            intraday_status=intraday.run.status.value if intraday else None,
            intraday_storage_power_kw=intraday_curves.power_kw,
            intraday_storage_soc_percent=intraday_curves.soc_percent,
            intraday_grid_power_kw=intraday_curves.grid_power_kw,
            execution_source=execution_source,
            request_source=intraday_curves.sources,
            request_execution_deviation_kw=[None] * POINTS_PER_DAY,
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
                soc_actual=_soc_actual_curve(
                    grid=grid,
                    initial_soc_percent=initial_soc_percent,
                    actual_by_ts=actual_by_ts,
                    cutoff_index=cutoff_index,
                    include_actual=day_status != "FUTURE",
                ),
                soc_plan=_raw_value_curve(soc_grid, soc_plan),
                execution=[
                    StrategyExecutionPoint(
                        ts=point.ts,
                        planned_kw=point.planned_kw,
                        executed_kw=point.actual_kw,
                        status=point.status,
                        reason_codes=point.reason_codes,
                        commitment_deviation_kw=point.commitment_deviation_kw,
                        terminal_soc_deviation_percent=point.terminal_soc_deviation_percent,
                    )
                    for point in execution
                ],
            ),
            grid=StrategyGridCurves(
                power_actual=_grid_power_actual_curve(
                    grid, actual_by_ts, cutoff_index
                ),
                import_actual=_actual_curve(
                    grid, actual_by_ts, "grid_import_kw", cutoff_index
                ),
                import_plan=_value_curve(
                    grid,
                    [point.grid_import_kw for point in stored.plan.points]
                    if stored is not None
                    else [None] * POINTS_PER_DAY,
                ),
                export_actual=_actual_curve(
                    grid, actual_by_ts, "grid_export_kw", cutoff_index
                ),
                export_plan=_value_curve(
                    grid,
                    [point.grid_export_kw for point in stored.plan.points]
                    if stored is not None
                    else [None] * POINTS_PER_DAY,
                ),
            ),
        ),
    )


@router.get(
    "/parks/{park_id}/strategy-point-explanation",
    response_model=Envelope[StrategyPointExplanation],
)
def get_strategy_point_explanation(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    day: date = Query(description="策略视图日期"),
    slot: str = Query(description="15 分钟区间起点"),
    plan_id: str = Query(description="指定计划 ID"),
) -> Envelope[StrategyPointExplanation]:
    interval_index = _strategy_slot_index(slot)
    stored = OptimizationRepository(session).get_plan_for_day(
        plan_id=plan_id,
        park_id=park_id,
        plan_date=day,
    )
    snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
    grid = day_grid(day)
    slot_start = grid[interval_index]
    slot_end = slot_start + timedelta(minutes=15)
    now = clock.now().astimezone(PARK_TIMEZONE)
    today = now.date()
    if day < today:
        day_status: Literal["HISTORY", "TODAY", "FUTURE"] = "HISTORY"
    elif day == today:
        day_status = "TODAY"
    else:
        day_status = "FUTURE"
    selection_state: Literal["EXECUTED", "PENDING"] = (
        "EXECUTED"
        if day_status == "HISTORY" or (day_status == "TODAY" and slot_end <= now)
        else "PENDING"
    )

    plan_point = stored.plan.points[interval_index]
    planned_soc_start = (
        snapshot.initial_soc_percent
        if interval_index == 0
        else stored.plan.points[interval_index - 1].planned_soc_percent
    )
    tariff = dynamic_tariff_curve(park_id, day).points[interval_index]
    day_ahead = explain_day_ahead(
        DayAheadExplanationInput(
            reason_codes=[code.value for code in plan_point.reason_codes],
            forecast_load_kw=snapshot.forecast_load_kw[interval_index],
            forecast_pv_kw=snapshot.forecast_pv_kw[interval_index],
            tariff_price_yuan_per_kwh=tariff.price_yuan_per_kwh,
            storage_power_kw=plan_point.storage_power_kw,
            planned_soc_start_percent=planned_soc_start,
            planned_soc_end_percent=plan_point.planned_soc_percent,
            grid_import_kw=plan_point.grid_import_kw,
            grid_export_kw=plan_point.grid_export_kw,
            available_charge_kw=snapshot.available_charge_kw[interval_index],
            available_discharge_kw=snapshot.available_discharge_kw[interval_index],
            pv_curtail_kw=plan_point.pv_curtail_kw,
            export_limit_kw=snapshot.grid_connection.export_limit_kw,
        )
    )

    if selection_state == "EXECUTED":
        ensure_actual_execution_replay(session, stored, now=now)
    execution_points = ExecutionRepository(session).list_by_plan(stored.plan.id)
    record_by_ts = {record.ts: record for record in execution_points}
    record = record_by_ts.get(plan_point.ts)
    if selection_state == "PENDING":
        execution = unavailable_execution(source="LEGACY_UNKNOWN", reason="PENDING")
    elif record is None:
        execution = unavailable_execution(source="LEGACY_UNKNOWN", reason="NO_PERSISTED_EVIDENCE")
    elif record.evidence_source is ExecutionEvidenceSource.PLAN_FOLLOW_COMPATIBILITY:
        execution = unavailable_execution(
            source="PLAN_FOLLOW_COMPATIBILITY",
            reason="PLAN_FOLLOW_COMPATIBILITY",
        )
    elif record.evidence_source is ExecutionEvidenceSource.ACTUAL_EXECUTION_REPLAY:
        if record.evidence is None:
            raise ValidationError(
                "实际执行记录缺少证据载荷",
                plan_id=plan_id,
                slot=slot,
            )
        previous_record = (
            record_by_ts.get(stored.plan.points[interval_index - 1].ts)
            if interval_index > 0
            else None
        )
        actual_soc_start = (
            previous_record.actual_soc_percent
            if previous_record is not None
            else snapshot.initial_soc_percent
        )
        execution = explain_execution(
            ExecutionExplanationInput(
                reason_codes=record.reason_codes,
                planned_kw=record.planned_kw,
                executed_kw=record.actual_kw,
                actual_load_kw=record.evidence.actual_load_kw,
                actual_pv_kw=record.evidence.actual_pv_kw,
                actual_grid_import_kw=record.evidence.actual_grid_import_kw,
                actual_grid_export_kw=record.evidence.actual_grid_export_kw,
                requested_storage_kw=record.evidence.requested_storage_kw,
                physical_min_kw=record.evidence.physical_min_kw,
                physical_max_kw=record.evidence.physical_max_kw,
                terminal_min_kw=record.evidence.terminal_min_kw,
                terminal_max_kw=record.evidence.terminal_max_kw,
                plan_storage_deviation_kw=record.evidence.plan_storage_deviation_kw,
                plan_grid_deviation_kw=record.evidence.plan_grid_deviation_kw,
                actual_soc_start_percent=actual_soc_start,
                actual_soc_end_percent=record.actual_soc_percent,
                execution_mode=record.execution_mode or record.status,
                status=record.status,
                business_target_deviation_kw=record.evidence.business_target_deviation_kw,
            )
        )
    else:
        execution = unavailable_execution(source="LEGACY_UNKNOWN", reason="NO_PERSISTED_EVIDENCE")

    return ok(
        request_id,
        StrategyPointExplanation(
            park_id=park_id,
            plan_id=stored.plan.id,
            plan_version=stored.plan.version,
            snapshot_id=stored.run.snapshot_id,
            day=day,
            slot_start=slot_start,
            slot_end=slot_end,
            interval_index=interval_index,
            day_status=day_status,
            selection_state=selection_state,
            day_ahead=day_ahead,
            execution=execution,
        ),
    )


def _strategy_slot_index(slot: str) -> int:
    try:
        hour_text, minute_text = slot.split(":", maxsplit=1)
        hour = int(hour_text)
        minute = int(minute_text)
    except (AttributeError, ValueError):
        raise ValidationError("slot 必须是 HH:MM 格式", slot=slot) from None
    if hour not in range(24) or minute not in {0, 15, 30, 45}:
        raise ValidationError("slot 必须是 00:00 至 23:45 的 15 分钟区间起点", slot=slot)
    return hour * 4 + minute // 15


def _strategy_plan_or_none(
    session: SessionDep,
    park_id: str,
    plan_date: date,
    plan_id: str | None,
) -> StoredOptimization | None:
    if plan_id is None:
        return _latest_plan_or_none(session, park_id, plan_date)
    return OptimizationRepository(session).get_plan_for_day(
        plan_id=plan_id,
        park_id=park_id,
        plan_date=plan_date,
    )


def _latest_intraday_or_none(
    session: SessionDep,
    stored: StoredOptimization | None,
    now: datetime,
) -> StoredIntradayOptimization | None:
    if stored is None:
        return None
    candidates = IntradayOptimizationRepository(session).list_runs(
        park_id=stored.plan.park_id,
        plan_date=stored.plan.plan_date,
        base_plan_id=stored.plan.id,
    )
    successful = [
        item
        for item in candidates
        if item.proposal is not None and item.run.issue_time <= now
    ]
    return successful[-1] if successful else None


@dataclass(frozen=True)
class IntradayProposalCurves:
    power_kw: list[float | None]
    soc_percent: list[float | None]
    grid_power_kw: list[float | None]
    sources: list[str | None]


def _intraday_proposal_curves(
    stored: StoredIntradayOptimization | None,
    *,
    initial_soc_percent: float | None,
) -> IntradayProposalCurves:
    powers: list[float | None] = [None] * POINTS_PER_DAY
    soc: list[float | None] = [None] * (POINTS_PER_DAY + 1)
    grid_power: list[float | None] = [None] * POINTS_PER_DAY
    sources: list[str | None] = [None] * POINTS_PER_DAY
    if stored is None or stored.proposal is None:
        return IntradayProposalCurves(powers, soc, grid_power, sources)
    fixed_grid = fixed_demo_day_grid(stored.run.plan_date)
    try:
        start_index = fixed_grid.index(stored.run.issue_time)
    except ValueError:
        return IntradayProposalCurves(powers, soc, grid_power, sources)
    start_soc = _intraday_start_soc(stored, initial_soc_percent)
    if start_soc is not None:
        soc[start_index] = start_soc
    for relative_index, point in enumerate(stored.proposal.points):
        index = start_index + relative_index
        if index >= len(powers):
            break
        powers[index] = point.storage_power_kw
        grid_power[index] = point.grid_import_kw - point.grid_export_kw
        soc[index + 1] = point.planned_soc_percent
        sources[index] = "INTRADAY_MILP"
    return IntradayProposalCurves(powers, soc, grid_power, sources)


def _historical_intraday_proposal_curves(
    session: SessionDep,
    stored: StoredOptimization,
    *,
    initial_soc_percent: float | None,
) -> IntradayProposalCurves:
    """拼接每个历史时点的滚动首点，而不是只留下日末的最后一份提案。"""
    powers: list[float | None] = [None] * POINTS_PER_DAY
    soc: list[float | None] = [None] * (POINTS_PER_DAY + 1)
    grid_power: list[float | None] = [None] * POINTS_PER_DAY
    sources: list[str | None] = [None] * POINTS_PER_DAY
    soc[0] = initial_soc_percent
    fixed_grid = fixed_demo_day_grid(stored.plan.plan_date)
    index_by_ts = {ts: index for index, ts in enumerate(fixed_grid)}
    runs = IntradayOptimizationRepository(session).list_runs(
        park_id=stored.plan.park_id,
        plan_date=stored.plan.plan_date,
        base_plan_id=stored.plan.id,
    )
    for item in runs:
        index = index_by_ts.get(item.run.issue_time)
        if index is None:
            continue
        if item.proposal is not None and item.proposal.points:
            point = item.proposal.points[0]
            powers[index] = point.storage_power_kw
            grid_power[index] = point.grid_import_kw - point.grid_export_kw
            soc[index + 1] = point.planned_soc_percent
            sources[index] = "INTRADAY_MILP"
        else:
            powers[index] = stored.plan.points[index].storage_power_kw
            grid_power[index] = (
                stored.plan.points[index].grid_import_kw
                - stored.plan.points[index].grid_export_kw
            )
            soc[index + 1] = stored.plan.points[index].planned_soc_percent
            sources[index] = "DAY_AHEAD_FALLBACK"
    return IntradayProposalCurves(powers, soc, grid_power, sources)


def _intraday_start_soc(
    stored: StoredIntradayOptimization,
    fallback_soc_percent: float | None,
) -> float | None:
    if stored.snapshot_payload is None:
        return fallback_soc_percent
    return IntradaySnapshotContent.model_validate(
        stored.snapshot_payload
    ).current_soc_percent


def _overlay_replay_execution(
    grid: list[datetime],
    actual_by_ts: dict[datetime, DisplaySeriesPoint],
    records: list[IntradayReplayExecutionRecord],
) -> dict[datetime, DisplaySeriesPoint]:
    """将固定演示时区存储的回放结果映射到页面展示时区。"""
    result = dict(actual_by_ts)
    if not records:
        return result
    fixed_grid = fixed_demo_day_grid(records[0].ts.date())
    index_by_ts = {ts: index for index, ts in enumerate(fixed_grid)}
    for record in records:
        index = index_by_ts.get(record.ts)
        if index is None or index >= len(grid):
            continue
        result[grid[index]] = DisplaySeriesPoint(
            ts=grid[index],
            load_kw=record.actual_load_kw,
            pv_kw=record.actual_pv_kw,
            grid_import_kw=record.grid_import_kw,
            grid_export_kw=record.grid_export_kw,
            storage_power_kw=record.command_kw,
            soc_percent=record.end_soc_percent,
        )
    return result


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


def _energy_statistics_bounds(
    anchor: date,
    period: Literal["day", "month", "quarter"],
) -> tuple[datetime, datetime]:
    if period == "day":
        start_day = anchor
    elif period == "month":
        start_day = anchor.replace(day=1)
    else:
        start_day = anchor.replace(month=((anchor.month - 1) // 3) * 3 + 1, day=1)

    if start_day.month == 12:
        next_month = date(start_day.year + 1, 1, 1)
    else:
        next_month = date(start_day.year, start_day.month + 1, 1)
    if period == "day":
        end_day = start_day + timedelta(days=1)
    elif period == "month":
        end_day = next_month
    else:
        end_day = next_month
        for _ in range(2):
            if end_day.month == 12:
                end_day = date(end_day.year + 1, 1, 1)
            else:
                end_day = date(end_day.year, end_day.month + 1, 1)
    return (
        datetime.combine(start_day, time.min, tzinfo=PARK_TIMEZONE),
        datetime.combine(end_day, time.min, tzinfo=PARK_TIMEZONE),
    )


def _strategy_actual_by_ts(
    session: SessionDep,
    park_id: str,
    requested_day: date,
    cutoff_index: int,
    plan_id: str | None = None,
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
        execution_points=_execution_points_or_empty(
            session,
            park_id,
            requested_day,
            plan_id=plan_id,
        ),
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
    plan_id: str | None = None,
) -> dict[datetime, DisplaySeriesPoint]:
    actual = _strategy_actual_by_ts(
        session,
        park_id,
        requested_day,
        POINTS_PER_DAY,
        plan_id=plan_id,
    )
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
    display_values = [*padded, padded[-1] if padded else None]
    return _raw_value_curve(_aligned_display_grid(grid), display_values)


def _raw_value_curve(
    grid: list[datetime],
    values: list[float | None],
) -> list[StrategyCurvePoint]:
    return [
        StrategyCurvePoint(ts=ts, value=values[index] if index < len(values) else None)
        for index, ts in enumerate(grid)
    ]


def _aligned_display_grid(grid: list[datetime]) -> list[datetime]:
    if not grid:
        return []
    return [grid[0], *[ts + timedelta(minutes=15) for ts in grid]]


def _soc_plan_values(
    stored: StoredOptimization | None,
    initial_soc_percent: float | None,
) -> list[float | None]:
    if stored is None:
        return [None] * (POINTS_PER_DAY + 1)
    return [
        initial_soc_percent,
        *[point.planned_soc_percent for point in stored.plan.points],
    ]


def _soc_actual_curve(
    *,
    grid: list[datetime],
    initial_soc_percent: float | None,
    actual_by_ts: dict[datetime, DisplaySeriesPoint],
    cutoff_index: int,
    include_actual: bool,
) -> list[StrategyCurvePoint]:
    soc_grid = _aligned_display_grid(grid)
    if not include_actual:
        return _raw_value_curve(soc_grid, [None] * len(soc_grid))

    values: list[float | None] = [initial_soc_percent]
    for index, ts in enumerate(grid):
        actual = actual_by_ts.get(ts)
        values.append(
            float(actual.soc_percent) if actual is not None and index < cutoff_index else None
        )
    return _raw_value_curve(soc_grid, values)


def _actual_curve(
    grid: list[datetime],
    actual_by_ts: dict[datetime, DisplaySeriesPoint],
    field: str,
    cutoff_index: int,
) -> list[StrategyCurvePoint]:
    values: list[float | None] = []
    for index, ts in enumerate(grid):
        actual = actual_by_ts.get(ts)
        value = (
            float(getattr(actual, field)) if actual is not None and index < cutoff_index else None
        )
        values.append(value)
    values.append(values[-1] if cutoff_index >= POINTS_PER_DAY and values else None)
    return _raw_value_curve(_aligned_display_grid(grid), values)


def _grid_power_actual_curve(
    grid: list[datetime],
    actual_by_ts: dict[datetime, DisplaySeriesPoint],
    cutoff_index: int,
) -> list[StrategyCurvePoint]:
    values: list[float | None] = []
    for index, ts in enumerate(grid):
        actual = actual_by_ts.get(ts)
        value = (
            float(actual.grid_import_kw - actual.grid_export_kw)
            if actual is not None and index < cutoff_index
            else None
        )
        values.append(value)
    values.append(values[-1] if cutoff_index >= POINTS_PER_DAY and values else None)
    return _raw_value_curve(_aligned_display_grid(grid), values)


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
    plan_id: str | None = None,
) -> list[ExecutionPointRecord]:
    try:
        stored = (
            OptimizationRepository(session).get_plan_for_day(
                plan_id=plan_id,
                park_id=park_id,
                plan_date=requested_day,
            )
            if plan_id is not None
            else OptimizationRepository(session).latest_plan(park_id, requested_day)
        )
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


def _execution_points_for_period(
    session: SessionDep,
    park_id: str,
    *,
    start_date: date,
    end_date: date,
) -> list[ExecutionPointRecord]:
    plan_refs = OptimizationRepository(session).latest_plan_refs_by_day(
        park_id=park_id,
        start_date=start_date,
        end_date=end_date,
    )
    execution_repository = ExecutionRepository(session)
    execution_by_plan: dict[str, list[ExecutionPointRecord]] = {}
    for point in execution_repository.list_by_plans([ref.plan_id for ref in plan_refs]):
        execution_by_plan.setdefault(point.plan_id, []).append(point)

    points: list[ExecutionPointRecord] = []
    for ref in plan_refs:
        records = execution_by_plan.get(ref.plan_id)
        if records:
            points.extend(records)
        else:
            points.extend(_execution_points_or_empty(session, park_id, ref.plan_date, ref.plan_id))
    return points


def _latest_execution_power_at(
    execution_points: list[ExecutionPointRecord],
    *,
    as_of: datetime,
) -> float | None:
    completed_points = [point for point in execution_points if point.ts <= as_of]
    if not completed_points:
        return None
    return max(completed_points, key=lambda point: point.ts).actual_kw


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
        charge_start_count=benefit.charge_start_count,
        discharge_start_count=benefit.discharge_start_count,
        charge_start_cost_yuan=benefit.charge_start_cost_yuan,
        discharge_start_cost_yuan=benefit.discharge_start_cost_yuan,
        storage_start_cost_yuan=benefit.storage_start_cost_yuan,
        net_benefit_yuan=benefit.net_benefit_yuan,
        throughput_kwh=benefit.throughput_kwh,
        equivalent_cycles=benefit.equivalent_cycles,
        calculation_note=benefit.calculation_note,
    )
