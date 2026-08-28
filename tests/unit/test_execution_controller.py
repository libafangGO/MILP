from __future__ import annotations

import pytest

from energy_api.services.execution_controller import ExecutionPolicy, control_interval
from energy_domain import ExecutionCommitments, StorageSpec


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


def test_controller_starts_from_plan_then_corrects_for_actual_load_pv_deviation() -> None:
    result = control_interval(
        planned_storage_kw=500.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=60.0,
        actual_load_kw=2200.0,
        actual_pv_kw=200.0,
        energy_kwh=2400.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 40,
        remaining_available_discharge_kw=[2000.0] * 40,
        policy=ExecutionPolicy(
            terminal_soc_target_percent=50.0,
        ),
    )

    assert result.planned_kw == pytest.approx(500.0)
    assert result.executed_kw == pytest.approx(500.0)
    assert result.actual_grid_import_kw == pytest.approx(1500.0)
    assert result.actual_grid_export_kw == pytest.approx(0.0)
    assert result.execution_mode == "NORMAL"
    assert result.status == "ON_TRACK"
    assert "PLAN_FOLLOWED" in result.reason_codes


def test_controller_returns_requested_power_and_feasible_bounds() -> None:
    result = control_interval(
        planned_storage_kw=500.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=60.0,
        actual_load_kw=2200.0,
        actual_pv_kw=200.0,
        energy_kwh=2400.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 40,
        remaining_available_discharge_kw=[2000.0] * 40,
        commitments=ExecutionCommitments(terminal_soc_target_percent=50.0),
    )

    assert result.requested_storage_kw == pytest.approx(500.0)
    assert result.physical_min_kw <= result.executed_kw <= result.physical_max_kw
    assert result.terminal_min_kw <= result.executed_kw <= result.terminal_max_kw


def test_controller_projects_intraday_request_and_keeps_day_ahead_deviation() -> None:
    result = control_interval(
        planned_storage_kw=100.0,
        requested_storage_kw=400.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=60.0,
        actual_load_kw=2200.0,
        actual_pv_kw=200.0,
        energy_kwh=2400.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 40,
        remaining_available_discharge_kw=[2000.0] * 40,
        commitments=ExecutionCommitments(terminal_soc_target_percent=50.0),
    )

    assert result.executed_kw == pytest.approx(400.0)
    assert result.plan_storage_deviation_kw == pytest.approx(300.0)
    assert result.request_execution_deviation_kw == pytest.approx(0.0)


def test_controller_ignores_planned_grid_target_and_follows_plan_power() -> None:
    result = control_interval(
        planned_storage_kw=500.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=60.0,
        actual_load_kw=2400.0,
        actual_pv_kw=200.0,
        energy_kwh=2400.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 40,
        remaining_available_discharge_kw=[2000.0] * 40,
        commitments=ExecutionCommitments(
            terminal_soc_target_percent=60.0,
        ),
    )

    assert result.executed_kw == pytest.approx(500.0)
    assert result.actual_grid_import_kw == pytest.approx(1700.0)
    assert "PLANNED_GRID_CORRECTION" not in result.reason_codes


def test_legacy_grid_following_snapshot_is_ignored_and_plan_power_is_followed() -> None:
    commitments = ExecutionCommitments.model_validate(
        {
            "terminal_soc_target_percent": 60.0,
            "track_planned_grid": True,
            "planned_grid_deadband_kw": 0.0,
        }
    )

    result = control_interval(
        planned_storage_kw=500.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=60.0,
        actual_load_kw=2400.0,
        actual_pv_kw=200.0,
        energy_kwh=2400.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 40,
        remaining_available_discharge_kw=[2000.0] * 40,
        commitments=commitments,
    )

    assert not hasattr(commitments, "track_planned_grid")
    assert not hasattr(commitments, "planned_grid_deadband_kw")
    assert result.requested_storage_kw == pytest.approx(500.0)
    assert result.executed_kw == pytest.approx(500.0)
    assert result.actual_grid_import_kw == pytest.approx(1700.0)
    assert result.plan_grid_deviation_kw == pytest.approx(700.0)
    assert "PLANNED_GRID_CORRECTION" not in result.reason_codes


def test_controller_corrects_for_explicit_grid_import_cap() -> None:
    result = control_interval(
        planned_storage_kw=500.0,
        planned_grid_net_kw=1500.0,
        planned_soc_percent=60.0,
        actual_load_kw=2200.0,
        actual_pv_kw=200.0,
        energy_kwh=2400.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 40,
        remaining_available_discharge_kw=[2000.0] * 40,
        policy=ExecutionPolicy(
            grid_import_cap_kw=1000.0,
            terminal_soc_target_percent=50.0,
        ),
    )

    assert result.executed_kw == pytest.approx(1000.0)
    assert result.actual_grid_import_kw == pytest.approx(1000.0)
    assert result.execution_mode == "RECOVERY"
    assert result.status == "ON_TRACK"
    assert "GRID_IMPORT_CAP_CORRECTION" in result.reason_codes


def test_controller_degrades_when_grid_import_cap_is_unreachable() -> None:
    result = control_interval(
        planned_storage_kw=500.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=60.0,
        actual_load_kw=4000.0,
        actual_pv_kw=0.0,
        energy_kwh=2400.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=1000.0,
        remaining_available_charge_kw=[2000.0] * 40,
        remaining_available_discharge_kw=[1000.0] * 40,
        policy=ExecutionPolicy(grid_import_cap_kw=2500.0),
    )

    assert result.executed_kw == pytest.approx(1000.0)
    assert result.actual_grid_import_kw == pytest.approx(3000.0)
    assert result.execution_mode == "DEGRADED"
    assert result.status == "DEGRADED"
    assert result.business_target_deviation_kw == pytest.approx(500.0)
    assert "CORE_TARGET_UNREACHABLE" in result.reason_codes


def test_controller_protects_terminal_soc_reachability() -> None:
    result = control_interval(
        planned_storage_kw=1000.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=50.0,
        actual_load_kw=1600.0,
        actual_pv_kw=0.0,
        energy_kwh=2000.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[0.0] * 4,
        remaining_available_discharge_kw=[2000.0] * 4,
        policy=ExecutionPolicy(
            terminal_soc_target_percent=50.0,
        ),
    )

    assert result.executed_kw == pytest.approx(760.0)
    assert result.execution_mode == "RECOVERY"
    assert "TERMINAL_SOC_GUARD" in result.reason_codes


def test_controller_requires_discharge_when_terminal_soc_would_end_above_upper_tolerance() -> None:
    storage = _storage_spec()
    result = control_interval(
        planned_storage_kw=-400.0,
        planned_grid_net_kw=1200.0,
        planned_soc_percent=88.0,
        actual_load_kw=800.0,
        actual_pv_kw=0.0,
        energy_kwh=storage.energy_at(88.0),
        storage_spec=storage,
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[0.0] * 4,
        remaining_available_discharge_kw=[1000.0] * 4,
        commitments=ExecutionCommitments(
            terminal_soc_target_percent=50.0,
            terminal_soc_tolerance_percent=5.0,
        ),
    )

    assert result.executed_kw > 0.0
    assert "TERMINAL_SOC_GUARD" in result.reason_codes


def test_degraded_result_minimizes_commitment_gap_before_terminal_soc_gap() -> None:
    storage = _storage_spec()
    result = control_interval(
        planned_storage_kw=0.0,
        planned_grid_net_kw=4000.0,
        planned_soc_percent=50.0,
        actual_load_kw=4000.0,
        actual_pv_kw=0.0,
        energy_kwh=storage.energy_at(50.0),
        storage_spec=storage,
        available_charge_kw=0.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[0.0] * 4,
        remaining_available_discharge_kw=[0.0] * 4,
        commitments=ExecutionCommitments(
            grid_import_cap_kw=2500.0,
            terminal_soc_target_percent=50.0,
            terminal_soc_tolerance_percent=5.0,
        ),
    )

    assert result.status == "DEGRADED"
    assert result.commitment_deviation_kw == pytest.approx(0.0)
    assert result.terminal_soc_deviation_percent > 0.0
    assert "COMMITMENT_TERMINAL_SOC_CONFLICT" in result.reason_codes
