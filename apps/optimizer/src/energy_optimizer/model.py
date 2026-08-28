"""Pyomo + HiGHS 阶段一单储能 MILP。"""

from __future__ import annotations

from time import perf_counter
from typing import Any

import pyomo.environ as pyo  # type: ignore[import-untyped]
from pyomo.contrib.solver.common.util import NoFeasibleSolutionError

from energy_core.errors import InfeasibleError
from energy_core.timegrid import DELTA_T_HOURS, POINTS_PER_DAY
from energy_domain import (
    DispatchPlan,
    DispatchPoint,
    ObjectiveProfile,
    OptimizationRun,
    PlanStatus,
    ReasonCode,
    SnapshotContent,
    SolveStatus,
    StorageOperatingState,
)
from energy_optimizer.benefit import calculate_dispatch_benefit
from energy_optimizer.horizon_model import DispatchHorizonInput, _build_horizon_model
from energy_optimizer.result import OptimizationResult
from energy_optimizer.validator import validate_dispatch_plan

# HiGHS may return sub-micro-unit residuals on non-negative variables.
# Treat only this numerical noise as zero; larger negative values remain
# visible so domain validation can reject a genuinely invalid solution.
_NUMERIC_ZERO = 1e-6


class OptimizationSolveError(RuntimeError):
    """优化器未能产出可用计划。"""


def solve_dispatch(snapshot: SnapshotContent) -> OptimizationResult:
    """求解阶段一峰谷套利计划。"""
    pyomo_model = _build_model(snapshot)
    solver = pyo.SolverFactory("highs")
    solver.options["time_limit"] = snapshot.parameters.solver_time_limit_seconds
    solver.options["mip_rel_gap"] = snapshot.parameters.mip_gap

    start = perf_counter()
    try:
        results = solver.solve(pyomo_model, tee=False)
    except NoFeasibleSolutionError as exc:
        raise InfeasibleError(
            "当前策略配置无可行解，请放宽峰值上限或需求响应目标",
            conflicting_constraints=_conflicting_constraints(snapshot),
        ) from exc
    solve_seconds = perf_counter() - start
    status = _map_status(results)

    if status not in {SolveStatus.OPTIMAL, SolveStatus.FEASIBLE}:
        raise OptimizationSolveError(f"HiGHS 未产出可用计划：{status}")

    run = OptimizationRun(
        id=f"opt_{snapshot.plan_date.isoformat()}",
        snapshot_id=f"snap_{snapshot.plan_date.isoformat()}",
        park_id=snapshot.park_id,
        objective_profile=snapshot.parameters.objective_profile,
        solver="HiGHS",
        solver_version=_solver_version(),
        status=status,
        gap=_best_gap(results),
        solve_seconds=solve_seconds,
        code_version="local-workspace",
        created_at=snapshot.timestamps[0],
    )
    plan = _extract_plan(snapshot, pyomo_model, run.id)
    validate_dispatch_plan(snapshot, plan)
    charge_start_count, discharge_start_count = _extract_storage_start_counts(pyomo_model)
    benefit = calculate_dispatch_benefit(
        snapshot,
        plan,
        charge_start_count=charge_start_count,
        discharge_start_count=discharge_start_count,
    )
    return OptimizationResult(run=run, plan=plan, benefit=benefit)


def _conflicting_constraints(snapshot: SnapshotContent) -> list[str]:
    constraints: list[str] = []
    params = snapshot.parameters
    if params.grid_import_cap_kw is not None:
        constraints.append("grid_import_cap_kw")
    if params.dr_energy_kwh is not None:
        constraints.append("dr_energy_kwh")
    if params.terminal_soc_policy.value == "EQUAL_INITIAL":
        constraints.append("terminal_soc_policy")
    if not constraints:
        constraints.append("storage_physical_limits")
    return constraints


def _build_model_legacy(snapshot: SnapshotContent) -> pyo.ConcreteModel:
    spec = snapshot.storage_spec
    params = snapshot.parameters
    min_energy_kwh = spec.energy_at(spec.soc_min_percent)
    max_energy_kwh = spec.energy_at(spec.soc_max_percent)
    initial_energy_kwh = spec.energy_at(snapshot.initial_soc_percent)
    charge_limits_kw, discharge_limits_kw = _storage_power_limits_kw(snapshot)

    model = pyo.ConcreteModel()
    model.t = pyo.RangeSet(0, POINTS_PER_DAY - 1)
    model.grid_import_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=(0.0, snapshot.grid_connection.capacity_kw),
    )
    model.grid_export_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=(0.0, snapshot.grid_connection.export_limit_kw),
    )
    model.charge_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=lambda _model, t: (0.0, charge_limits_kw[t]),
    )
    model.discharge_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=lambda _model, t: (0.0, discharge_limits_kw[t]),
    )
    model.energy_kwh = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=(min_energy_kwh, max_energy_kwh),
    )
    model.charge_on = pyo.Var(model.t, domain=pyo.Binary)
    model.discharge_on = pyo.Var(model.t, domain=pyo.Binary)
    model.idle_on = pyo.Var(model.t, domain=pyo.Binary)
    model.charge_start = pyo.Var(model.t, domain=pyo.Binary)
    model.discharge_start = pyo.Var(model.t, domain=pyo.Binary)
    model.grid_mode = pyo.Var(model.t, domain=pyo.Binary)
    model.pv_curtail_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=lambda _model, t: (0.0, snapshot.forecast_pv_kw[t]),
    )
    dr_limits_kw = _dr_limits_kw(snapshot)
    model.dr_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=lambda _model, t: (0.0, dr_limits_kw[t]),
    )

    def power_balance_rule(model_ref: pyo.ConcreteModel, t: int) -> pyo.Expression:
        return (
            model_ref.grid_import_kw[t]
            + snapshot.forecast_pv_kw[t]
            + model_ref.discharge_kw[t]
            + model_ref.dr_kw[t]
            == snapshot.forecast_load_kw[t]
            + model_ref.charge_kw[t]
            + model_ref.grid_export_kw[t]
            + model_ref.pv_curtail_kw[t]
        )

    model.power_balance = pyo.Constraint(model.t, rule=power_balance_rule)

    def soc_rule(model_ref: pyo.ConcreteModel, t: int) -> pyo.Expression:
        previous_energy_kwh = initial_energy_kwh if t == 0 else model_ref.energy_kwh[t - 1]
        return (
            model_ref.energy_kwh[t]
            == previous_energy_kwh
            + spec.eta_charge * model_ref.charge_kw[t] * DELTA_T_HOURS
            - model_ref.discharge_kw[t] * DELTA_T_HOURS / spec.eta_discharge
        )

    model.soc_evolution = pyo.Constraint(model.t, rule=soc_rule)
    model.storage_state = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.charge_on[t] + model_ref.discharge_on[t] + model_ref.idle_on[t] == 1
        ),
    )
    model.charge_minimum = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.charge_kw[t] >= params.min_charge_kw * model_ref.charge_on[t]
        ),
    )
    model.charge_maximum = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.charge_kw[t] <= charge_limits_kw[t] * model_ref.charge_on[t]
        ),
    )
    model.discharge_minimum = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.discharge_kw[t] >= params.min_discharge_kw * model_ref.discharge_on[t]
        ),
    )
    model.discharge_maximum = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.discharge_kw[t] <= discharge_limits_kw[t] * model_ref.discharge_on[t]
        ),
    )
    model.charge_start_initial = pyo.Constraint(
        expr=model.charge_start[0] == model.charge_on[0]
    )
    model.discharge_start_initial = pyo.Constraint(
        expr=model.discharge_start[0] == model.discharge_on[0]
    )
    transition_t = pyo.RangeSet(1, POINTS_PER_DAY - 1)
    model.charge_start_lower = pyo.Constraint(
        transition_t,
        rule=lambda model_ref, t: (
            model_ref.charge_start[t] >= model_ref.charge_on[t] - model_ref.charge_on[t - 1]
        ),
    )
    model.charge_start_current_upper = pyo.Constraint(
        transition_t,
        rule=lambda model_ref, t: model_ref.charge_start[t] <= model_ref.charge_on[t],
    )
    model.charge_start_previous_upper = pyo.Constraint(
        transition_t,
        rule=lambda model_ref, t: model_ref.charge_start[t] <= 1 - model_ref.charge_on[t - 1],
    )
    model.discharge_start_lower = pyo.Constraint(
        transition_t,
        rule=lambda model_ref, t: (
            model_ref.discharge_start[t]
            >= model_ref.discharge_on[t] - model_ref.discharge_on[t - 1]
        ),
    )
    model.discharge_start_current_upper = pyo.Constraint(
        transition_t,
        rule=lambda model_ref, t: model_ref.discharge_start[t] <= model_ref.discharge_on[t],
    )
    model.discharge_start_previous_upper = pyo.Constraint(
        transition_t,
        rule=lambda model_ref, t: model_ref.discharge_start[t] <= 1 - model_ref.discharge_on[t - 1],
    )
    model.import_mutex = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.grid_import_kw[t]
            <= snapshot.grid_connection.capacity_kw * model_ref.grid_mode[t]
        ),
    )
    model.export_mutex = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.grid_export_kw[t]
            <= snapshot.grid_connection.export_limit_kw * (1 - model_ref.grid_mode[t])
        ),
    )
    if _uses_demand_capacity(params.objective_profile) and params.grid_import_cap_kw is not None:
        model.grid_import_cap = pyo.Constraint(
            model.t,
            rule=lambda model_ref, t: model_ref.grid_import_kw[t] <= params.grid_import_cap_kw,
        )
    if (
        _uses_demand_capacity(params.objective_profile)
        and params.demand_price_yuan_per_kw_day is not None
    ):
        model.peak_import_kw = pyo.Var(domain=pyo.NonNegativeReals)
        model.peak_import_definition = pyo.Constraint(
            model.t,
            rule=lambda model_ref, t: model_ref.peak_import_kw >= model_ref.grid_import_kw[t],
        )
    if params.dr_energy_kwh is not None:
        model.dr_energy = pyo.Constraint(
            expr=sum(model.dr_kw[t] * DELTA_T_HOURS for t in model.t) == params.dr_energy_kwh
        )

    terminal_tolerance_kwh = (
        spec.capacity_kwh * snapshot.parameters.terminal_soc_tolerance_percent / 100.0
    )
    model.terminal_soc_low = pyo.Constraint(
        expr=model.energy_kwh[POINTS_PER_DAY - 1] >= initial_energy_kwh - terminal_tolerance_kwh
    )
    model.terminal_soc_high = pyo.Constraint(
        expr=model.energy_kwh[POINTS_PER_DAY - 1] <= initial_energy_kwh + terminal_tolerance_kwh
    )

    model.objective = pyo.Objective(
        expr=sum(
            (
                snapshot.tariff_price_yuan_per_kwh[t] * model.grid_import_kw[t]
                - snapshot.export_price_yuan_per_kwh * model.grid_export_kw[t]
                + spec.degradation_cost_per_kwh * (model.charge_kw[t] + model.discharge_kw[t])
                + (params.dr_execution_cost_yuan_per_kwh or 0.0) * model.dr_kw[t]
            )
            * DELTA_T_HOURS
            for t in model.t
        )
        + (
            (params.demand_price_yuan_per_kw_day or 0.0)
            * getattr(model, "peak_import_kw", 0.0)
        )
        + params.effective_charge_start_cost_yuan_per_start
        * sum(model.charge_start[t] for t in model.t)
        + params.effective_discharge_start_cost_yuan_per_start
        * sum(model.discharge_start[t] for t in model.t),
        sense=pyo.minimize,
    )
    return model


def _to_horizon_input(snapshot: SnapshotContent) -> DispatchHorizonInput:
    charge_limits_kw, discharge_limits_kw = _storage_power_limits_kw(snapshot)
    params = snapshot.parameters
    uses_demand_capacity = _uses_demand_capacity(params.objective_profile)
    return DispatchHorizonInput(
        forecast_load_kw=snapshot.forecast_load_kw,
        forecast_pv_kw=snapshot.forecast_pv_kw,
        tariff_price_yuan_per_kwh=snapshot.tariff_price_yuan_per_kwh,
        export_price_yuan_per_kwh=snapshot.export_price_yuan_per_kwh,
        storage_spec=snapshot.storage_spec,
        grid_connection=snapshot.grid_connection,
        initial_soc_percent=snapshot.initial_soc_percent,
        charge_limits_kw=charge_limits_kw,
        discharge_limits_kw=discharge_limits_kw,
        min_charge_kw=params.min_charge_kw,
        min_discharge_kw=params.min_discharge_kw,
        previous_storage_state=StorageOperatingState.IDLE,
        terminal_target_soc_percent=snapshot.initial_soc_percent,
        terminal_tolerance_percent=params.terminal_soc_tolerance_percent,
        dr_limits_kw=_dr_limits_kw(snapshot),
        dr_energy_kwh=params.dr_energy_kwh,
        grid_import_cap_kw=(params.grid_import_cap_kw if uses_demand_capacity else None),
        demand_price_yuan_per_kw_day=(
            params.demand_price_yuan_per_kw_day if uses_demand_capacity else None
        ),
        charge_start_cost_yuan_per_start=params.effective_charge_start_cost_yuan_per_start,
        discharge_start_cost_yuan_per_start=params.effective_discharge_start_cost_yuan_per_start,
        degradation_cost_per_kwh=snapshot.storage_spec.degradation_cost_per_kwh,
        dr_execution_cost_yuan_per_kwh=params.dr_execution_cost_yuan_per_kwh or 0.0,
    )


def _build_model(snapshot: SnapshotContent) -> pyo.ConcreteModel:
    return _build_horizon_model(_to_horizon_input(snapshot))


def _storage_power_limits_kw(snapshot: SnapshotContent) -> tuple[list[float], list[float]]:
    ratio = snapshot.parameters.dispatch_reserve_ratio
    da_charge_max = snapshot.storage_spec.max_charge_kw * (1.0 - ratio)
    da_discharge_max = snapshot.storage_spec.max_discharge_kw * (1.0 - ratio)
    return (
        [min(da_charge_max, available) for available in snapshot.available_charge_kw],
        [min(da_discharge_max, available) for available in snapshot.available_discharge_kw],
    )


def _extract_storage_start_counts(model: pyo.ConcreteModel) -> tuple[int, int]:
    return (
        sum(round(float(pyo.value(model.charge_start[t]))) for t in model.t),
        sum(round(float(pyo.value(model.discharge_start[t]))) for t in model.t),
    )


def _extract_plan(
    snapshot: SnapshotContent,
    model: pyo.ConcreteModel,
    run_id: str,
) -> DispatchPlan:
    points: list[DispatchPoint] = []
    for index, ts in enumerate(snapshot.timestamps):
        charge_kw = _clean(pyo.value(model.charge_kw[index]))
        discharge_kw = _clean(pyo.value(model.discharge_kw[index]))
        grid_import_kw = _clean(pyo.value(model.grid_import_kw[index]))
        grid_export_kw = _clean(pyo.value(model.grid_export_kw[index]))
        pv_curtail_kw = _clean(pyo.value(model.pv_curtail_kw[index]))
        dr_kw = _clean(pyo.value(model.dr_kw[index]))
        charge_start = round(float(pyo.value(model.charge_start[index]))) == 1
        discharge_start = round(float(pyo.value(model.discharge_start[index]))) == 1
        planned_soc_percent = snapshot.storage_spec.soc_at(
            _clean(pyo.value(model.energy_kwh[index]))
        )
        points.append(
            DispatchPoint(
                plan_id=f"plan_{snapshot.plan_date.isoformat()}",
                asset_id=snapshot.storage_spec.asset_id,
                ts=ts,
                charge_kw=charge_kw,
                discharge_kw=discharge_kw,
                planned_soc_percent=planned_soc_percent,
                grid_import_kw=grid_import_kw,
                grid_export_kw=grid_export_kw,
                pv_curtail_kw=pv_curtail_kw,
                dr_kw=dr_kw,
                reason_codes=_reason_codes(
                    snapshot,
                    index,
                    charge_kw,
                    discharge_kw,
                    grid_import_kw,
                    pv_curtail_kw,
                    dr_kw,
                ),
                marginal_benefit_yuan=_marginal_benefit(
                    snapshot,
                    index,
                    charge_kw,
                    discharge_kw,
                    grid_import_kw,
                    grid_export_kw,
                    dr_kw,
                    charge_start=charge_start,
                    discharge_start=discharge_start,
                ),
            )
        )
    return DispatchPlan(
        id=f"plan_{snapshot.plan_date.isoformat()}",
        run_id=run_id,
        park_id=snapshot.park_id,
        plan_date=snapshot.plan_date,
        version=1,
        status=PlanStatus.VALIDATED,
        points=points,
    )


def _reason_codes(
    snapshot: SnapshotContent,
    index: int,
    charge_kw: float,
    discharge_kw: float,
    grid_import_kw: float,
    pv_curtail_kw: float,
    dr_kw: float,
) -> list[ReasonCode]:
    if dr_kw > _NUMERIC_ZERO:
        return [ReasonCode.DEMAND_RESPONSE]
    if pv_curtail_kw > _NUMERIC_ZERO:
        return [ReasonCode.PV_CURTAILMENT]
    if (
        snapshot.parameters.grid_import_cap_kw is not None
        and abs(grid_import_kw - snapshot.parameters.grid_import_cap_kw) <= 1e-4
    ):
        return [ReasonCode.CAPACITY_LIMIT]
    if charge_kw > _NUMERIC_ZERO:
        if snapshot.forecast_pv_kw[index] > snapshot.forecast_load_kw[index]:
            return [ReasonCode.PV_SURPLUS_ABSORB]
        return [ReasonCode.LOW_PRICE_CHARGE]
    if discharge_kw > _NUMERIC_ZERO:
        if _uses_demand_capacity(snapshot.parameters.objective_profile):
            return [ReasonCode.DEMAND_CAPACITY_CONTROL]
        return [ReasonCode.HIGH_PRICE_DISCHARGE]
    return [ReasonCode.NO_ACTION_LOW_SPREAD]


def _marginal_benefit(
    snapshot: SnapshotContent,
    index: int,
    charge_kw: float,
    discharge_kw: float,
    grid_import_kw: float,
    grid_export_kw: float,
    dr_kw: float,
    *,
    charge_start: bool = False,
    discharge_start: bool = False,
) -> float:
    load_kw = snapshot.forecast_load_kw[index]
    pv_kw = snapshot.forecast_pv_kw[index]
    baseline_import_kw = max(load_kw - pv_kw, 0.0)
    baseline_export_kw = min(max(pv_kw - load_kw, 0.0), snapshot.grid_connection.export_limit_kw)
    price_yuan_per_kwh = snapshot.tariff_price_yuan_per_kwh[index]
    baseline_cost_yuan = (
        baseline_import_kw * price_yuan_per_kwh
        - baseline_export_kw * snapshot.export_price_yuan_per_kwh
    ) * DELTA_T_HOURS
    optimized_cost_yuan = (
        grid_import_kw * price_yuan_per_kwh - grid_export_kw * snapshot.export_price_yuan_per_kwh
    ) * DELTA_T_HOURS
    degradation_cost_yuan = (
        (charge_kw + discharge_kw) * snapshot.storage_spec.degradation_cost_per_kwh * DELTA_T_HOURS
    )
    dr_cost_yuan = (
        dr_kw * (snapshot.parameters.dr_execution_cost_yuan_per_kwh or 0.0) * DELTA_T_HOURS
    )
    start_cost_yuan = (
        (snapshot.parameters.effective_charge_start_cost_yuan_per_start if charge_start else 0.0)
        + (
            snapshot.parameters.effective_discharge_start_cost_yuan_per_start
            if discharge_start
            else 0.0
        )
    )
    return (
        baseline_cost_yuan
        - optimized_cost_yuan
        - degradation_cost_yuan
        - dr_cost_yuan
        - start_cost_yuan
    )


def _uses_demand_capacity(objective_profile: ObjectiveProfile) -> bool:
    return objective_profile in {
        ObjectiveProfile.DEMAND_CAPACITY_CONTROL,
        ObjectiveProfile.COMPREHENSIVE_VALUE,
    }


def _dr_limits_kw(snapshot: SnapshotContent) -> list[float]:
    params = snapshot.parameters
    if params.objective_profile not in {
        ObjectiveProfile.DEMAND_RESPONSE,
        ObjectiveProfile.COMPREHENSIVE_VALUE,
    }:
        return [0.0] * POINTS_PER_DAY
    if params.dr_max_kw is None or params.dr_start_time is None or params.dr_end_time is None:
        return [0.0] * POINTS_PER_DAY
    start_minutes = _parse_hhmm(params.dr_start_time)
    end_minutes = _parse_hhmm(params.dr_end_time)
    return [
        params.dr_max_kw
        if _minute_in_window(ts.hour * 60 + ts.minute, start_minutes, end_minutes)
        else 0.0
        for ts in snapshot.timestamps
    ]


def _parse_hhmm(value: str) -> int:
    hour_text, minute_text = value.split(":", maxsplit=1)
    return int(hour_text) * 60 + int(minute_text)


def _minute_in_window(value: int, start: int, end: int) -> bool:
    if start == end:
        return True
    if start < end:
        return start <= value < end
    return value >= start or value < end


def _map_status(results: Any) -> SolveStatus:
    solver_status = str(results.solver.status).lower()
    termination = str(results.solver.termination_condition).lower()
    if "optimal" in termination:
        return SolveStatus.OPTIMAL
    if "maxtimelimit" in termination or ("max" in termination and "time" in termination):
        return SolveStatus.TIME_LIMIT
    if "feasible" in termination or "ok" in solver_status:
        return SolveStatus.FEASIBLE
    if "infeasible" in termination:
        return SolveStatus.INFEASIBLE
    return SolveStatus.FAILED


def _best_gap(results: Any) -> float | None:
    problem = getattr(results, "problem", None)
    if problem is None:
        return None
    upper_bound = getattr(problem, "upper_bound", None)
    lower_bound = getattr(problem, "lower_bound", None)
    if not isinstance(upper_bound, int | float) or not isinstance(lower_bound, int | float):
        return None
    if upper_bound == 0:
        return None
    return abs((upper_bound - lower_bound) / upper_bound)


def _solver_version() -> str:
    try:
        import highspy
    except ImportError:
        return "unknown"
    return getattr(highspy, "__version__", "unknown")


def _clean(value: float | int) -> float:
    cleaned = float(value)
    if abs(cleaned) < _NUMERIC_ZERO:
        return 0.0
    return cleaned
