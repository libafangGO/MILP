"""S1-06 优化引擎黄金样例与边界测试。"""

from __future__ import annotations

from datetime import date
from itertools import pairwise

import pyomo.environ as pyo
import pytest

from energy_core.errors import InfeasibleError
from energy_core.timegrid import DELTA_T_HOURS, POINTS_PER_DAY, day_grid
from energy_domain import (
    GridConnection,
    ObjectiveProfile,
    OptimizationParameters,
    ReasonCode,
    SnapshotContent,
    StorageSpec,
)
from energy_optimizer import solve_dispatch
from energy_optimizer.benefit import calculate_dispatch_benefit
from energy_optimizer.horizon_model import _build_horizon_model
from energy_optimizer.model import (
    _build_model,
    _clean,
    _extract_storage_start_counts,
    _marginal_benefit,
    _to_horizon_input,
)
from energy_optimizer.validator import DispatchValidationError, validate_dispatch_plan

DEMO_DAY = date(2026, 8, 5)


def test_solver_micro_negative_residual_is_cleaned_but_real_negative_is_not() -> None:
    assert _clean(-2.3e-7) == 0.0
    assert _clean(-1.0e-4) == pytest.approx(-1.0e-4)


def make_snapshot(
    *,
    prices: list[float] | None = None,
    load_kw: float = 500.0,
    pv_kw: float = 0.0,
    capacity_kwh: float = 100.0,
    max_charge_kw: float = 100.0,
    max_discharge_kw: float = 100.0,
    degradation_cost_per_kwh: float = 0.0,
    initial_soc_percent: float = 50.0,
    terminal_tolerance_percent: float = 0.0,
    objective_profile: ObjectiveProfile = ObjectiveProfile.STAGE_1_ARBITRAGE,
    grid_import_cap_kw: float | None = None,
    demand_price_yuan_per_kw_day: float | None = None,
    dr_start_time: str | None = None,
    dr_end_time: str | None = None,
    dr_max_kw: float | None = None,
    dr_energy_kwh: float | None = None,
    dr_execution_cost_yuan_per_kwh: float | None = None,
    storage_switch_cost_yuan_per_transition: float = 0.0,
    dispatch_reserve_ratio: float = 0.0,
    min_charge_kw: float = 0.0,
    min_discharge_kw: float = 0.0,
    charge_start_cost_yuan_per_start: float | None = None,
    discharge_start_cost_yuan_per_start: float | None = None,
    available_charge_kw: list[float] | None = None,
    available_discharge_kw: list[float] | None = None,
) -> SnapshotContent:
    grid = day_grid(DEMO_DAY)
    return SnapshotContent(
        park_id="park_demo_001",
        plan_date=DEMO_DAY,
        timestamps=grid,
        forecast_load_kw=[load_kw] * POINTS_PER_DAY,
        forecast_pv_kw=[pv_kw] * POINTS_PER_DAY,
        tariff_price_yuan_per_kwh=prices or [0.6] * POINTS_PER_DAY,
        export_price_yuan_per_kwh=0.2,
        storage_spec=StorageSpec(
            asset_id="asset_storage_001",
            capacity_kwh=capacity_kwh,
            soc_min_percent=10.0,
            soc_max_percent=90.0,
            eta_charge=0.95,
            eta_discharge=0.95,
            max_charge_kw=max_charge_kw,
            max_discharge_kw=max_discharge_kw,
            degradation_cost_per_kwh=degradation_cost_per_kwh,
        ),
        grid_connection=GridConnection(
            id="grid_demo_001",
            park_id="park_demo_001",
            capacity_kw=2000.0,
            export_limit_kw=500.0,
        ),
        initial_soc_percent=initial_soc_percent,
        available_charge_kw=available_charge_kw or [max_charge_kw] * POINTS_PER_DAY,
        available_discharge_kw=available_discharge_kw or [max_discharge_kw] * POINTS_PER_DAY,
        parameters=OptimizationParameters(
            objective_profile=objective_profile,
            terminal_soc_tolerance_percent=terminal_tolerance_percent,
            solver_time_limit_seconds=10.0,
            mip_gap=0.0,
            grid_import_cap_kw=grid_import_cap_kw,
            demand_price_yuan_per_kw_day=demand_price_yuan_per_kw_day,
            dr_start_time=dr_start_time,
            dr_end_time=dr_end_time,
            dr_max_kw=dr_max_kw,
            dr_energy_kwh=dr_energy_kwh,
            dr_execution_cost_yuan_per_kwh=dr_execution_cost_yuan_per_kwh,
            storage_switch_cost_yuan_per_transition=storage_switch_cost_yuan_per_transition,
            dispatch_reserve_ratio=dispatch_reserve_ratio,
            min_charge_kw=min_charge_kw,
            min_discharge_kw=min_discharge_kw,
            charge_start_cost_yuan_per_start=charge_start_cost_yuan_per_start,
            discharge_start_cost_yuan_per_start=discharge_start_cost_yuan_per_start,
        ),
    )


def test_golden_two_slot_arbitrage_is_hand_calculable() -> None:
    prices = [0.2, 1.5] + [1.49] * (POINTS_PER_DAY - 2)
    snapshot = make_snapshot(prices=prices)

    result = solve_dispatch(snapshot)

    assert result.run.status == "OPTIMAL"
    assert result.plan.points[0].charge_kw == pytest.approx(100.0, abs=1e-6)
    assert result.plan.points[0].discharge_kw == pytest.approx(0.0, abs=1e-6)
    assert result.plan.points[1].charge_kw == pytest.approx(0.0, abs=1e-6)
    assert result.plan.points[1].discharge_kw == pytest.approx(90.25, abs=1e-6)
    assert result.plan.points[-1].planned_soc_percent == pytest.approx(50.0, abs=1e-6)
    assert ReasonCode.LOW_PRICE_CHARGE in result.plan.points[0].reason_codes
    assert ReasonCode.HIGH_PRICE_DISCHARGE in result.plan.points[1].reason_codes
    assert result.benefit.net_benefit_yuan > 0
    validate_dispatch_plan(snapshot, result.plan)


def test_horizon_core_preserves_day_ahead_solution() -> None:
    prices = [0.2, 1.5] + [1.49] * (POINTS_PER_DAY - 2)
    snapshot = make_snapshot(prices=prices)
    expected = solve_dispatch(snapshot)
    model = _build_horizon_model(_to_horizon_input(snapshot))

    results = pyo.SolverFactory("highs").solve(model)

    assert str(results.solver.termination_condition).lower() == "optimal"
    assert [pyo.value(model.charge_kw[index]) for index in model.t] == pytest.approx(
        [point.charge_kw for point in expected.plan.points]
    )
    assert [pyo.value(model.discharge_kw[index]) for index in model.t] == pytest.approx(
        [point.discharge_kw for point in expected.plan.points]
    )
    assert [pyo.value(model.energy_kwh[index]) for index in model.t] == pytest.approx(
        [
            snapshot.storage_spec.energy_at(point.planned_soc_percent)
            for point in expected.plan.points
        ]
    )


def test_flat_price_does_not_create_cycle() -> None:
    snapshot = make_snapshot(prices=[0.6] * POINTS_PER_DAY)

    result = solve_dispatch(snapshot)

    total_throughput_kw = sum(point.charge_kw + point.discharge_kw for point in result.plan.points)
    assert total_throughput_kw == pytest.approx(0.0)
    assert all(
        point.reason_codes == [ReasonCode.NO_ACTION_LOW_SPREAD] for point in result.plan.points
    )
    assert result.benefit.net_benefit_yuan == pytest.approx(0.0)


def test_terminal_soc_is_within_configured_tolerance() -> None:
    prices = [0.2] * 32 + [1.2] * 32 + [0.6] * 32
    snapshot = make_snapshot(prices=prices, terminal_tolerance_percent=1.0)

    result = solve_dispatch(snapshot)

    final_energy_kwh = snapshot.storage_spec.energy_at(result.plan.points[-1].planned_soc_percent)
    initial_energy_kwh = snapshot.storage_spec.energy_at(snapshot.initial_soc_percent)
    assert abs(final_energy_kwh - initial_energy_kwh) <= snapshot.storage_spec.capacity_kwh * 0.01
    validate_dispatch_plan(snapshot, result.plan)


@pytest.mark.parametrize(("max_charge_kw", "max_discharge_kw"), [(0.0, 100.0), (100.0, 0.0)])
def test_zero_power_returns_standby_plan(max_charge_kw: float, max_discharge_kw: float) -> None:
    prices = [0.2] * 32 + [1.2] * 32 + [0.6] * 32
    snapshot = make_snapshot(
        prices=prices,
        max_charge_kw=max_charge_kw,
        max_discharge_kw=max_discharge_kw,
    )

    result = solve_dispatch(snapshot)

    assert result.run.status == "OPTIMAL"
    assert all(point.charge_kw == 0.0 for point in result.plan.points)
    assert all(point.discharge_kw == 0.0 for point in result.plan.points)
    validate_dispatch_plan(snapshot, result.plan)


def test_high_degradation_cost_blocks_low_spread_cycle() -> None:
    prices = [0.5] * 32 + [0.7] * 32 + [0.5] * 32
    snapshot = make_snapshot(prices=prices, degradation_cost_per_kwh=1.0)

    result = solve_dispatch(snapshot)

    total_throughput_kw = sum(point.charge_kw + point.discharge_kw for point in result.plan.points)
    assert total_throughput_kw == pytest.approx(0.0)
    assert result.benefit.net_benefit_yuan == pytest.approx(0.0)


def test_legacy_start_cost_reduces_adjacent_charge_discharge_flips() -> None:
    prices = [0.2, 1.0] * (POINTS_PER_DAY // 2)
    without_penalty = solve_dispatch(
        make_snapshot(
            prices=prices,
            capacity_kwh=1000.0,
            max_charge_kw=100.0,
            max_discharge_kw=100.0,
        )
    )
    with_penalty = solve_dispatch(
        make_snapshot(
            prices=prices,
            capacity_kwh=1000.0,
            max_charge_kw=100.0,
            max_discharge_kw=100.0,
            storage_switch_cost_yuan_per_transition=100.0,
        )
    )

    without_flips = _adjacent_charge_discharge_flips(without_penalty.plan.points)
    with_flips = _adjacent_charge_discharge_flips(with_penalty.plan.points)
    assert without_flips > 10
    assert with_flips <= 2
    assert with_flips < without_flips


def test_dispatch_reserve_reduces_day_ahead_charge_limit() -> None:
    result = solve_dispatch(
        make_snapshot(
            prices=[0.1, 1.5] + [1.49] * (POINTS_PER_DAY - 2),
            dispatch_reserve_ratio=0.2,
        )
    )

    assert result.plan.points[0].charge_kw == pytest.approx(80.0, abs=1e-6)


def test_available_power_remains_tighter_than_reserved_rating() -> None:
    result = solve_dispatch(
        make_snapshot(
            prices=[0.1, 1.5] + [1.49] * (POINTS_PER_DAY - 2),
            dispatch_reserve_ratio=0.2,
            available_charge_kw=[50.0] + [100.0] * (POINTS_PER_DAY - 1),
        )
    )

    assert result.plan.points[0].charge_kw == pytest.approx(50.0, abs=1e-6)


def test_available_power_below_minimum_charge_forces_idle() -> None:
    result = solve_dispatch(
        make_snapshot(
            prices=[0.1, 1.5] + [1.49] * (POINTS_PER_DAY - 2),
            min_charge_kw=20.0,
            available_charge_kw=[10.0] + [100.0] * (POINTS_PER_DAY - 1),
        )
    )

    assert result.plan.points[0].charge_kw == pytest.approx(0.0)


def test_hard_import_cap_is_infeasible_when_available_discharge_is_below_minimum() -> None:
    snapshot = make_snapshot(
        load_kw=500.0,
        objective_profile=ObjectiveProfile.DEMAND_CAPACITY_CONTROL,
        grid_import_cap_kw=400.0,
        min_discharge_kw=20.0,
        available_discharge_kw=[10.0] * POINTS_PER_DAY,
    )

    with pytest.raises(InfeasibleError):
        solve_dispatch(snapshot)


def test_storage_state_transitions_create_exact_directional_starts() -> None:
    model = _build_model(make_snapshot())
    states = [
        (0, 0, 1),
        (1, 0, 0),
        (0, 0, 1),
        (0, 1, 0),
        (0, 0, 1),
        (1, 0, 0),
        (0, 1, 0),
        (1, 0, 0),
    ]
    expected_charge_starts = [0, 1, 0, 0, 0, 1, 0, 1]
    expected_discharge_starts = [0, 0, 0, 1, 0, 0, 1, 0]
    for index in model.t:
        charge_on, discharge_on, idle_on = states[index] if index < len(states) else (0, 0, 1)
        model.charge_on[index].fix(charge_on)
        model.discharge_on[index].fix(discharge_on)
        model.idle_on[index].fix(idle_on)

    pyo.SolverFactory("highs").solve(model)

    charge_starts = [round(pyo.value(model.charge_start[index])) for index in range(len(states))]
    discharge_starts = [
        round(pyo.value(model.discharge_start[index])) for index in range(len(states))
    ]
    assert charge_starts == expected_charge_starts
    assert discharge_starts == expected_discharge_starts
    assert _extract_storage_start_counts(model) == (3, 2)


@pytest.mark.parametrize(
    ("initial_state", "expected_counts"),
    [((1, 0, 0), (1, 0)), ((0, 1, 0), (0, 1))],
)
def test_initial_storage_state_starts_from_idle(
    initial_state: tuple[int, int, int], expected_counts: tuple[int, int]
) -> None:
    model = _build_model(make_snapshot())
    for index in model.t:
        charge_on, discharge_on, idle_on = initial_state if index == 0 else (0, 0, 1)
        model.charge_on[index].fix(charge_on)
        model.discharge_on[index].fix(discharge_on)
        model.idle_on[index].fix(idle_on)

    pyo.SolverFactory("highs").solve(model)

    assert _extract_storage_start_counts(model) == expected_counts


def test_96_point_clear_arbitrage_solves_under_10_seconds() -> None:
    prices = [0.25] * 32 + [1.4] * 32 + [0.65] * 32
    snapshot = make_snapshot(prices=prices, capacity_kwh=4000.0, max_charge_kw=2000.0)

    result = solve_dispatch(snapshot)

    assert result.run.solve_seconds < 10.0
    assert result.benefit.net_benefit_yuan > 0
    assert any(point.charge_kw > 0 for point in result.plan.points[:32])
    assert any(point.discharge_kw > 0 for point in result.plan.points[32:64])
    validate_dispatch_plan(snapshot, result.plan)


def _adjacent_charge_discharge_flips(points: list[object]) -> int:
    modes = [
        1 if point.discharge_kw > 1e-6 else -1 if point.charge_kw > 1e-6 else 0
        for point in points
    ]
    return sum(
        1
        for previous, current in pairwise(modes)
        if previous * current == -1
    )


def test_benefit_reconciliation_matches_contract() -> None:
    prices = [0.2, 1.5] + [0.6] * (POINTS_PER_DAY - 2)
    snapshot = make_snapshot(prices=prices)
    result = solve_dispatch(snapshot)

    benefit = calculate_dispatch_benefit(
        snapshot,
        result.plan,
        charge_start_count=result.benefit.charge_start_count,
        discharge_start_count=result.benefit.discharge_start_count,
    )

    assert benefit.gross_benefit_yuan == pytest.approx(
        benefit.baseline_cost_yuan - benefit.optimized_cost_yuan
    )
    assert benefit.net_benefit_yuan == pytest.approx(
        benefit.gross_benefit_yuan
        - benefit.degradation_cost_yuan
        - benefit.storage_start_cost_yuan
    )


def test_benefit_deducts_real_start_cost_from_net_benefit() -> None:
    result = solve_dispatch(
        make_snapshot(
            prices=[0.2, 1.5] + [1.49] * (POINTS_PER_DAY - 2),
            storage_switch_cost_yuan_per_transition=0.0,
            charge_start_cost_yuan_per_start=3.0,
            discharge_start_cost_yuan_per_start=5.0,
        )
    )

    assert result.benefit.storage_start_cost_yuan == pytest.approx(
        result.benefit.charge_start_count * 3.0 + result.benefit.discharge_start_count * 5.0
    )
    assert result.benefit.net_benefit_yuan == pytest.approx(
        result.benefit.gross_benefit_yuan
        - result.benefit.degradation_cost_yuan
        - result.benefit.storage_start_cost_yuan
    )


def test_marginal_benefit_deducts_start_cost_at_starting_point() -> None:
    snapshot = make_snapshot(
        prices=[0.2] * POINTS_PER_DAY,
        charge_start_cost_yuan_per_start=3.0,
        discharge_start_cost_yuan_per_start=5.0,
    )

    marginal_benefit = _marginal_benefit(
        snapshot,
        index=0,
        charge_kw=100.0,
        discharge_kw=0.0,
        grid_import_kw=600.0,
        grid_export_kw=0.0,
        dr_kw=0.0,
        charge_start=True,
        discharge_start=False,
    )

    assert marginal_benefit == pytest.approx(-8.0)


def test_validator_rejects_broken_power_balance() -> None:
    snapshot = make_snapshot(prices=[0.2, 1.5] + [0.6] * (POINTS_PER_DAY - 2))
    result = solve_dispatch(snapshot)
    broken = result.plan.model_copy(deep=True)
    broken.points[0].grid_import_kw += 1.0

    with pytest.raises(DispatchValidationError, match="功率平衡"):
        validate_dispatch_plan(snapshot, broken)


def test_validator_rejects_broken_soc_evolution() -> None:
    snapshot = make_snapshot(prices=[0.2, 1.5] + [0.6] * (POINTS_PER_DAY - 2))
    result = solve_dispatch(snapshot)
    broken = result.plan.model_copy(deep=True)
    broken.points[0].planned_soc_percent += 1.0

    with pytest.raises(DispatchValidationError, match="SOC 演化"):
        validate_dispatch_plan(snapshot, broken)


def test_validator_rejects_export_limit_violation() -> None:
    snapshot = make_snapshot(load_kw=400.0, pv_kw=800.0)
    result = solve_dispatch(snapshot)
    broken = result.plan.model_copy(deep=True)
    broken.points[0].grid_export_kw = snapshot.grid_connection.export_limit_kw + 1.0

    with pytest.raises(DispatchValidationError, match="上网功率"):
        validate_dispatch_plan(snapshot, broken)


def test_validator_rejects_dispatch_reserve_power_violation() -> None:
    snapshot = make_snapshot(
        prices=[0.1, 1.5] + [1.49] * (POINTS_PER_DAY - 2),
        dispatch_reserve_ratio=0.2,
    )
    broken = solve_dispatch(snapshot).plan.model_copy(deep=True)
    broken.points[0].charge_kw = 80.1

    with pytest.raises(DispatchValidationError, match="日前充电功率上限"):
        validate_dispatch_plan(snapshot, broken)


def test_validator_rejects_simultaneous_charge_and_discharge() -> None:
    snapshot = make_snapshot(prices=[0.1, 1.5] + [1.49] * (POINTS_PER_DAY - 2))
    broken = solve_dispatch(snapshot).plan.model_copy(deep=True)
    broken.points[0].discharge_kw = 1.0

    with pytest.raises(DispatchValidationError, match="违反充放互斥"):
        validate_dispatch_plan(snapshot, broken)


def test_validator_rejects_charge_below_minimum_dispatch_power() -> None:
    snapshot = make_snapshot(
        prices=[0.1, 1.5] + [1.49] * (POINTS_PER_DAY - 2), min_charge_kw=20.0
    )
    broken = solve_dispatch(snapshot).plan.model_copy(deep=True)
    broken.points[0].charge_kw = 10.0

    with pytest.raises(DispatchValidationError, match="低于最小充电功率"):
        validate_dispatch_plan(snapshot, broken)


def test_validator_rejects_discharge_below_minimum_dispatch_power() -> None:
    snapshot = make_snapshot(
        prices=[0.1, 1.5] + [1.49] * (POINTS_PER_DAY - 2), min_discharge_kw=20.0
    )
    broken = solve_dispatch(snapshot).plan.model_copy(deep=True)
    broken.points[1].discharge_kw = 10.0

    with pytest.raises(DispatchValidationError, match="低于最小放电功率"):
        validate_dispatch_plan(snapshot, broken)


def test_soc_evolution_formula_uses_efficiency_on_both_sides() -> None:
    snapshot = make_snapshot(prices=[0.2, 1.5] + [0.6] * (POINTS_PER_DAY - 2))
    result = solve_dispatch(snapshot)
    first = result.plan.points[0]
    second = result.plan.points[1]

    initial_energy_kwh = snapshot.storage_spec.energy_at(snapshot.initial_soc_percent)
    after_charge_kwh = (
        initial_energy_kwh + snapshot.storage_spec.eta_charge * first.charge_kw * DELTA_T_HOURS
    )
    after_discharge_kwh = (
        after_charge_kwh - second.discharge_kw * DELTA_T_HOURS / snapshot.storage_spec.eta_discharge
    )

    assert first.planned_soc_percent == pytest.approx(
        snapshot.storage_spec.soc_at(after_charge_kwh)
    )
    assert second.planned_soc_percent == pytest.approx(
        snapshot.storage_spec.soc_at(after_discharge_kwh)
    )


def test_demand_capacity_strategy_respects_grid_import_cap() -> None:
    prices = [0.2] * 32 + [1.2] * 32 + [0.6] * 32
    snapshot = make_snapshot(
        prices=prices,
        load_kw=900.0,
        objective_profile=ObjectiveProfile.DEMAND_CAPACITY_CONTROL,
        grid_import_cap_kw=950.0,
        terminal_tolerance_percent=1.0,
    )

    result = solve_dispatch(snapshot)

    assert max(point.grid_import_kw for point in result.plan.points) <= 950.0 + 1e-6
    assert ReasonCode.CAPACITY_LIMIT in {
        code for point in result.plan.points for code in point.reason_codes
    }
    validate_dispatch_plan(snapshot, result.plan)


def test_demand_response_strategy_uses_dr_to_reduce_peak_purchase() -> None:
    prices = [0.2] * 32 + [1.2] * 16 + [0.6] * 48
    snapshot = make_snapshot(
        prices=prices,
        load_kw=1200.0,
        max_charge_kw=0.0,
        max_discharge_kw=0.0,
        objective_profile=ObjectiveProfile.DEMAND_RESPONSE,
        dr_start_time="08:00",
        dr_end_time="12:00",
        dr_max_kw=100.0,
        dr_energy_kwh=400.0,
        dr_execution_cost_yuan_per_kwh=0.1,
    )

    result = solve_dispatch(snapshot)

    assert sum(point.dr_kw for point in result.plan.points) * DELTA_T_HOURS == pytest.approx(400.0)
    assert max(point.grid_import_kw for point in result.plan.points[32:48]) == pytest.approx(1100.0)
    validate_dispatch_plan(snapshot, result.plan)


def test_pv_curtailment_keeps_surplus_pv_snapshot_feasible() -> None:
    snapshot = make_snapshot(
        load_kw=100.0,
        pv_kw=2000.0,
        max_charge_kw=0.0,
        max_discharge_kw=0.0,
        terminal_tolerance_percent=1.0,
    )

    result = solve_dispatch(snapshot)

    assert any(point.pv_curtail_kw > 0 for point in result.plan.points)
    validate_dispatch_plan(snapshot, result.plan)
