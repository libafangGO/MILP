"""S1-07 优化持久化仓储测试。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from energy_core.timegrid import POINTS_PER_DAY, day_grid
from energy_domain import (
    GridConnection,
    ObjectiveProfile,
    OptimizationParameters,
    PlanStatus,
    SnapshotContent,
    StorageSpec,
)
from energy_optimizer import solve_dispatch

DEMO_DAY = date(2026, 8, 5)


def make_optimizer_snapshot() -> SnapshotContent:
    grid = day_grid(DEMO_DAY)
    prices = [0.25] * 32 + [1.4] * 32 + [0.65] * 32
    return SnapshotContent(
        park_id="park_demo_001",
        plan_date=DEMO_DAY,
        timestamps=grid,
        forecast_load_kw=[1200.0] * POINTS_PER_DAY,
        forecast_pv_kw=[0.0] * POINTS_PER_DAY,
        tariff_price_yuan_per_kwh=prices,
        export_price_yuan_per_kwh=0.38,
        storage_spec=StorageSpec(
            asset_id="asset_storage_001",
            capacity_kwh=4000.0,
            soc_min_percent=10.0,
            soc_max_percent=90.0,
            eta_charge=0.95,
            eta_discharge=0.95,
            max_charge_kw=2000.0,
            max_discharge_kw=2000.0,
            degradation_cost_per_kwh=0.15,
        ),
        grid_connection=GridConnection(
            id="grid_demo_001",
            park_id="park_demo_001",
            capacity_kw=6000.0,
            export_limit_kw=500.0,
        ),
        initial_soc_percent=50.0,
        available_charge_kw=[2000.0] * POINTS_PER_DAY,
        available_discharge_kw=[2000.0] * POINTS_PER_DAY,
        parameters=OptimizationParameters(
            terminal_soc_tolerance_percent=1.0,
            solver_time_limit_seconds=10.0,
            mip_gap=0.0,
        ),
    )


def test_repository_persists_plan_points_and_benefit(seeded_session: Session) -> None:
    from energy_api.repositories.optimization_repository import OptimizationRepository

    snapshot = make_optimizer_snapshot()
    result = solve_dispatch(snapshot)
    repo = OptimizationRepository(seeded_session)

    stored = repo.create_success(
        result=result,
        snapshot_id="snap_test_001",
        snapshot_checksum="checksum_001",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
        version=1,
    )

    fetched = repo.get_plan(stored.plan.id)
    assert fetched.plan.id == stored.plan.id
    assert fetched.plan.status == PlanStatus.VALIDATED
    assert len(fetched.plan.points) == POINTS_PER_DAY
    assert fetched.benefit.net_benefit_yuan == pytest.approx(result.benefit.net_benefit_yuan)
    assert fetched.benefit.charge_start_count == result.benefit.charge_start_count
    assert fetched.benefit.discharge_start_count == result.benefit.discharge_start_count
    assert fetched.benefit.storage_start_cost_yuan == pytest.approx(
        result.benefit.storage_start_cost_yuan
    )
    assert fetched.run.status == result.run.status


def test_repository_lists_plans_by_newest_version(seeded_session: Session) -> None:
    from energy_api.repositories.optimization_repository import OptimizationRepository

    snapshot = make_optimizer_snapshot()
    result = solve_dispatch(snapshot)
    repo = OptimizationRepository(seeded_session)
    first = repo.create_success(
        result=result,
        snapshot_id="snap_test_001",
        snapshot_checksum="checksum_001",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
        version=1,
    )
    second = repo.create_success(
        result=result,
        snapshot_id="snap_test_002",
        snapshot_checksum="checksum_002",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
        version=2,
    )

    plans = repo.list_plans(park_id="park_demo_001", plan_date=DEMO_DAY)

    assert [plan.plan.id for plan in plans] == [second.plan.id, first.plan.id]


def test_latest_plan_loads_only_newest_plan_points(seeded_session: Session) -> None:
    from energy_api.repositories.optimization_repository import OptimizationRepository

    snapshot = make_optimizer_snapshot()
    result = solve_dispatch(snapshot)
    repo = OptimizationRepository(seeded_session)
    stored_ids = []
    for version in range(1, 4):
        stored = repo.create_success(
            result=result,
            snapshot_id=f"snap_latest_{version:03d}",
            snapshot_checksum=f"checksum_latest_{version:03d}",
            snapshot_payload=snapshot.model_dump(mode="json"),
            sim_time=snapshot.timestamps[0],
            version=version,
        )
        stored_ids.append(stored.plan.id)
    seeded_session.expire_all()

    dispatch_point_selects = 0

    def count_dispatch_point_selects(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: object,
    ) -> None:
        nonlocal dispatch_point_selects
        normalized = statement.lower()
        if normalized.lstrip().startswith("select") and "dispatch_points" in normalized:
            dispatch_point_selects += 1

    engine = seeded_session.get_bind()
    event.listen(engine, "before_cursor_execute", count_dispatch_point_selects)
    try:
        latest = repo.latest_plan("park_demo_001", DEMO_DAY)
    finally:
        event.remove(engine, "before_cursor_execute", count_dispatch_point_selects)

    assert latest.plan.id == stored_ids[-1]
    assert dispatch_point_selects == 1


def test_latest_plans_by_profile_hydrates_only_matching_latest_plans(
    seeded_session: Session,
) -> None:
    from energy_api.repositories.optimization_repository import OptimizationRepository

    snapshot = make_optimizer_snapshot()
    base_result = solve_dispatch(snapshot)
    repo = OptimizationRepository(seeded_session)
    economic_ids = []
    for version in range(1, 4):
        stored = repo.create_success(
            result=base_result,
            snapshot_id=f"snap_profile_economic_{version:03d}",
            snapshot_checksum=f"checksum_profile_economic_{version:03d}",
            snapshot_payload=snapshot.model_dump(mode="json"),
            sim_time=snapshot.timestamps[0],
            version=version,
        )
        economic_ids.append(stored.plan.id)

    demand_response_result = base_result.model_copy(
        update={
            "run": base_result.run.model_copy(
                update={"objective_profile": ObjectiveProfile.DEMAND_RESPONSE}
            )
        },
        deep=True,
    )
    demand_response = repo.create_success(
        result=demand_response_result,
        snapshot_id="snap_profile_dr_001",
        snapshot_checksum="checksum_profile_dr_001",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
        version=4,
    )
    seeded_session.expire_all()

    dispatch_point_selects = 0

    def count_dispatch_point_selects(
        _conn: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: object,
    ) -> None:
        nonlocal dispatch_point_selects
        normalized = statement.lower()
        if normalized.lstrip().startswith("select") and "dispatch_points" in normalized:
            dispatch_point_selects += 1

    engine = seeded_session.get_bind()
    event.listen(engine, "before_cursor_execute", count_dispatch_point_selects)
    try:
        latest_by_profile = repo.latest_plans_by_profile(
            park_id="park_demo_001",
            profiles=[
                ObjectiveProfile.ECONOMIC_OPTIMAL,
                ObjectiveProfile.DEMAND_RESPONSE,
            ],
        )
    finally:
        event.remove(engine, "before_cursor_execute", count_dispatch_point_selects)

    assert latest_by_profile[ObjectiveProfile.ECONOMIC_OPTIMAL].plan.id == economic_ids[-1]
    assert latest_by_profile[ObjectiveProfile.DEMAND_RESPONSE].plan.id == demand_response.plan.id
    assert dispatch_point_selects == 2


def test_repository_benefit_trend_keeps_latest_version_per_day(
    seeded_session: Session,
) -> None:
    from energy_api.repositories.optimization_repository import OptimizationRepository

    first_day = make_optimizer_snapshot()
    second_date = DEMO_DAY + timedelta(days=1)
    second_day = first_day.model_copy(
        update={"plan_date": second_date, "timestamps": day_grid(second_date)}, deep=True
    )
    repo = OptimizationRepository(seeded_session)
    first = repo.create_success(
        result=solve_dispatch(first_day),
        snapshot_id="snap_trend_001",
        snapshot_checksum="checksum_trend_001",
        snapshot_payload=first_day.model_dump(mode="json"),
        sim_time=first_day.timestamps[0],
        version=1,
    )
    latest_first_day = repo.create_success(
        result=solve_dispatch(first_day),
        snapshot_id="snap_trend_002",
        snapshot_checksum="checksum_trend_002",
        snapshot_payload=first_day.model_dump(mode="json"),
        sim_time=first_day.timestamps[0],
        version=2,
    )
    second = repo.create_success(
        result=solve_dispatch(second_day),
        snapshot_id="snap_trend_003",
        snapshot_checksum="checksum_trend_003",
        snapshot_payload=second_day.model_dump(mode="json"),
        sim_time=second_day.timestamps[0],
        version=1,
    )

    trend = repo.latest_plans_by_day(
        park_id="park_demo_001", start_date=DEMO_DAY, end_date=second_date
    )

    assert [item.plan.id for item in trend] == [latest_first_day.plan.id, second.plan.id]
    assert first.plan.id not in {item.plan.id for item in trend}


def test_repository_publish_is_idempotent_and_does_not_change_points(
    seeded_session: Session,
) -> None:
    from energy_api.repositories.optimization_repository import OptimizationRepository

    snapshot = make_optimizer_snapshot()
    result = solve_dispatch(snapshot)
    repo = OptimizationRepository(seeded_session)
    stored = repo.create_success(
        result=result,
        snapshot_id="snap_test_001",
        snapshot_checksum="checksum_001",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
        version=1,
    )
    before = repo.get_plan(stored.plan.id)

    published = repo.publish_plan(stored.plan.id, published_at=snapshot.timestamps[0])
    republished = repo.publish_plan(stored.plan.id, published_at=snapshot.timestamps[0])

    assert published.plan.status == PlanStatus.PUBLISHED_SIMULATION
    assert republished.plan.status == PlanStatus.PUBLISHED_SIMULATION
    assert [point.model_dump() for point in before.plan.points] == [
        point.model_dump() for point in republished.plan.points
    ]
