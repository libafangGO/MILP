"""Create deterministic execution evidence for completed strategy intervals."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from energy_api.repositories.execution_repository import ExecutionRepository
from energy_api.repositories.optimization_repository import StoredOptimization
from energy_api.repositories.telemetry_repository import TelemetryRepository
from energy_core.timegrid import PARK_TIMEZONE, POINTS_PER_DAY
from energy_domain import DispatchPoint, SnapshotContent

from .execution_replay import execution_record_from_replay_point, replay_execution_prefix


def ensure_actual_execution_replay(
    session: Session,
    stored: StoredOptimization,
    *,
    now: datetime,
) -> int:
    """Persist actual replay evidence for completed intervals of one selected plan."""
    completed_count = completed_interval_count(stored.plan.plan_date, now, stored.plan.points)
    if completed_count == 0:
        return 0

    actual_load = _actual_series(session, stored, "mp_load_total")
    actual_pv = _actual_series(session, stored, "mp_pv_power")
    if actual_load is None or actual_pv is None:
        return 0

    execution_repo = ExecutionRepository(session)
    existing = {
        record.ts: record
        for record in execution_repo.list_by_plan(stored.plan.id)
    }
    completed_points = stored.plan.points[:completed_count]
    if all(
        existing.get(point.ts) is not None
        and existing[point.ts].evidence_source.value == "ACTUAL_EXECUTION_REPLAY"
        and "PLANNED_GRID_CORRECTION" not in existing[point.ts].reason_codes
        for point in completed_points
    ):
        return 0

    snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
    replay = replay_execution_prefix(
        stored.plan,
        point_count=completed_count,
        storage_spec=snapshot.storage_spec,
        initial_soc_percent=snapshot.initial_soc_percent,
        actual_load_kw=actual_load,
        actual_pv_kw=actual_pv,
        available_charge_kw=snapshot.available_charge_kw,
        available_discharge_kw=snapshot.available_discharge_kw,
        commitments=snapshot.execution_commitments,
    )
    result = execution_repo.upsert_records(
        [
            execution_record_from_replay_point(
                plan_id=stored.plan.id,
                point=point,
            )
            for point in replay.points
        ]
    )
    return result.point_count


def completed_interval_count(
    plan_date: date,
    now: datetime,
    plan_points: list[DispatchPoint],
) -> int:
    """Return intervals whose 15-minute execution window has ended."""
    local_now = now.astimezone(PARK_TIMEZONE)
    if plan_date < local_now.date():
        return min(len(plan_points), POINTS_PER_DAY)
    if plan_date > local_now.date():
        return 0
    return sum(
        1
        for point in plan_points
        if point.ts + timedelta(minutes=15) <= local_now
    )


def _actual_series(
    session: Session,
    stored: StoredOptimization,
    point_id: str,
) -> list[float] | None:
    points = stored.plan.points
    telemetry = TelemetryRepository(session).query(
        point_ids=[point_id],
        start=points[0].ts,
        end=points[-1].ts + timedelta(minutes=15),
        limit=10_000,
    )
    by_ts = {point.ts: point.value for point in telemetry}
    values = [by_ts.get(point.ts) for point in points]
    if any(value is None for value in values):
        return None
    return [float(value) for value in values if value is not None]
