from __future__ import annotations

from datetime import date

import pytest

from energy_api.services.execution_replay import (
    execution_record_from_replay_point,
    replay_execution,
    replay_execution_prefix,
)
from energy_core.timegrid import POINTS_PER_DAY, fixed_demo_day_grid
from energy_domain import (
    DemandResponseCommitment,
    DispatchPlan,
    DispatchPoint,
    DrBaselineSource,
    ExecutionCommitments,
    PlanStatus,
    ReasonCode,
    StorageSpec,
)


def _storage_spec() -> StorageSpec:
    return StorageSpec(
        asset_id="asset_storage_001",
        capacity_kwh=4000.0,
        soc_min_percent=10.0,
        soc_max_percent=90.0,
        eta_charge=0.95,
        eta_discharge=0.95,
        max_charge_kw=2000.0,
        max_discharge_kw=2000.0,
        degradation_cost_per_kwh=0.015,
    )


def _plan(storage_kw: float, grid_import_kw: float = 1000.0) -> DispatchPlan:
    points = [
        DispatchPoint(
            plan_id="plan_replay_001",
            asset_id="asset_storage_001",
            ts=ts,
            charge_kw=max(-storage_kw, 0.0),
            discharge_kw=max(storage_kw, 0.0),
            planned_soc_percent=50.0,
            grid_import_kw=grid_import_kw,
            grid_export_kw=0.0,
            reason_codes=[ReasonCode.NO_ACTION_LOW_SPREAD],
        )
        for ts in fixed_demo_day_grid(date(2026, 8, 14))
    ]
    return DispatchPlan(
        id="plan_replay_001",
        run_id="opt_replay_001",
        park_id="park_demo_001",
        plan_date=date(2026, 8, 14),
        version=1,
        status=PlanStatus.PUBLISHED_SIMULATION,
        points=points,
    )


def test_replay_follows_day_ahead_plan_when_no_commitment_requires_correction() -> None:
    result = replay_execution(
        _plan(storage_kw=500.0, grid_import_kw=1000.0),
        storage_spec=_storage_spec(),
        initial_soc_percent=60.0,
        actual_load_kw=[2200.0] * POINTS_PER_DAY,
        actual_pv_kw=[200.0] * POINTS_PER_DAY,
        available_charge_kw=[2000.0] * POINTS_PER_DAY,
        available_discharge_kw=[2000.0] * POINTS_PER_DAY,
        commitments=ExecutionCommitments(terminal_soc_target_percent=60.0),
    )

    assert result.points[0].actual_kw == pytest.approx(500.0)
    assert result.points[0].executed_kw == pytest.approx(500.0)
    assert result.points[0].actual_grid_import_kw == pytest.approx(1500.0)
    assert result.points[0].reason_codes == ["PLAN_FOLLOWED"]
    assert result.points[0].actual_load_kw == pytest.approx(2200.0)
    assert result.points[0].actual_pv_kw == pytest.approx(200.0)
    assert result.points[0].requested_storage_kw == pytest.approx(500.0)
    assert (
        result.points[0].physical_min_kw
        <= result.points[0].executed_kw
        <= result.points[0].physical_max_kw
    )
    assert result.points[0].execution_mode == "NORMAL"

    record = execution_record_from_replay_point(
        plan_id="plan_replay_001",
        point=result.points[0],
    )
    assert record.evidence_source.value == "ACTUAL_EXECUTION_REPLAY"
    assert record.evidence is not None
    assert record.evidence.actual_load_kw == pytest.approx(2200.0)
    assert record.evidence.planned_grid_import_kw == pytest.approx(1000.0)


def test_replay_prefix_does_not_create_future_execution_points() -> None:
    result = replay_execution_prefix(
        _plan(storage_kw=500.0, grid_import_kw=1000.0),
        point_count=4,
        storage_spec=_storage_spec(),
        initial_soc_percent=60.0,
        actual_load_kw=[2200.0] * 4,
        actual_pv_kw=[200.0] * 4,
        available_charge_kw=[2000.0] * POINTS_PER_DAY,
        available_discharge_kw=[2000.0] * POINTS_PER_DAY,
        commitments=ExecutionCommitments(terminal_soc_target_percent=60.0),
    )

    assert len(result.points) == 4
    assert result.points[-1].ts == fixed_demo_day_grid(date(2026, 8, 14))[3]


def test_replay_uses_snapshot_commitments_and_keeps_terminal_soc_within_five_percent() -> None:
    result = replay_execution(
        _plan(storage_kw=0.0, grid_import_kw=2200.0),
        storage_spec=_storage_spec(),
        initial_soc_percent=50.0,
        actual_load_kw=[2200.0] * POINTS_PER_DAY,
        actual_pv_kw=[0.0] * POINTS_PER_DAY,
        available_charge_kw=[1000.0] * POINTS_PER_DAY,
        available_discharge_kw=[1000.0] * POINTS_PER_DAY,
        commitments=ExecutionCommitments(
            terminal_soc_target_percent=50.0,
            terminal_soc_tolerance_percent=5.0,
            demand_response=DemandResponseCommitment(
                start_time="18:00",
                end_time="19:00",
                baseline_grid_import_kw=[2200.0] * POINTS_PER_DAY,
                required_reduction_kw=100.0,
                baseline_source=DrBaselineSource.EXTERNAL,
            ),
        ),
    )

    assert 45.0 <= result.final_soc_percent <= 55.0
    assert any("DR_COMMITMENT_CORRECTION" in point.reason_codes for point in result.points)
