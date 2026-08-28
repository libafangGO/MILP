"""日内滚动优化的单时点编排与日前回退。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session

from energy_api.repositories import ForecastRepository, IntradayOptimizationRepository
from energy_api.repositories.execution_repository import (
    ExecutionRepository,
    IntradayExecutionDecisionRecord,
)
from energy_api.repositories.intraday_repository import IntradayReplayExecutionRecord
from energy_api.repositories.optimization_repository import OptimizationRepository
from energy_api.repositories.telemetry_repository import TelemetryRepository
from energy_api.services.execution_controller import control_interval
from energy_core.clock import Clock
from energy_core.errors import InfeasibleError, NotFoundError
from energy_core.timegrid import DEMO_FIXED_TIMEZONE, POINTS_PER_DAY, fixed_demo_day_grid
from energy_domain import (
    ForecastPurpose,
    ForecastRun,
    ForecastTarget,
    IntradayOptimizationParameters,
    IntradayRequestSource,
    IntradaySnapshotContent,
    RunStatus,
    SnapshotContent,
    SolveStatus,
    StorageOperatingState,
)
from energy_forecasting import (
    IntradayForecastParameters,
    forecast_intraday_remaining_day,
)
from energy_optimizer.intraday import IntradayOptimizationSolveError, solve_intraday_dispatch
from energy_optimizer.intraday_validator import IntradayDispatchValidationError


@dataclass(frozen=True)
class IntradayTickResult:
    request_source: IntradayRequestSource
    requested_storage_kw: float
    base_plan_id: str | None
    issue_time: object
    intraday_run_id: str | None = None
    fallback_reason: str | None = None


@dataclass(frozen=True)
class HistoricalReplayState:
    """由已经完成的回放首点构造下一时点的唯一状态。"""

    current_soc_percent: float
    previous_state: StorageOperatingState
    realized_grid_import_peak_kw: float


def run_intraday_tick(
    *,
    session: Session,
    clock: Clock,
    park_id: str,
    base_plan_id: str | None = None,
    historical_replay: bool = False,
) -> IntradayTickResult:
    """在一个时钟边界生成首点控制请求；重复触发复用既有运行。"""
    # 日前计划和全年演示遥测采用固定 UTC+01:00 的 96 点网格。将实时钟映射到
    # 同一网格，避免 Europe/Berlin 夏令时把剩余日错误判为跨日，并确保首点能精确
    # 对齐日前计划和实际数据截止点。
    issue_time = clock.now_interval().astimezone(DEMO_FIXED_TIMEZONE)
    intraday_repo = IntradayOptimizationRepository(session)
    existing = intraday_repo.get_by_effective_key(park_id, issue_time)
    if existing is not None:
        return _stored_tick_result(existing)

    plan_repo = OptimizationRepository(session)
    try:
        stored = (
            plan_repo.get_plan(base_plan_id)
            if base_plan_id is not None
            else plan_repo.latest_plan(park_id, issue_time.date())
        )
    except NotFoundError:
        failed = intraday_repo.create_failure(
            park_id=park_id,
            issue_time=issue_time,
            base_plan_id=None,
            snapshot=None,
            status=SolveStatus.FAILED,
            reason="DAY_AHEAD_PLAN_MISSING",
        )
        return IntradayTickResult(
            request_source=IntradayRequestSource.DAY_AHEAD_FALLBACK,
            requested_storage_kw=0.0,
            base_plan_id=None,
            issue_time=issue_time,
            intraday_run_id=failed.run.id,
            fallback_reason=failed.run.fallback_reason,
        )

    if stored.plan.park_id != park_id or stored.plan.plan_date != issue_time.date():
        return _persist_fallback(
            intraday_repo=intraday_repo,
            park_id=park_id,
            issue_time=issue_time,
            base_plan_id=stored.plan.id,
            reason="DAY_AHEAD_PLAN_MISMATCH",
            requested_storage_kw=_day_ahead_power(stored, issue_time),
        )

    try:
        snapshot = _build_intraday_snapshot(
            session,
            stored,
            issue_time,
            historical_replay=historical_replay,
        )
        result = solve_intraday_dispatch(snapshot)
        persisted = intraday_repo.create_success(result)
        first = persisted.proposal.points[0] if persisted.proposal is not None else None
        if first is None:
            raise IntradayDispatchValidationError("日内滚动未生成首点提案")
        actual_load_kw, actual_pv_kw = (
            _actual_interval_values(TelemetryRepository(session), issue_time)
            if historical_replay
            else (snapshot.forecast_load_kw[0], snapshot.forecast_pv_kw[0])
        )
        control = control_interval(
            planned_storage_kw=_day_ahead_power(stored, issue_time),
            requested_storage_kw=first.storage_power_kw,
            planned_grid_net_kw=(
                stored.plan.points[_day_index(issue_time)].grid_import_kw
                - stored.plan.points[_day_index(issue_time)].grid_export_kw
            ),
            planned_soc_percent=stored.plan.points[_day_index(issue_time)].planned_soc_percent,
            actual_load_kw=actual_load_kw,
            actual_pv_kw=actual_pv_kw,
            energy_kwh=snapshot.storage_spec.energy_at(snapshot.current_soc_percent),
            storage_spec=snapshot.storage_spec,
            available_charge_kw=snapshot.available_charge_kw[0],
            available_discharge_kw=snapshot.available_discharge_kw[0],
            remaining_available_charge_kw=snapshot.available_charge_kw[1:],
            remaining_available_discharge_kw=snapshot.available_discharge_kw[1:],
            commitments=snapshot.execution_commitments,
            interval_index=_day_index(issue_time),
        )
        if not historical_replay:
            ExecutionRepository(session).create_intraday_decision(
                IntradayExecutionDecisionRecord(
                    base_plan_id=stored.plan.id,
                    ts=issue_time,
                    intraday_run_id=persisted.run.id,
                    request_source=IntradayRequestSource.INTRADAY_MILP.value,
                    day_ahead_storage_kw=_day_ahead_power(stored, issue_time),
                    requested_storage_kw=first.storage_power_kw,
                    controller_command_kw=control.executed_kw,
                    request_execution_deviation_kw=control.request_execution_deviation_kw,
                    forecast_load_kw=snapshot.forecast_load_kw[0],
                    forecast_pv_kw=snapshot.forecast_pv_kw[0],
                    start_soc_percent=snapshot.current_soc_percent,
                )
            )
        if historical_replay:
            intraday_repo.create_replay_execution(
                IntradayReplayExecutionRecord(
                    intraday_run_id=persisted.run.id,
                    base_plan_id=stored.plan.id,
                    ts=issue_time,
                    command_kw=control.executed_kw,
                    start_soc_percent=snapshot.current_soc_percent,
                    end_soc_percent=control.executed_soc_percent,
                    actual_load_kw=actual_load_kw,
                    actual_pv_kw=actual_pv_kw,
                    grid_import_kw=control.actual_grid_import_kw,
                    grid_export_kw=control.actual_grid_export_kw,
                    status=control.status,
                )
            )
        return IntradayTickResult(
            request_source=IntradayRequestSource.INTRADAY_MILP,
            requested_storage_kw=control.executed_kw,
            base_plan_id=stored.plan.id,
            issue_time=issue_time,
            intraday_run_id=persisted.run.id,
        )
    except (
        InfeasibleError,
        IntradayOptimizationSolveError,
        IntradayDispatchValidationError,
        ValueError,
    ) as exc:
        return _persist_fallback(
            intraday_repo=intraday_repo,
            park_id=park_id,
            issue_time=issue_time,
            base_plan_id=stored.plan.id,
            reason=f"INTRADAY_SOLVE_FALLBACK:{type(exc).__name__}",
            requested_storage_kw=_day_ahead_power(stored, issue_time),
        )


def _build_intraday_snapshot(
    session: Session,
    stored,
    issue_time,
    *,
    historical_replay: bool = False,
) -> IntradaySnapshotContent:
    day_snapshot = stored.snapshot_payload
    timestamps = fixed_demo_day_grid(stored.plan.plan_date)
    start_index = _day_index(issue_time)
    if start_index >= POINTS_PER_DAY:
        raise ValueError("日内时点超出日前计划范围")
    day_content = SnapshotContent.model_validate(day_snapshot)
    telemetry_repo = TelemetryRepository(session)
    completed = telemetry_repo.query_completed_prefix(
        point_ids=["mp_load_total", "mp_pv_power"],
        start=timestamps[0],
        cutoff=issue_time,
    )
    completed_load = [point for point in completed if point.point_id == "mp_load_total"]
    completed_pv = [point for point in completed if point.point_id == "mp_pv_power"]
    forecast = forecast_intraday_remaining_day(
        base_timestamps=timestamps,
        base_load_kw=day_content.forecast_load_kw,
        base_pv_kw=day_content.forecast_pv_kw,
        completed_load=completed_load,
        completed_pv=completed_pv,
        data_cutoff_time=issue_time,
        parameters=IntradayForecastParameters(),
    )
    forecast_repo = ForecastRepository(session)
    load_run_id = _persist_intraday_forecast(
        forecast_repo,
        park_id=stored.plan.park_id,
        base_plan_id=stored.plan.id,
        issue_time=issue_time,
        target=ForecastTarget.LOAD,
        model_name="intraday_load_residual",
        points=forecast.load.points,
        metrics=forecast.load.metrics,
    )
    pv_run_id = _persist_intraday_forecast(
        forecast_repo,
        park_id=stored.plan.park_id,
        base_plan_id=stored.plan.id,
        issue_time=issue_time,
        target=ForecastTarget.PV,
        model_name="intraday_pv_ratio",
        points=forecast.pv.points,
        metrics=forecast.pv.metrics,
    )
    execution = ExecutionRepository(session).list_by_plan(stored.plan.id)
    completed_execution = [point for point in execution if point.ts < issue_time]
    if historical_replay:
        replay_state = _historical_replay_state(
            IntradayOptimizationRepository(session).list_replay_execution_by_plan(
                stored.plan.id,
                before=issue_time,
            ),
            initial_soc_percent=day_content.initial_soc_percent,
        )
        current_soc = replay_state.current_soc_percent
        previous_state = replay_state.previous_state
        realized_grid_import_peak_kw = replay_state.realized_grid_import_peak_kw
    else:
        current_soc = (
            completed_execution[-1].actual_soc_percent
            if completed_execution
            else day_content.initial_soc_percent
        )
        previous_power_kw = completed_execution[-1].actual_kw if completed_execution else 0.0
        previous_state = _storage_state(previous_power_kw)
        realized_grid_import_peak_kw = max(
            (point.actual_kw for point in completed_execution), default=0.0
        )
    actual_data_end_time = max((point.ts for point in completed), default=None)
    return IntradaySnapshotContent(
        base_plan_id=stored.plan.id,
        base_snapshot_checksum=stored.run.snapshot_id,
        issue_time=issue_time,
        data_cutoff_time=issue_time,
        actual_data_end_time=actual_data_end_time,
        timestamps=timestamps[start_index:],
        load_forecast_run_id=load_run_id,
        pv_forecast_run_id=pv_run_id,
        forecast_load_kw=[point.p50 for point in forecast.load.points],
        forecast_pv_kw=[point.p50 for point in forecast.pv.points],
        tariff_price_yuan_per_kwh=day_content.tariff_price_yuan_per_kwh[start_index:],
        day_ahead_storage_power_kw=[
            point.storage_power_kw for point in stored.plan.points[start_index:]
        ],
        day_ahead_soc_percent=[
            point.planned_soc_percent for point in stored.plan.points[start_index:]
        ],
        current_soc_percent=current_soc,
        previous_storage_state=previous_state,
        available_charge_kw=day_content.available_charge_kw[start_index:],
        available_discharge_kw=day_content.available_discharge_kw[start_index:],
        realized_grid_import_peak_kw=realized_grid_import_peak_kw,
        remaining_dr_energy_kwh=day_content.parameters.dr_energy_kwh or 0.0,
        storage_spec=day_content.storage_spec,
        grid_connection=day_content.grid_connection,
        parameters=IntradayOptimizationParameters(),
        day_ahead_parameters=day_content.parameters,
        execution_commitments=day_content.execution_commitments,
    )


def _historical_replay_state(
    records: list[IntradayReplayExecutionRecord],
    *,
    initial_soc_percent: float,
) -> HistoricalReplayState:
    """只从严格早于当前边界的历史回放记录恢复状态。"""
    if not records:
        return HistoricalReplayState(
            current_soc_percent=initial_soc_percent,
            previous_state=StorageOperatingState.IDLE,
            realized_grid_import_peak_kw=0.0,
        )
    last = records[-1]
    return HistoricalReplayState(
        current_soc_percent=last.end_soc_percent,
        previous_state=_storage_state(last.command_kw),
        realized_grid_import_peak_kw=max(record.grid_import_kw for record in records),
    )


def _storage_state(power_kw: float) -> StorageOperatingState:
    return (
        StorageOperatingState.CHARGE
        if power_kw < 0.0
        else StorageOperatingState.DISCHARGE
        if power_kw > 0.0
        else StorageOperatingState.IDLE
    )


def _actual_interval_values(
    telemetry_repo: TelemetryRepository,
    issue_time,
) -> tuple[float, float]:
    """读取当前已执行区间的实测值，仅用于回放首点执行结算。"""
    points = telemetry_repo.query(
        point_ids=["mp_load_total", "mp_pv_power"],
        start=issue_time,
        end=issue_time + timedelta(minutes=15),
        limit=2,
    )
    values = {point.point_id: point.value for point in points}
    missing = {"mp_load_total", "mp_pv_power"} - values.keys()
    if missing:
        raise ValueError(f"历史回放缺少当前时段实测数据: {', '.join(sorted(missing))}")
    return values["mp_load_total"], values["mp_pv_power"]


def _persist_intraday_forecast(
    repository: ForecastRepository,
    *,
    park_id: str,
    base_plan_id: str,
    issue_time,
    target: ForecastTarget,
    model_name: str,
    points,
    metrics,
) -> str:
    run_id = (
        f"fc_{target.value.lower()}_intraday_"
        f"{issue_time.strftime('%Y%m%dT%H%M')}_{uuid.uuid4().hex[:6]}"
    )
    horizon_end = points[-1].ts + timedelta(minutes=15)
    run = ForecastRun(
        id=run_id,
        park_id=park_id,
        target=target,
        purpose=ForecastPurpose.INTRADAY,
        issue_time=issue_time,
        data_cutoff_time=issue_time,
        base_plan_id=base_plan_id,
        horizon_start=issue_time,
        horizon_end=horizon_end,
        model_name=model_name,
        model_version="intraday-v1",
        baseline_model=model_name,
        status=RunStatus.SUCCEEDED,
        metrics=metrics,
        metrics_baseline=metrics,
        created_at=issue_time,
    )
    repository.create_run(run, points)
    return run_id


def _persist_fallback(
    *,
    intraday_repo: IntradayOptimizationRepository,
    park_id: str,
    issue_time,
    base_plan_id: str,
    reason: str,
    requested_storage_kw: float,
) -> IntradayTickResult:
    stored = intraday_repo.create_failure(
        park_id=park_id,
        issue_time=issue_time,
        base_plan_id=base_plan_id,
        snapshot=None,
        status=SolveStatus.FAILED,
        reason=reason,
    )
    return IntradayTickResult(
        request_source=IntradayRequestSource.DAY_AHEAD_FALLBACK,
        requested_storage_kw=requested_storage_kw,
        base_plan_id=base_plan_id,
        issue_time=issue_time,
        intraday_run_id=stored.run.id,
        fallback_reason=reason,
    )


def _stored_tick_result(stored) -> IntradayTickResult:
    if stored.proposal is not None:
        return IntradayTickResult(
            request_source=IntradayRequestSource.INTRADAY_MILP,
            requested_storage_kw=stored.proposal.points[0].storage_power_kw,
            base_plan_id=stored.run.base_plan_id,
            issue_time=stored.run.issue_time,
            intraday_run_id=stored.run.id,
        )
    return IntradayTickResult(
        request_source=IntradayRequestSource.DAY_AHEAD_FALLBACK,
        requested_storage_kw=0.0,
        base_plan_id=stored.run.base_plan_id,
        issue_time=stored.run.issue_time,
        intraday_run_id=stored.run.id,
        fallback_reason=stored.run.fallback_reason,
    )


def _day_index(issue_time) -> int:
    return issue_time.hour * 4 + issue_time.minute // 15


def _day_ahead_power(stored, issue_time) -> float:
    return stored.plan.points[_day_index(issue_time)].storage_power_kw
