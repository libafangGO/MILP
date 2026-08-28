from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from energy_core.timegrid import day_grid, fixed_demo_day_grid
from energy_domain import (
    ExecutionCommitments,
    GridConnection,
    IntradayOptimizationParameters,
    IntradaySnapshotContent,
    OptimizationParameters,
    StorageOperatingState,
    StorageSpec,
)


def _storage() -> StorageSpec:
    return StorageSpec(
        asset_id="asset_storage_001",
        capacity_kwh=4000.0,
        soc_min_percent=10.0,
        soc_max_percent=90.0,
        eta_charge=0.95,
        eta_discharge=0.95,
        max_charge_kw=2000.0,
        max_discharge_kw=2000.0,
        degradation_cost_per_kwh=0.15,
    )


def _snapshot(*, start_index: int, actual_data_end_index: int | None = None) -> IntradaySnapshotContent:
    grid = day_grid(date(2026, 8, 5))
    timestamps = grid[start_index:]
    count = len(timestamps)
    return IntradaySnapshotContent(
        base_plan_id="plan_20260805_001",
        base_snapshot_checksum="checksum",
        issue_time=timestamps[0],
        data_cutoff_time=timestamps[0],
        actual_data_end_time=(
            grid[actual_data_end_index] if actual_data_end_index is not None else None
        ),
        timestamps=timestamps,
        load_forecast_run_id="fc_load_intraday_001",
        pv_forecast_run_id="fc_pv_intraday_001",
        forecast_load_kw=[1500.0] * count,
        forecast_pv_kw=[0.0] * count,
        tariff_price_yuan_per_kwh=[0.8] * count,
        day_ahead_storage_power_kw=[0.0] * count,
        day_ahead_soc_percent=[50.0] * count,
        current_soc_percent=50.0,
        previous_storage_state=StorageOperatingState.IDLE,
        available_charge_kw=[2000.0] * count,
        available_discharge_kw=[2000.0] * count,
        realized_grid_import_peak_kw=1500.0,
        remaining_dr_energy_kwh=0.0,
        storage_spec=_storage(),
        grid_connection=GridConnection(
            id="grid_demo_001",
            park_id="park_demo_001",
            capacity_kw=6000.0,
            export_limit_kw=500.0,
        ),
        parameters=IntradayOptimizationParameters(),
        day_ahead_parameters=OptimizationParameters(),
        execution_commitments=ExecutionCommitments(
            terminal_soc_target_percent=50.0,
            terminal_soc_tolerance_percent=5.0,
        ),
    )


def test_intraday_snapshot_accepts_remaining_day_horizon() -> None:
    snapshot = _snapshot(start_index=48, actual_data_end_index=47)

    assert len(snapshot.timestamps) == 48
    assert snapshot.timestamps[0] == snapshot.issue_time
    assert snapshot.data_cutoff_time == snapshot.issue_time


def test_intraday_snapshot_accepts_fixed_demo_remaining_horizon_on_summer_day() -> None:
    """固定 UTC+01:00 演示网格在柏林夏令时下不能误判为跨日。"""
    grid = fixed_demo_day_grid(date(2026, 8, 27))
    timestamps = grid[40:]
    count = len(timestamps)

    snapshot = IntradaySnapshotContent(
        base_plan_id="plan_20260827_001",
        base_snapshot_checksum="checksum",
        issue_time=timestamps[0],
        data_cutoff_time=timestamps[0],
        timestamps=timestamps,
        load_forecast_run_id="fc_load_intraday_001",
        pv_forecast_run_id="fc_pv_intraday_001",
        forecast_load_kw=[1500.0] * count,
        forecast_pv_kw=[0.0] * count,
        tariff_price_yuan_per_kwh=[0.8] * count,
        day_ahead_storage_power_kw=[0.0] * count,
        day_ahead_soc_percent=[50.0] * count,
        current_soc_percent=50.0,
        previous_storage_state=StorageOperatingState.IDLE,
        available_charge_kw=[2000.0] * count,
        available_discharge_kw=[2000.0] * count,
        realized_grid_import_peak_kw=1500.0,
        remaining_dr_energy_kwh=0.0,
        storage_spec=_storage(),
        grid_connection=GridConnection(
            id="grid_demo_001",
            park_id="park_demo_001",
            capacity_kw=6000.0,
            export_limit_kw=500.0,
        ),
        parameters=IntradayOptimizationParameters(),
        day_ahead_parameters=OptimizationParameters(),
        execution_commitments=ExecutionCommitments(
            terminal_soc_target_percent=50.0,
            terminal_soc_tolerance_percent=5.0,
        ),
    )

    assert snapshot.timestamps == timestamps


def test_intraday_snapshot_rejects_actual_at_or_after_cutoff() -> None:
    with pytest.raises(ValidationError, match="actual_data_end_time"):
        _snapshot(start_index=48, actual_data_end_index=48)
