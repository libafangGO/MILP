from __future__ import annotations

from datetime import date

import pytest

from energy_core.timegrid import day_grid
from energy_domain import (
    ExecutionCommitments,
    GridConnection,
    IntradayOptimizationParameters,
    IntradaySnapshotContent,
    ObjectiveProfile,
    OptimizationParameters,
    StorageOperatingState,
    StorageSpec,
)
from energy_optimizer.intraday import solve_intraday_dispatch
from energy_optimizer.intraday_validator import validate_intraday_proposal


def _snapshot(
    *,
    prices: list[float],
    current_soc_percent: float = 50.0,
    previous_state: StorageOperatingState = StorageOperatingState.IDLE,
    intraday_reserve_ratio: float = 0.0,
    min_charge_kw: float = 0.0,
    terminal_target_soc_percent: float = 50.0,
) -> IntradaySnapshotContent:
    timestamps = day_grid(date(2026, 8, 5))[: len(prices)]
    return IntradaySnapshotContent(
        base_plan_id="plan_demo_001",
        base_snapshot_checksum="checksum",
        issue_time=timestamps[0],
        data_cutoff_time=timestamps[0],
        timestamps=timestamps,
        load_forecast_run_id="fc_load",
        pv_forecast_run_id="fc_pv",
        forecast_load_kw=[100.0] * len(timestamps),
        forecast_pv_kw=[0.0] * len(timestamps),
        tariff_price_yuan_per_kwh=prices,
        day_ahead_storage_power_kw=[0.0] * len(timestamps),
        day_ahead_soc_percent=[50.0] * len(timestamps),
        current_soc_percent=current_soc_percent,
        previous_storage_state=previous_state,
        available_charge_kw=[100.0] * len(timestamps),
        available_discharge_kw=[100.0] * len(timestamps),
        realized_grid_import_peak_kw=0.0,
        remaining_dr_energy_kwh=0.0,
        storage_spec=StorageSpec(
            asset_id="asset_storage_001",
            capacity_kwh=100.0,
            soc_min_percent=10.0,
            soc_max_percent=90.0,
            eta_charge=0.95,
            eta_discharge=0.95,
            max_charge_kw=100.0,
            max_discharge_kw=100.0,
            degradation_cost_per_kwh=0.0,
        ),
        grid_connection=GridConnection(
            id="grid_demo_001",
            park_id="park_demo_001",
            capacity_kw=500.0,
            export_limit_kw=100.0,
        ),
        parameters=IntradayOptimizationParameters(
            intraday_reserve_ratio=intraday_reserve_ratio,
            solver_time_limit_seconds=10.0,
        ),
        day_ahead_parameters=OptimizationParameters(
            objective_profile=ObjectiveProfile.STAGE_1_ARBITRAGE,
            terminal_soc_tolerance_percent=0.0,
            min_charge_kw=min_charge_kw,
            storage_switch_cost_yuan_per_transition=0.0,
        ),
        execution_commitments=ExecutionCommitments(
            terminal_soc_target_percent=terminal_target_soc_percent,
            terminal_soc_tolerance_percent=0.0,
        ),
    )


def test_previous_charge_does_not_create_repeated_charge_start() -> None:
    result = solve_intraday_dispatch(
        _snapshot(
            prices=[0.1, 1.5],
            previous_state=StorageOperatingState.CHARGE,
        )
    )

    assert result.charge_start_count == 0
    assert result.discharge_start_count == 1
    validate_intraday_proposal(result.snapshot, result.proposal)


def test_intraday_reserve_ratio_does_not_inherit_day_ahead_reserve() -> None:
    result = solve_intraday_dispatch(
        _snapshot(prices=[0.1, 1.5], intraday_reserve_ratio=0.0)
    )

    assert result.proposal.points[0].charge_kw == pytest.approx(100.0)


def test_terminal_target_uses_day_commitment_not_current_soc() -> None:
    result = solve_intraday_dispatch(
        _snapshot(
            prices=[1.5, 1.4],
            current_soc_percent=70.0,
            terminal_target_soc_percent=50.0,
        )
    )

    assert result.proposal.points[-1].planned_soc_percent == pytest.approx(50.0)


def test_minimum_dispatch_power_allows_idle_when_no_cycle_is_economic() -> None:
    result = solve_intraday_dispatch(
        _snapshot(prices=[0.6, 0.6], min_charge_kw=80.0)
    )

    assert all(point.storage_power_kw == pytest.approx(0.0) for point in result.proposal.points)
