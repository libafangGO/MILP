from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from energy_api.db.models import DispatchPlanRow, OptimizationRunRow, SnapshotRow
from energy_api.repositories.forecast_repository import ForecastRepository
from energy_core.timegrid import fixed_demo_day_grid
from energy_domain import (
    Confidence,
    ForecastMetrics,
    ForecastPoint,
    ForecastPurpose,
    ForecastRun,
    ForecastTarget,
    RunStatus,
)


def _run(
    *,
    run_id: str,
    target: ForecastTarget,
    horizon_start: datetime,
    horizon_end: datetime,
    created_at: datetime,
    status: RunStatus = RunStatus.SUCCEEDED,
) -> ForecastRun:
    return ForecastRun(
        id=run_id,
        park_id="park_demo_001",
        target=target,
        issue_time=created_at,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        model_name="same_time_average",
        model_version="baseline-v1",
        baseline_model="same_time_average",
        status=status,
        metrics=ForecastMetrics(),
        metrics_baseline=ForecastMetrics(),
        created_at=created_at,
    )


def _points(run_id: str, grid: list[datetime]) -> list[ForecastPoint]:
    return [
        ForecastPoint(
            run_id=run_id,
            ts=ts,
            p50=100.0 + index,
            confidence=Confidence.MEDIUM,
            confidence_score=0.5,
        )
        for index, ts in enumerate(grid)
    ]


def _persist_base_plan(session: Session, *, plan_id: str, created_at: datetime) -> None:
    snapshot_id = f"snap_{plan_id}"
    run_id = f"opt_{plan_id}"
    session.add_all(
        [
            SnapshotRow(
                id=snapshot_id,
                park_id="park_demo_001",
                created_at=created_at,
                sim_time=created_at,
                checksum="test-checksum",
                payload={},
            ),
            OptimizationRunRow(
                id=run_id,
                snapshot_id=snapshot_id,
                park_id="park_demo_001",
                objective_profile="STAGE_1_ARBITRAGE",
                solver="highs",
                solver_version="test",
                status="SUCCEEDED",
                gap=0.0,
                solve_seconds=0.0,
                code_version="test",
                created_at=created_at,
                infeasibility_diagnosis=None,
            ),
            DispatchPlanRow(
                id=plan_id,
                run_id=run_id,
                park_id="park_demo_001",
                plan_date=created_at.date(),
                version=1,
                status="VALIDATED",
                published_at=None,
                is_dr_reference=False,
            ),
        ]
    )
    session.flush()


def test_latest_complete_run_covering_returns_newest_matching_run(
    seeded_session: Session,
) -> None:
    repo = ForecastRepository(seeded_session)
    grid = fixed_demo_day_grid(datetime(2026, 8, 19).date())
    horizon_start = grid[0]
    horizon_end = grid[-1] + (grid[1] - grid[0])

    older = _run(
        run_id="fc_load_older",
        target=ForecastTarget.LOAD,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        created_at=horizon_start,
    )
    newer = _run(
        run_id="fc_load_newer",
        target=ForecastTarget.LOAD,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        created_at=horizon_start.replace(hour=1),
    )
    repo.create_run(older, _points(older.id, grid))
    repo.create_run(newer, _points(newer.id, grid))

    latest = repo.latest_complete_run_covering(
        park_id="park_demo_001",
        target=ForecastTarget.LOAD,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
    )

    assert latest is not None
    run, points = latest
    assert run.id == newer.id
    assert len(points) == 96
    assert points[0].ts == grid[0]
    assert points[-1].ts == grid[-1]


def test_latest_complete_run_covering_ignores_incomplete_or_non_succeeded_runs(
    seeded_session: Session,
) -> None:
    repo = ForecastRepository(seeded_session)
    grid = fixed_demo_day_grid(datetime(2026, 8, 19).date())
    horizon_start = grid[0]
    interval = grid[1] - grid[0]
    horizon_end = grid[-1] + interval

    incomplete = _run(
        run_id="fc_load_incomplete",
        target=ForecastTarget.LOAD,
        horizon_start=horizon_start,
        horizon_end=horizon_end - interval,
        created_at=horizon_start.replace(hour=2),
    )
    failed = _run(
        run_id="fc_load_failed",
        target=ForecastTarget.LOAD,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        created_at=horizon_start.replace(hour=3),
        status=RunStatus.FAILED,
    )
    wrong_target = _run(
        run_id="fc_pv_ok",
        target=ForecastTarget.PV,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        created_at=horizon_start.replace(hour=4),
    )
    repo.create_run(incomplete, _points(incomplete.id, grid[:-1]))
    repo.create_run(failed, _points(failed.id, grid))
    repo.create_run(wrong_target, _points(wrong_target.id, grid))

    latest = repo.latest_complete_run_covering(
        park_id="park_demo_001",
        target=ForecastTarget.LOAD,
        horizon_start=horizon_start,
        horizon_end=horizon_end,
    )

    assert latest is None


def test_create_run_persists_intraday_forecast_lineage(
    seeded_session: Session,
) -> None:
    repo = ForecastRepository(seeded_session)
    grid = fixed_demo_day_grid(datetime(2026, 8, 19).date())
    cutoff = grid[48]
    _persist_base_plan(seeded_session, plan_id="plan_demo_001", created_at=cutoff)
    run = _run(
        run_id="fc_load_intraday",
        target=ForecastTarget.LOAD,
        horizon_start=cutoff,
        horizon_end=grid[-1] + (grid[1] - grid[0]),
        created_at=cutoff,
    ).model_copy(
        update={
            "purpose": ForecastPurpose.INTRADAY,
            "data_cutoff_time": cutoff,
            "base_plan_id": "plan_demo_001",
        }
    )

    created = repo.create_run(run, _points(run.id, grid[48:]))
    loaded, _ = repo.get_run_with_points(created.id)

    assert loaded.purpose is ForecastPurpose.INTRADAY
    assert loaded.data_cutoff_time == cutoff
    assert loaded.base_plan_id == "plan_demo_001"
