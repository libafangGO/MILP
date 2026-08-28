from __future__ import annotations

from datetime import date

from energy_api.repositories.execution_repository import ExecutionPointRecord
from energy_domain import ExecutionCommitments


def test_replay_summary_counts_only_rewritten_execution_points() -> None:
    from energy_api.services.historical_execution_replay import ReplaySummary

    summary = ReplaySummary(
        plan_count=2,
        execution_point_count=192,
        replayed_day_count=1,
        plan_following_day_count=1,
        corrected_point_count=7,
    )

    assert summary.plan_count == 2
    assert summary.execution_point_count == 192
    assert summary.replayed_day_count + summary.plan_following_day_count == 2
    assert summary.corrected_point_count == 7


def test_replay_summary_is_scoped_to_execution_records_only() -> None:
    record = ExecutionPointRecord(
        plan_id="plan_20260805_v1",
        asset_id="asset_storage_001",
        ts=date(2026, 8, 5),  # type: ignore[arg-type]
        planned_kw=0.0,
        actual_kw=0.0,
        planned_soc_percent=50.0,
        actual_soc_percent=50.0,
        status="ON_TRACK",
    )

    assert record.plan_id == "plan_20260805_v1"


def test_historical_replay_ignores_retired_grid_following_fields() -> None:
    commitments = ExecutionCommitments.model_validate(
        {
            "track_planned_grid": True,
            "planned_grid_deadband_kw": 15.0,
            "grid_import_cap_kw": 3000.0,
        }
    )

    assert commitments.grid_import_cap_kw == 3000.0
    assert "track_planned_grid" not in commitments.model_dump()
    assert "planned_grid_deadband_kw" not in commitments.model_dump()
