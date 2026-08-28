from __future__ import annotations

from sqlalchemy.orm import Session

from energy_api.db.models import DispatchPlanRow, OptimizationRunRow, SnapshotRow
from energy_api.repositories.intraday_repository import (
    IntradayOptimizationRepository,
    IntradayReplayExecutionRecord,
)
from energy_optimizer.intraday import solve_intraday_dispatch
from tests.unit.test_intraday_optimizer import _snapshot


def _persist_base_plan(session: Session, *, plan_id: str) -> None:
    snapshot = _snapshot(prices=[0.1, 1.5])
    session.add_all(
        [
            SnapshotRow(
                id="snap_base_plan",
                park_id="park_demo_001",
                created_at=snapshot.issue_time,
                sim_time=snapshot.issue_time,
                checksum="base-checksum",
                payload={},
            ),
            OptimizationRunRow(
                id="opt_base_plan",
                snapshot_id="snap_base_plan",
                park_id="park_demo_001",
                objective_profile="STAGE_1_ARBITRAGE",
                solver="highs",
                solver_version="test",
                status="OPTIMAL",
                gap=0.0,
                solve_seconds=0.0,
                code_version="test",
                created_at=snapshot.issue_time,
                infeasibility_diagnosis=None,
            ),
            DispatchPlanRow(
                id=plan_id,
                run_id="opt_base_plan",
                park_id="park_demo_001",
                plan_date=snapshot.issue_time.date(),
                version=1,
                status="VALIDATED",
                published_at=None,
                is_dr_reference=False,
            ),
        ]
    )
    session.flush()


def test_create_success_is_append_only_and_idempotent(seeded_session: Session) -> None:
    _persist_base_plan(seeded_session, plan_id="plan_demo_001")
    repo = IntradayOptimizationRepository(seeded_session)
    result = solve_intraday_dispatch(_snapshot(prices=[0.1, 1.5]))

    first = repo.create_success(result)
    repeated = repo.create_success(result)

    assert repeated.run.id == first.run.id
    assert first.proposal is not None
    assert len(first.proposal.points) == 2
    assert repo.get_run(first.run.id).snapshot_payload is not None


def test_new_issue_time_creates_new_proposal_without_overwriting_old(
    seeded_session: Session,
) -> None:
    _persist_base_plan(seeded_session, plan_id="plan_demo_001")
    repo = IntradayOptimizationRepository(seeded_session)
    first = repo.create_success(solve_intraday_dispatch(_snapshot(prices=[0.1, 1.5])))
    later_snapshot = _snapshot(prices=[0.1], current_soc_percent=50.0)
    later_snapshot = later_snapshot.model_copy(
        update={
            "issue_time": later_snapshot.timestamps[0].replace(minute=15),
            "data_cutoff_time": later_snapshot.timestamps[0].replace(minute=15),
            "timestamps": [later_snapshot.timestamps[0].replace(minute=15)],
        }
    )
    second = repo.create_success(solve_intraday_dispatch(later_snapshot))

    assert second.run.id != first.run.id
    assert repo.get_run(first.run.id).proposal == first.proposal


def test_replay_execution_is_append_only_and_idempotent(seeded_session: Session) -> None:
    _persist_base_plan(seeded_session, plan_id="plan_demo_001")
    repo = IntradayOptimizationRepository(seeded_session)
    stored = repo.create_success(solve_intraday_dispatch(_snapshot(prices=[0.1, 1.5])))
    record = IntradayReplayExecutionRecord(
        intraday_run_id=stored.run.id,
        base_plan_id="plan_demo_001",
        ts=stored.run.issue_time,
        command_kw=-100.0,
        start_soc_percent=50.0,
        end_soc_percent=52.375,
        actual_load_kw=1200.0,
        actual_pv_kw=0.0,
        grid_import_kw=1300.0,
        grid_export_kw=0.0,
        status="ON_TRACK",
    )

    first = repo.create_replay_execution(record)
    repeated = repo.create_replay_execution(record)

    assert first == record
    assert repeated == record
    assert repo.list_replay_execution_by_plan("plan_demo_001") == [record]
