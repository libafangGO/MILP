"""Optimization run and dispatch plan APIs."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal, Self

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, model_validator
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
    DemandResponseCommitment,
    DispatchPoint,
    DrBaselineSource,
    ExecutionCommitments,
    ForecastTarget,
    ObjectiveProfile,
    OptimizationParameters,
    SnapshotContent,
    StorageSpec,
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
    parameter_version: str = "opt-param-v3"
    initial_soc_percent: float = Field(ge=0, le=100)
    terminal_soc_policy: TerminalSocPolicy = TerminalSocPolicy.EQUAL_INITIAL
    terminal_soc_tolerance_percent: float = Field(default=5.0, ge=0, le=10)
    grid_import_cap_kw: float | None = Field(default=None, ge=0)
    demand_price_yuan_per_kw_day: float | None = Field(default=None, ge=0)
    dr_start_time: str | None = None
    dr_end_time: str | None = None
    dr_max_kw: float | None = Field(default=None, ge=0)
    dr_energy_kwh: float | None = Field(default=None, ge=0)
    dr_execution_cost_yuan_per_kwh: float | None = Field(default=None, ge=0)
    dr_baseline_source: DrBaselineSource | None = None
    dr_baseline_grid_import_kw: list[float] | None = None
    dr_reference_plan_id: str | None = None
    is_dr_reference: bool = False
    storage_capacity_kwh: float | None = Field(default=None, gt=0)
    storage_soc_min_percent: float | None = Field(default=None, ge=0, le=100)
    storage_soc_max_percent: float | None = Field(default=None, ge=0, le=100)
    storage_eta_charge: float | None = Field(default=None, gt=0, le=1)
    storage_eta_discharge: float | None = Field(default=None, gt=0, le=1)
    storage_switch_cost_yuan_per_transition: float | None = Field(default=None, ge=0)
    dispatch_reserve_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    min_charge_kw: float = Field(default=0.0, ge=0.0)
    min_discharge_kw: float = Field(default=0.0, ge=0.0)
    charge_start_cost_yuan_per_start: float | None = Field(default=None, ge=0.0)
    discharge_start_cost_yuan_per_start: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def _validate_strategy_configuration(self) -> Self:
        dr_values = (
            self.dr_start_time,
            self.dr_end_time,
            self.dr_max_kw,
            self.dr_energy_kwh,
            self.dr_execution_cost_yuan_per_kwh,
        )
        has_any_dr_value = any(value is not None for value in dr_values)
        has_complete_dr_configuration = all(value is not None for value in dr_values)
        dr_baseline_values = (
            self.dr_baseline_source,
            self.dr_baseline_grid_import_kw,
            self.dr_reference_plan_id,
        )
        has_any_dr_baseline_value = any(value is not None for value in dr_baseline_values)
        has_any_dr_configuration = has_any_dr_value or has_any_dr_baseline_value
        has_demand_or_capacity = (
            self.grid_import_cap_kw is not None or self.demand_price_yuan_per_kw_day is not None
        )
        storage_values = (
            self.storage_capacity_kwh,
            self.storage_soc_min_percent,
            self.storage_soc_max_percent,
            self.storage_eta_charge,
            self.storage_eta_discharge,
        )
        if any(value is not None for value in storage_values) and not all(
            value is not None for value in storage_values
        ):
            raise ValueError("储能运行配置必须同时提供容量、SOC 范围和充放电效率")
        if all(value is not None for value in storage_values):
            assert self.storage_soc_min_percent is not None
            assert self.storage_soc_max_percent is not None
            if self.storage_soc_min_percent >= self.storage_soc_max_percent:
                raise ValueError("储能 SOC 下限必须小于上限")
            if not (
                self.storage_soc_min_percent
                <= self.initial_soc_percent
                <= self.storage_soc_max_percent
            ):
                raise ValueError("初始 SOC 必须位于储能 SOC 范围内")

        if self.objective_profile is ObjectiveProfile.DEMAND_CAPACITY_CONTROL:
            if not has_demand_or_capacity:
                raise ValueError("需量与容量控制至少设置购电峰值上限或需量价格")
            if has_any_dr_configuration:
                raise ValueError("需量与容量控制不能携带需求响应参数")
        elif self.objective_profile is ObjectiveProfile.DEMAND_RESPONSE:
            if has_demand_or_capacity:
                raise ValueError("需求响应策略不能携带需量或容量参数")
            _validate_dr_configuration(
                has_complete_dr_configuration=has_complete_dr_configuration,
                start_time=self.dr_start_time,
                end_time=self.dr_end_time,
                max_kw=self.dr_max_kw,
                energy_kwh=self.dr_energy_kwh,
            )
            _validate_dr_baseline_configuration(
                baseline_source=self.dr_baseline_source,
                baseline_grid_import_kw=self.dr_baseline_grid_import_kw,
                reference_plan_id=self.dr_reference_plan_id,
                start_time=self.dr_start_time,
                end_time=self.dr_end_time,
                required_reduction_kw=self.dr_max_kw,
            )
        elif self.objective_profile is ObjectiveProfile.COMPREHENSIVE_VALUE:
            if self.grid_import_cap_kw is None or self.demand_price_yuan_per_kw_day is None:
                raise ValueError("综合价值策略必须同时设置购电峰值上限和需量价格")
            _validate_dr_configuration(
                has_complete_dr_configuration=has_complete_dr_configuration,
                start_time=self.dr_start_time,
                end_time=self.dr_end_time,
                max_kw=self.dr_max_kw,
                energy_kwh=self.dr_energy_kwh,
            )
            _validate_dr_baseline_configuration(
                baseline_source=self.dr_baseline_source,
                baseline_grid_import_kw=self.dr_baseline_grid_import_kw,
                reference_plan_id=self.dr_reference_plan_id,
                start_time=self.dr_start_time,
                end_time=self.dr_end_time,
                required_reduction_kw=self.dr_max_kw,
            )
        elif self.objective_profile is ObjectiveProfile.ECONOMIC_OPTIMAL and (
            has_demand_or_capacity or has_any_dr_configuration
        ):
            raise ValueError("经济最优策略不接受需量、容量或需求响应参数")
        if self.is_dr_reference and has_any_dr_configuration:
            raise ValueError("含需求响应承诺的计划不能标记为 DR 参考计划")
        return self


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
    charge_start_count: int
    discharge_start_count: int
    charge_start_cost_yuan: float
    discharge_start_cost_yuan: float
    storage_start_cost_yuan: float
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
    repo = OptimizationRepository(session)
    snapshot = _snapshot_from_request(payload, session, repo)
    result = solve_dispatch(snapshot)
    version = repo.next_version(park_id=snapshot.park_id, plan_date=snapshot.plan_date)
    snapshot_id = _snapshot_id(snapshot.plan_date)
    stored = repo.create_success(
        result=result,
        snapshot_id=snapshot_id,
        snapshot_checksum=_checksum(snapshot.model_dump(mode="json")),
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=clock.now(),
        version=version,
        is_dr_reference=payload.is_dr_reference,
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
    optimization_repo: OptimizationRepository | None = None,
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
    device_parameters = park_repo.get_device_parameters(payload.park_id, start_time)
    storage_spec = _storage_spec_from_request(device_parameters.storage_spec, payload)
    grid_connection = device_parameters.grid_connection
    prices = dynamic_price_series(start_time.date())
    reference_plan = None
    if payload.dr_baseline_source is DrBaselineSource.REFERENCE_PLAN:
        reference_plan = (
            optimization_repo or OptimizationRepository(session)
        ).get_dr_reference_plan(
            plan_id=payload.dr_reference_plan_id or "",
            park_id=payload.park_id,
            plan_date=start_time.date(),
        )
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
            storage_switch_cost_yuan_per_transition=(
                payload.storage_switch_cost_yuan_per_transition
                if payload.storage_switch_cost_yuan_per_transition is not None
                else OptimizationParameters().storage_switch_cost_yuan_per_transition
            ),
            dispatch_reserve_ratio=payload.dispatch_reserve_ratio,
            min_charge_kw=payload.min_charge_kw,
            min_discharge_kw=payload.min_discharge_kw,
            charge_start_cost_yuan_per_start=payload.charge_start_cost_yuan_per_start,
            discharge_start_cost_yuan_per_start=payload.discharge_start_cost_yuan_per_start,
        ),
        execution_commitments=_execution_commitments_from_request(
            payload,
            reference_plan=reference_plan,
        ),
    )


def _execution_commitments_from_request(
    payload: CreateOptimizationRunRequest,
    *,
    reference_plan: StoredOptimization | None,
) -> ExecutionCommitments:
    demand_response = None
    if payload.dr_baseline_source is not None:
        if payload.dr_baseline_source is DrBaselineSource.EXTERNAL:
            baseline = payload.dr_baseline_grid_import_kw
        else:
            if reference_plan is None:
                raise ValidationError("DR 参考计划不存在或不可用")
            baseline = [point.grid_import_kw for point in reference_plan.plan.points]
        demand_response = DemandResponseCommitment(
            start_time=payload.dr_start_time or "",
            end_time=payload.dr_end_time or "",
            baseline_grid_import_kw=baseline or [],
            required_reduction_kw=payload.dr_max_kw or 0.0,
            baseline_source=payload.dr_baseline_source,
            reference_plan_id=payload.dr_reference_plan_id,
        )
    return ExecutionCommitments(
        grid_import_cap_kw=payload.grid_import_cap_kw,
        demand_response=demand_response,
        terminal_soc_target_percent=payload.initial_soc_percent,
        terminal_soc_tolerance_percent=payload.terminal_soc_tolerance_percent,
    )


def _storage_spec_from_request(
    default_storage_spec: StorageSpec,
    payload: CreateOptimizationRunRequest,
) -> StorageSpec:
    overrides = {
        "capacity_kwh": payload.storage_capacity_kwh,
        "soc_min_percent": payload.storage_soc_min_percent,
        "soc_max_percent": payload.storage_soc_max_percent,
        "eta_charge": payload.storage_eta_charge,
        "eta_discharge": payload.storage_eta_discharge,
    }
    if not any(value is not None for value in overrides.values()):
        return default_storage_spec
    return StorageSpec.model_validate(
        {
            **default_storage_spec.model_dump(),
            **{key: value for key, value in overrides.items() if value is not None},
        }
    )


def _validate_dr_configuration(
    *,
    has_complete_dr_configuration: bool,
    start_time: str | None,
    end_time: str | None,
    max_kw: float | None,
    energy_kwh: float | None,
) -> None:
    if not has_complete_dr_configuration:
        raise ValueError("需求响应必须完整设置时间段、响应功率、目标电量和成本")
    assert start_time is not None
    assert end_time is not None
    assert max_kw is not None
    assert energy_kwh is not None
    start_minutes = _time_of_day_minutes(start_time)
    end_minutes = _time_of_day_minutes(end_time)
    if end_minutes <= start_minutes:
        raise ValueError("需求响应结束时间必须晚于开始时间")
    if max_kw <= 0 or energy_kwh <= 0:
        raise ValueError("需求响应功率和目标电量必须大于 0")
    max_energy_kwh = max_kw * (end_minutes - start_minutes) / 60.0
    if energy_kwh > max_energy_kwh:
        raise ValueError("需求响应目标电量不能超过时间段内最大可响应电量")


def _validate_dr_baseline_configuration(
    *,
    baseline_source: DrBaselineSource | None,
    baseline_grid_import_kw: list[float] | None,
    reference_plan_id: str | None,
    start_time: str | None,
    end_time: str | None,
    required_reduction_kw: float | None,
) -> None:
    if baseline_source is None:
        raise ValueError("需求响应必须提供 dr_baseline_source")
    if baseline_source is DrBaselineSource.EXTERNAL:
        if baseline_grid_import_kw is None:
            raise ValueError("EXTERNAL 基线必须提供 dr_baseline_grid_import_kw")
        DemandResponseCommitment(
            start_time=start_time or "",
            end_time=end_time or "",
            baseline_grid_import_kw=baseline_grid_import_kw,
            required_reduction_kw=required_reduction_kw or 0.0,
            baseline_source=baseline_source,
            reference_plan_id=reference_plan_id,
        )
        return
    if reference_plan_id is None:
        raise ValueError("REFERENCE_PLAN 基线必须提供 reference_plan_id")
    if baseline_grid_import_kw is not None:
        raise ValueError("REFERENCE_PLAN 基线不得携带 dr_baseline_grid_import_kw")


def _time_of_day_minutes(value: str) -> int:
    try:
        hour_text, minute_text = value.split(":", maxsplit=1)
        hour = int(hour_text)
        minute = int(minute_text)
    except (TypeError, ValueError) as exc:
        raise ValueError("需求响应时间必须采用 HH:MM 格式") from exc
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("需求响应时间必须采用 HH:MM 格式")
    return hour * 60 + minute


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
            charge_start_count=stored.benefit.charge_start_count,
            discharge_start_count=stored.benefit.discharge_start_count,
            charge_start_cost_yuan=stored.benefit.charge_start_cost_yuan,
            discharge_start_cost_yuan=stored.benefit.discharge_start_cost_yuan,
            storage_start_cost_yuan=stored.benefit.storage_start_cost_yuan,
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
