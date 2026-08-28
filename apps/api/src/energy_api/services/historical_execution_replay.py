"""Replay latest historical plans with the current execution controller."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.orm import Session

from energy_api.repositories.execution_repository import ExecutionRepository
from energy_api.repositories.optimization_repository import OptimizationRepository
from energy_api.repositories.telemetry_repository import TelemetryRepository
from energy_domain import DispatchPlan, SnapshotContent

from .execution_replay import execution_record_from_replay_point, replay_execution


@dataclass(frozen=True)
class ReplaySummary:
    plan_count: int
    execution_point_count: int
    replayed_day_count: int
    plan_following_day_count: int
    corrected_point_count: int


def replay_latest_execution_history(
    session: Session,
    *,
    park_id: str,
    start_date: date,
    end_date: date,
) -> ReplaySummary:
    """Replace only latest-plan execution records, preserving immutable inputs."""
    optimization_repo = OptimizationRepository(session)
    execution_repo = ExecutionRepository(session)
    telemetry_repo = TelemetryRepository(session)
    stored_plans = optimization_repo.latest_plans_by_day(
        park_id=park_id,
        start_date=start_date,
        end_date=end_date,
    )
    previous_day, previous_final_soc = _previous_execution_state(
        optimization_repo,
        execution_repo,
        park_id=park_id,
        start_date=start_date,
    )
    execution_point_count = 0
    replayed_day_count = 0
    plan_following_day_count = 0
    corrected_point_count = 0

    for stored in stored_plans:
        snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
        initial_soc = (
            previous_final_soc
            if previous_day is not None
            and stored.plan.plan_date == previous_day + timedelta(days=1)
            else snapshot.initial_soc_percent
        )
        actual_load = _actual_series(telemetry_repo, stored.plan, "mp_load_total")
        actual_pv = _actual_series(telemetry_repo, stored.plan, "mp_pv_power")
        if actual_load is None or actual_pv is None:
            result = execution_repo.upsert_from_plan(
                stored.plan,
                storage_spec=snapshot.storage_spec,
                initial_soc_percent=initial_soc,
            )
            plan_following_day_count += 1
        else:
            replay = replay_execution(
                stored.plan,
                storage_spec=snapshot.storage_spec,
                initial_soc_percent=initial_soc,
                actual_load_kw=actual_load,
                actual_pv_kw=actual_pv,
                available_charge_kw=snapshot.available_charge_kw,
                available_discharge_kw=snapshot.available_discharge_kw,
                commitments=snapshot.execution_commitments,
            )
            result = execution_repo.upsert_records(
                [
                    execution_record_from_replay_point(plan_id=stored.plan.id, point=point)
                    for point in replay.points
                ]
            )
            replayed_day_count += 1
            corrected_point_count += sum(
                point.actual_kw != point.planned_kw for point in replay.points
            )
        execution_point_count += result.point_count
        previous_day = stored.plan.plan_date
        previous_final_soc = result.final_soc_percent

    return ReplaySummary(
        plan_count=len(stored_plans),
        execution_point_count=execution_point_count,
        replayed_day_count=replayed_day_count,
        plan_following_day_count=plan_following_day_count,
        corrected_point_count=corrected_point_count,
    )


def _actual_series(
    telemetry_repo: TelemetryRepository,
    plan: DispatchPlan,
    point_id: str,
) -> list[float] | None:
    points = plan.points
    values = telemetry_repo.query(
        point_ids=[point_id],
        start=points[0].ts,
        end=points[-1].ts + timedelta(minutes=15),
        limit=10_000,
    )
    by_ts = {point.ts: point.value for point in values}
    series = [by_ts.get(point.ts) for point in points]
    if any(value is None for value in series):
        return None
    return [float(value) for value in series if value is not None]


def _previous_execution_state(
    optimization_repo: OptimizationRepository,
    execution_repo: ExecutionRepository,
    *,
    park_id: str,
    start_date: date,
) -> tuple[date | None, float | None]:
    """Seed a batch from the immediately preceding latest execution result."""
    previous_day = start_date - timedelta(days=1)
    previous_plans = optimization_repo.latest_plans_by_day(
        park_id=park_id,
        start_date=previous_day,
        end_date=previous_day,
    )
    if not previous_plans:
        return None, None
    previous_points = execution_repo.list_by_plan(previous_plans[0].plan.id)
    if not previous_points:
        return None, None
    return previous_day, previous_points[-1].actual_soc_percent
