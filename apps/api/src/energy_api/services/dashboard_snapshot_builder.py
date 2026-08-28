"""Build and refresh materialized dashboard statistics."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Literal

from sqlalchemy.orm import Session

from energy_api.modules.dashboard.service import aggregate_period
from energy_api.repositories.dashboard_statistics_repository import DashboardStatisticsRepository
from energy_api.repositories.execution_repository import ExecutionPointRecord, ExecutionRepository
from energy_api.repositories.optimization_repository import OptimizationRepository
from energy_api.repositories.park_repository import ParkRepository
from energy_api.repositories.telemetry_repository import TelemetryRepository
from energy_core.errors import NotFoundError
from energy_core.timegrid import PARK_TIMEZONE
from energy_domain import QualityCode, TelemetryPoint

ENERGY_POINT_IDS = [
    "mp_load_total",
    "mp_pv_power",
    "mp_grid_import",
    "mp_grid_export",
    "mp_storage_power",
    "mp_storage_soc",
]


def energy_statistics_bounds(
    anchor: date,
    period: Literal["day", "month", "quarter"],
) -> tuple[datetime, datetime]:
    if period == "day":
        start_day = anchor
    elif period == "month":
        start_day = anchor.replace(day=1)
    else:
        start_day = anchor.replace(month=((anchor.month - 1) // 3) * 3 + 1, day=1)

    if period == "day":
        end_day = start_day + timedelta(days=1)
    else:
        months = 1 if period == "month" else 3
        end_day = _add_months(start_day, months)
    return (
        datetime.combine(start_day, time.min, tzinfo=PARK_TIMEZONE),
        datetime.combine(end_day, time.min, tzinfo=PARK_TIMEZONE),
    )


def rebuild_dashboard_snapshots(
    session: Session,
    *,
    park_id: str,
    start_date: date,
    end_date: date,
    as_of: datetime,
) -> None:
    """Materialize benefits and energy totals for an inclusive local-date range."""
    if end_date < start_date:
        return
    refresh_benefit_snapshots(
        session,
        park_id=park_id,
        start_date=start_date,
        end_date=end_date,
        as_of=as_of,
    )
    refresh_energy_statistics_for_dates(
        session,
        park_id=park_id,
        dates={
            start_date + timedelta(days=index)
            for index in range((end_date - start_date).days + 1)
        },
        as_of=as_of,
    )


def refresh_benefit_snapshots(
    session: Session,
    *,
    park_id: str,
    start_date: date,
    end_date: date,
    as_of: datetime,
) -> None:
    repository = DashboardStatisticsRepository(session)
    for item in OptimizationRepository(session).latest_benefits_by_day(
        park_id=park_id,
        start_date=start_date,
        end_date=end_date,
    ):
        repository.upsert_benefit(
            park_id=park_id,
            period_start=item.period_start,
            plan_id=item.plan_id,
            plan_version=item.plan_version,
            objective_profile=item.objective_profile,
            gross_benefit_yuan=item.gross_benefit_yuan,
            degradation_cost_yuan=item.degradation_cost_yuan,
            net_benefit_yuan=item.net_benefit_yuan,
            calculated_at=as_of,
        )


def refresh_energy_statistics_for_dates(
    session: Session,
    *,
    park_id: str,
    dates: set[date],
    as_of: datetime,
) -> None:
    if not dates:
        return

    local_as_of = as_of.astimezone(PARK_TIMEZONE)
    storage_capacity_kwh = ParkRepository(session).get_storage_spec(park_id).capacity_kwh
    daily_repository = DashboardStatisticsRepository(session)
    affected_periods: set[tuple[str, date]] = set()
    for current_day in sorted(dates):
        period_start, period_end = energy_statistics_bounds(current_day, "day")
        if period_start >= local_as_of:
            continue
        points = TelemetryRepository(session).query(
            point_ids=ENERGY_POINT_IDS,
            start=period_start,
            end=period_end,
            limit=10_000,
        )
        points = _merge_execution_storage_points(
            points,
            execution_points=_execution_points_for_day(session, park_id, current_day),
        )
        if not points:
            continue
        aggregate = aggregate_period(
            points,
            period_start=period_start,
            period_end=period_end,
            as_of=min(local_as_of, period_end),
            storage_capacity_kwh=storage_capacity_kwh,
            peak_reduction_kw=None,
        )
        daily_repository.upsert_energy(
            park_id=park_id,
            period="day",
            period_start=period_start,
            period_end=period_end,
            as_of=min(local_as_of, period_end),
            source="TELEMETRY_AGGREGATION",
            energy=aggregate.energy.model_dump(),
        )
        affected_periods.add(("month", period_start.date()))
        affected_periods.add(("quarter", period_start.date()))

    for period, anchor_day in sorted(affected_periods):
        period_start, period_end = energy_statistics_bounds(anchor_day, period)  # type: ignore[arg-type]
        daily_rows = daily_repository.list_energy(
            park_id=park_id,
            period="day",
            start=period_start,
            end=period_end,
        )
        if not daily_rows:
            continue
        energy = {
            field: sum(getattr(row, field) for row in daily_rows)
            for field in (
                "load_kwh",
                "pv_generation_kwh",
                "grid_import_kwh",
                "grid_export_kwh",
                "storage_charge_kwh",
                "storage_discharge_kwh",
            )
        }
        daily_repository.upsert_energy(
            park_id=park_id,
            period=period,
            period_start=period_start,
            period_end=period_end,
            as_of=min(max(local_as_of, period_start), period_end),
            source="TELEMETRY_AGGREGATION",
            energy=energy,
        )


def _add_months(start_day: date, months: int) -> date:
    month_index = start_day.year * 12 + start_day.month - 1 + months
    return date(month_index // 12, month_index % 12 + 1, 1)


def _execution_points_for_day(
    session: Session,
    park_id: str,
    current_day: date,
) -> list[ExecutionPointRecord]:
    stored = _latest_plan_or_none(session, park_id, current_day)
    if stored is None:
        return []
    records = ExecutionRepository(session).list_by_plan(stored.plan.id)
    if records:
        return records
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


def _latest_plan_or_none(
    session: Session,
    park_id: str,
    current_day: date,
):
    try:
        return OptimizationRepository(session).latest_plan(park_id, current_day)
    except NotFoundError:
        return None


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
