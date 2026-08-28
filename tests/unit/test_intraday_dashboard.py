from __future__ import annotations

from datetime import date

from energy_api.modules.dashboard.router import (
    _intraday_proposal_curves,
    _overlay_replay_execution,
)
from energy_api.repositories.intraday_repository import (
    IntradayReplayExecutionRecord,
    StoredIntradayOptimization,
)
from energy_core.timegrid import day_grid, fixed_demo_day_grid
from energy_domain import (
    IntradayDispatchProposal,
    IntradayDispatchProposalPoint,
    IntradayOptimizationRun,
    SolveStatus,
)


def test_intraday_proposal_curves_align_power_soc_and_grid_in_summer() -> None:
    plan_day = date(2026, 8, 27)
    fixed_grid = fixed_demo_day_grid(plan_day)
    start_index = 17
    issue_time = fixed_grid[start_index]
    proposal = IntradayDispatchProposal(
        run_id="intraday_001",
        points=[
            IntradayDispatchProposalPoint(
                run_id="intraday_001",
                asset_id="asset_storage_001",
                ts=timestamp,
                charge_kw=100.0,
                discharge_kw=0.0,
                planned_soc_percent=50.0,
                grid_import_kw=1000.0,
                grid_export_kw=0.0,
            )
            for timestamp in fixed_grid[start_index:]
        ],
    )
    stored = StoredIntradayOptimization(
        run=IntradayOptimizationRun(
            id="intraday_001",
            park_id="park_demo_001",
            plan_date=plan_day,
            issue_time=issue_time,
            data_cutoff_time=issue_time,
            status=SolveStatus.OPTIMAL,
            created_at=issue_time,
        ),
        proposal=proposal,
        snapshot_payload=None,
    )

    curves = _intraday_proposal_curves(stored, initial_soc_percent=47.0)

    assert curves.power_kw[start_index] == -100.0
    assert curves.power_kw[-1] == -100.0
    assert curves.grid_power_kw[start_index] == 1000.0
    assert curves.soc_percent[start_index] == 47.0
    assert curves.soc_percent[start_index + 1] == 50.0
    assert curves.sources[start_index] == "INTRADAY_MILP"


def test_replay_execution_overlays_history_by_fixed_demo_slot() -> None:
    plan_day = date(2026, 8, 27)
    fixed_grid = fixed_demo_day_grid(plan_day)
    display_grid = day_grid(plan_day)
    record = IntradayReplayExecutionRecord(
        intraday_run_id="intraday_001",
        base_plan_id="plan_001",
        ts=fixed_grid[17],
        command_kw=-900.0,
        start_soc_percent=50.0,
        end_soc_percent=55.34375,
        actual_load_kw=1200.0,
        actual_pv_kw=300.0,
        grid_import_kw=1800.0,
        grid_export_kw=0.0,
        status="ON_TRACK",
    )

    actual = _overlay_replay_execution(display_grid, {}, [record])

    point = actual[display_grid[17]]
    assert point.storage_power_kw == -900.0
    assert point.soc_percent == 55.34375
    assert point.load_kw == 1200.0
    assert point.pv_kw == 300.0
    assert point.grid_import_kw == 1800.0
