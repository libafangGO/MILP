"""每 15 分钟对剩余自然日求解的储能滚动调度。"""

from __future__ import annotations

from time import perf_counter
from typing import Any

import pyomo.environ as pyo  # type: ignore[import-untyped]
from pydantic import BaseModel
from pyomo.contrib.solver.common.util import NoFeasibleSolutionError

from energy_core.errors import InfeasibleError
from energy_domain import (
    IntradayDispatchProposal,
    IntradayDispatchProposalPoint,
    IntradayOptimizationRun,
    IntradaySnapshotContent,
    ObjectiveProfile,
    ReasonCode,
    SolveStatus,
)
from energy_optimizer.horizon_model import DispatchHorizonInput, _build_horizon_model
from energy_optimizer.intraday_validator import validate_intraday_proposal

_NUMERIC_ZERO = 1e-6


class IntradayOptimizationSolveError(RuntimeError):
    """滚动 MILP 未能产出可执行提案。"""


class IntradayOptimizationResult(BaseModel):
    snapshot: IntradaySnapshotContent
    run: IntradayOptimizationRun
    proposal: IntradayDispatchProposal
    charge_start_count: int
    discharge_start_count: int


def solve_intraday_dispatch(snapshot: IntradaySnapshotContent) -> IntradayOptimizationResult:
    """求解从 ``issue_time`` 到当天结束的独立滚动提案。"""
    model = _build_horizon_model(_to_horizon_input(snapshot))
    solver = pyo.SolverFactory("highs")
    solver.options["time_limit"] = snapshot.parameters.solver_time_limit_seconds
    solver.options["mip_rel_gap"] = snapshot.parameters.mip_gap

    started_at = perf_counter()
    try:
        results = solver.solve(model, tee=False)
    except NoFeasibleSolutionError as exc:
        raise InfeasibleError(
            "日内滚动优化不可行，请检查剩余 SOC、DR 和并网承诺",
            conflicting_constraints=_conflicting_constraints(snapshot),
        ) from exc
    solve_seconds = perf_counter() - started_at
    status = _map_status(results)
    if status not in {SolveStatus.OPTIMAL, SolveStatus.FEASIBLE}:
        raise IntradayOptimizationSolveError(f"HiGHS 未产出可用日内提案：{status}")

    run_id = f"intraday_{snapshot.issue_time.strftime('%Y%m%dT%H%M')}"
    run = IntradayOptimizationRun(
        id=run_id,
        park_id=snapshot.grid_connection.park_id,
        plan_date=snapshot.issue_time.date(),
        base_plan_id=snapshot.base_plan_id,
        snapshot_id=None,
        issue_time=snapshot.issue_time,
        data_cutoff_time=snapshot.data_cutoff_time,
        status=status,
        solver="HiGHS",
        solver_version=_solver_version(),
        gap=_best_gap(results),
        solve_seconds=solve_seconds,
        created_at=snapshot.issue_time,
    )
    proposal = _extract_proposal(snapshot, model, run.id)
    validate_intraday_proposal(snapshot, proposal)
    return IntradayOptimizationResult(
        snapshot=snapshot,
        run=run,
        proposal=proposal,
        charge_start_count=sum(round(float(pyo.value(model.charge_start[t]))) for t in model.t),
        discharge_start_count=sum(
            round(float(pyo.value(model.discharge_start[t]))) for t in model.t
        ),
    )


def _to_horizon_input(snapshot: IntradaySnapshotContent) -> DispatchHorizonInput:
    spec = snapshot.storage_spec
    day_params = snapshot.day_ahead_parameters
    charge_max = spec.max_charge_kw * (1.0 - snapshot.parameters.intraday_reserve_ratio)
    discharge_max = spec.max_discharge_kw * (1.0 - snapshot.parameters.intraday_reserve_ratio)
    uses_capacity = day_params.objective_profile in {
        ObjectiveProfile.DEMAND_CAPACITY_CONTROL,
        ObjectiveProfile.COMPREHENSIVE_VALUE,
    }
    return DispatchHorizonInput(
        forecast_load_kw=snapshot.forecast_load_kw,
        forecast_pv_kw=snapshot.forecast_pv_kw,
        tariff_price_yuan_per_kwh=snapshot.tariff_price_yuan_per_kwh,
        export_price_yuan_per_kwh=0.0,
        storage_spec=spec,
        grid_connection=snapshot.grid_connection,
        initial_soc_percent=snapshot.current_soc_percent,
        charge_limits_kw=[min(charge_max, value) for value in snapshot.available_charge_kw],
        discharge_limits_kw=[
            min(discharge_max, value) for value in snapshot.available_discharge_kw
        ],
        min_charge_kw=day_params.min_charge_kw,
        min_discharge_kw=day_params.min_discharge_kw,
        previous_storage_state=snapshot.previous_storage_state,
        terminal_target_soc_percent=snapshot.execution_commitments.terminal_soc_target_percent,
        terminal_tolerance_percent=snapshot.execution_commitments.terminal_soc_tolerance_percent,
        dr_limits_kw=_dr_limits_kw(snapshot),
        dr_energy_kwh=(
            snapshot.remaining_dr_energy_kwh
            if day_params.dr_energy_kwh is not None
            else None
        ),
        grid_import_cap_kw=(day_params.grid_import_cap_kw if uses_capacity else None),
        demand_price_yuan_per_kw_day=(
            day_params.demand_price_yuan_per_kw_day if uses_capacity else None
        ),
        realized_grid_import_peak_kw=snapshot.realized_grid_import_peak_kw,
        charge_start_cost_yuan_per_start=day_params.effective_charge_start_cost_yuan_per_start,
        discharge_start_cost_yuan_per_start=day_params.effective_discharge_start_cost_yuan_per_start,
        degradation_cost_per_kwh=spec.degradation_cost_per_kwh,
        dr_execution_cost_yuan_per_kwh=day_params.dr_execution_cost_yuan_per_kwh or 0.0,
        day_ahead_storage_power_kw=snapshot.day_ahead_storage_power_kw,
        day_ahead_deviation_penalty_yuan_per_kwh=(
            snapshot.parameters.day_ahead_deviation_penalty_yuan_per_kwh
        ),
    )


def _extract_proposal(
    snapshot: IntradaySnapshotContent,
    model: pyo.ConcreteModel,
    run_id: str,
) -> IntradayDispatchProposal:
    points: list[IntradayDispatchProposalPoint] = []
    for index, timestamp in enumerate(snapshot.timestamps):
        charge_kw = _clean(pyo.value(model.charge_kw[index]))
        discharge_kw = _clean(pyo.value(model.discharge_kw[index]))
        grid_import_kw = _clean(pyo.value(model.grid_import_kw[index]))
        grid_export_kw = _clean(pyo.value(model.grid_export_kw[index]))
        pv_curtail_kw = _clean(pyo.value(model.pv_curtail_kw[index]))
        dr_kw = _clean(pyo.value(model.dr_kw[index]))
        storage_power_kw = discharge_kw - charge_kw
        points.append(
            IntradayDispatchProposalPoint(
                run_id=run_id,
                asset_id=snapshot.storage_spec.asset_id,
                ts=timestamp,
                charge_kw=charge_kw,
                discharge_kw=discharge_kw,
                planned_soc_percent=snapshot.storage_spec.soc_at(
                    _clean(pyo.value(model.energy_kwh[index]))
                ),
                grid_import_kw=grid_import_kw,
                grid_export_kw=grid_export_kw,
                pv_curtail_kw=pv_curtail_kw,
                dr_kw=dr_kw,
                day_ahead_deviation_kw=abs(
                    storage_power_kw - snapshot.day_ahead_storage_power_kw[index]
                ),
                reason_codes=_reason_codes(
                    snapshot,
                    index,
                    charge_kw,
                    discharge_kw,
                    pv_curtail_kw,
                    dr_kw,
                ),
            )
        )
    return IntradayDispatchProposal(run_id=run_id, points=points)


def _reason_codes(
    snapshot: IntradaySnapshotContent,
    index: int,
    charge_kw: float,
    discharge_kw: float,
    pv_curtail_kw: float,
    dr_kw: float,
) -> list[ReasonCode]:
    if dr_kw > _NUMERIC_ZERO:
        return [ReasonCode.DEMAND_RESPONSE]
    if pv_curtail_kw > _NUMERIC_ZERO:
        return [ReasonCode.PV_CURTAILMENT]
    if charge_kw > _NUMERIC_ZERO:
        if snapshot.forecast_pv_kw[index] > snapshot.forecast_load_kw[index]:
            return [ReasonCode.PV_SURPLUS_ABSORB]
        return [ReasonCode.LOW_PRICE_CHARGE]
    if discharge_kw > _NUMERIC_ZERO:
        return [ReasonCode.HIGH_PRICE_DISCHARGE]
    return [ReasonCode.NO_ACTION_LOW_SPREAD]


def _dr_limits_kw(snapshot: IntradaySnapshotContent) -> list[float]:
    return [_dr_limit_kw(snapshot, index) for index in range(len(snapshot.timestamps))]


def _dr_limit_kw(snapshot: IntradaySnapshotContent, index: int) -> float:
    params = snapshot.day_ahead_parameters
    if params.objective_profile not in {
        ObjectiveProfile.DEMAND_RESPONSE,
        ObjectiveProfile.COMPREHENSIVE_VALUE,
    }:
        return 0.0
    if params.dr_max_kw is None or params.dr_start_time is None or params.dr_end_time is None:
        return 0.0
    start = _parse_hhmm(params.dr_start_time)
    end = _parse_hhmm(params.dr_end_time)
    value = snapshot.timestamps[index].hour * 60 + snapshot.timestamps[index].minute
    if start == end or (start < end and start <= value < end):
        return params.dr_max_kw
    if start > end and (value >= start or value < end):
        return params.dr_max_kw
    return 0.0


def _conflicting_constraints(snapshot: IntradaySnapshotContent) -> list[str]:
    constraints = ["terminal_soc_target"]
    if snapshot.day_ahead_parameters.grid_import_cap_kw is not None:
        constraints.append("grid_import_cap_kw")
    if snapshot.day_ahead_parameters.dr_energy_kwh is not None:
        constraints.append("remaining_dr_energy_kwh")
    return constraints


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


def _parse_hhmm(value: str) -> int:
    hour_text, minute_text = value.split(":", maxsplit=1)
    return int(hour_text) * 60 + int(minute_text)


def _clean(value: float | int) -> float:
    result = float(value)
    return 0.0 if abs(result) < _NUMERIC_ZERO else result
