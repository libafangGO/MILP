"""Deterministic interval controller based on a unified feasible region."""

from __future__ import annotations

from dataclasses import dataclass

from energy_core.timegrid import DELTA_T_HOURS
from energy_domain import ExecutionCommitments, StorageSpec

EPSILON = 1e-9


@dataclass(frozen=True)
class ExecutionPolicy:
    """Compatibility adapter for callers that do not yet have a snapshot."""

    grid_import_cap_kw: float | None = None
    reserve_soc_percent: float | None = None
    terminal_soc_target_percent: float | None = None

    def to_commitments(self) -> ExecutionCommitments:
        return ExecutionCommitments(
            grid_import_cap_kw=self.grid_import_cap_kw,
            reserve_soc_percent=self.reserve_soc_percent,
            terminal_soc_target_percent=(
                self.terminal_soc_target_percent
                if self.terminal_soc_target_percent is not None
                else 50.0
            ),
        )


@dataclass(frozen=True)
class ExecutionControlPoint:
    planned_kw: float
    requested_storage_kw: float
    executed_kw: float
    next_energy_kwh: float
    executed_soc_percent: float
    actual_grid_import_kw: float
    actual_grid_export_kw: float
    plan_storage_deviation_kw: float
    request_execution_deviation_kw: float
    plan_grid_deviation_kw: float
    business_target_deviation_kw: float | None
    physical_min_kw: float
    physical_max_kw: float
    terminal_min_kw: float
    terminal_max_kw: float
    commitment_deviation_kw: float
    terminal_soc_deviation_percent: float
    execution_mode: str
    status: str
    reason_codes: list[str]


def control_interval(
    *,
    planned_storage_kw: float,
    requested_storage_kw: float | None = None,
    planned_grid_net_kw: float,
    planned_soc_percent: float,
    actual_load_kw: float,
    actual_pv_kw: float,
    energy_kwh: float,
    storage_spec: StorageSpec,
    available_charge_kw: float,
    available_discharge_kw: float,
    remaining_available_charge_kw: list[float],
    remaining_available_discharge_kw: list[float],
    commitments: ExecutionCommitments | None = None,
    interval_index: int = 0,
    policy: ExecutionPolicy | None = None,
) -> ExecutionControlPoint:
    """Resolve one interval with physical > commitments > terminal > plan priority."""
    del planned_soc_percent
    active = commitments or (policy.to_commitments() if policy else None)
    request_kw = planned_storage_kw if requested_storage_kw is None else requested_storage_kw
    physical_min, physical_max = _physical_power_bounds(
        energy_kwh=energy_kwh,
        storage_spec=storage_spec,
        available_charge_kw=available_charge_kw,
        available_discharge_kw=available_discharge_kw,
    )
    commitment_min, commitment_codes = _commitment_min_power(
        actual_load_kw=actual_load_kw,
        actual_pv_kw=actual_pv_kw,
        commitments=active,
        interval_index=interval_index,
    )
    terminal_min, terminal_max = _terminal_power_bounds(
        energy_kwh=energy_kwh,
        storage_spec=storage_spec,
        remaining_available_charge_kw=remaining_available_charge_kw,
        remaining_available_discharge_kw=remaining_available_discharge_kw,
        commitments=active,
    )
    lower = max(physical_min, commitment_min, terminal_min)
    upper = min(physical_max, terminal_max)
    reasons: list[str] = []
    if lower <= upper + EPSILON:
        executed_kw = _project(request_kw, lower, upper)
        if executed_kw > request_kw + EPSILON and commitment_min > request_kw:
            reasons.extend(commitment_codes)
        if abs(executed_kw - request_kw) > EPSILON and (
            terminal_min > request_kw or terminal_max < request_kw
        ):
            _add_reason(reasons, "TERMINAL_SOC_GUARD")
        execution_mode = "RECOVERY" if reasons else "NORMAL"
    else:
        candidates = {
            _project(value, physical_min, physical_max)
            for value in (
                physical_min,
                physical_max,
                commitment_min,
                terminal_min,
                terminal_max,
                request_kw,
            )
        }
        executed_kw = min(
            candidates,
            key=lambda candidate: (
                _commitment_shortfall_kw(
                    candidate, actual_load_kw, actual_pv_kw, active, interval_index
                ),
                _terminal_soc_interval_deviation_percent(
                    candidate,
                    energy_kwh,
                    storage_spec,
                    remaining_available_charge_kw,
                    remaining_available_discharge_kw,
                    active,
                ),
                abs(candidate - request_kw),
            ),
        )
        execution_mode = "DEGRADED"
        _add_reason(reasons, "COMMITMENT_TERMINAL_SOC_CONFLICT")
    commitment_deviation = _commitment_shortfall_kw(
        executed_kw, actual_load_kw, actual_pv_kw, active, interval_index
    )
    terminal_deviation = _terminal_soc_interval_deviation_percent(
        executed_kw,
        energy_kwh,
        storage_spec,
        remaining_available_charge_kw,
        remaining_available_discharge_kw,
        active,
    )
    if commitment_deviation > EPSILON:
        execution_mode = "DEGRADED"
        _add_reason(reasons, "CORE_TARGET_UNREACHABLE")
    elif commitment_codes and executed_kw > request_kw + EPSILON:
        reasons.extend(code for code in commitment_codes if code not in reasons)
    if terminal_deviation > EPSILON:
        execution_mode = "DEGRADED"
        _add_reason(reasons, "TERMINAL_SOC_UNREACHABLE")
    if abs(executed_kw - planned_storage_kw) > EPSILON and not reasons:
        _add_reason(reasons, "DAY_AHEAD_PLAN_DEVIATION")
    if not reasons:
        reasons = ["PLAN_FOLLOWED"]
    next_energy = _next_energy(energy_kwh, executed_kw, storage_spec)
    actual_grid_net_kw = actual_load_kw - actual_pv_kw - executed_kw
    return ExecutionControlPoint(
        planned_kw=round(planned_storage_kw, 6),
        requested_storage_kw=round(request_kw, 6),
        executed_kw=round(executed_kw, 6),
        next_energy_kwh=round(next_energy, 6),
        executed_soc_percent=round(storage_spec.soc_at(next_energy), 6),
        actual_grid_import_kw=round(max(actual_grid_net_kw, 0.0), 6),
        actual_grid_export_kw=round(max(-actual_grid_net_kw, 0.0), 6),
        plan_storage_deviation_kw=round(executed_kw - planned_storage_kw, 6),
        request_execution_deviation_kw=round(executed_kw - request_kw, 6),
        plan_grid_deviation_kw=round(actual_grid_net_kw - planned_grid_net_kw, 6),
        business_target_deviation_kw=(
            round(commitment_deviation, 6) if commitment_deviation > EPSILON else None
        ),
        physical_min_kw=physical_min,
        physical_max_kw=physical_max,
        terminal_min_kw=terminal_min,
        terminal_max_kw=terminal_max,
        commitment_deviation_kw=round(commitment_deviation, 6),
        terminal_soc_deviation_percent=round(terminal_deviation, 6),
        execution_mode=execution_mode,
        status="DEGRADED" if execution_mode == "DEGRADED" else "ON_TRACK",
        reason_codes=reasons,
    )


def _physical_power_bounds(
    *,
    energy_kwh: float,
    storage_spec: StorageSpec,
    available_charge_kw: float,
    available_discharge_kw: float,
) -> tuple[float, float]:
    min_energy = storage_spec.energy_at(storage_spec.soc_min_percent)
    max_energy = storage_spec.energy_at(storage_spec.soc_max_percent)
    max_charge_by_soc = max(
        (max_energy - energy_kwh) / storage_spec.eta_charge / DELTA_T_HOURS, 0.0
    )
    max_discharge_by_soc = max(
        (energy_kwh - min_energy) * storage_spec.eta_discharge / DELTA_T_HOURS, 0.0
    )
    return (
        -min(storage_spec.max_charge_kw, max(available_charge_kw, 0.0), max_charge_by_soc),
        min(storage_spec.max_discharge_kw, max(available_discharge_kw, 0.0), max_discharge_by_soc),
    )


def _commitment_min_power(
    *,
    actual_load_kw: float,
    actual_pv_kw: float,
    commitments: ExecutionCommitments | None,
    interval_index: int,
) -> tuple[float, list[str]]:
    if commitments is None:
        return -float("inf"), []
    minimum = -float("inf")
    codes: list[str] = []
    net_load = actual_load_kw - actual_pv_kw
    if commitments.grid_import_cap_kw is not None:
        minimum = max(minimum, net_load - commitments.grid_import_cap_kw)
        codes.append("GRID_IMPORT_CAP_CORRECTION")
    dr = commitments.demand_response
    if dr is not None and _dr_active(dr.start_time, dr.end_time, interval_index):
        minimum = max(
            minimum,
            net_load
            - max(dr.baseline_grid_import_kw[interval_index] - dr.required_reduction_kw, 0.0),
        )
        codes.append("DR_COMMITMENT_CORRECTION")
    return minimum, codes


def _terminal_power_bounds(
    *,
    energy_kwh: float,
    storage_spec: StorageSpec,
    remaining_available_charge_kw: list[float],
    remaining_available_discharge_kw: list[float],
    commitments: ExecutionCommitments | None,
) -> tuple[float, float]:
    if commitments is None:
        return -float("inf"), float("inf")
    lower_soc = max(
        storage_spec.soc_min_percent,
        commitments.terminal_soc_target_percent - commitments.terminal_soc_tolerance_percent,
        commitments.reserve_soc_percent or storage_spec.soc_min_percent,
    )
    upper_soc = min(
        storage_spec.soc_max_percent,
        commitments.terminal_soc_target_percent + commitments.terminal_soc_tolerance_percent,
    )
    future_charge = (
        sum(max(v, 0.0) for v in remaining_available_charge_kw)
        * DELTA_T_HOURS
        * storage_spec.eta_charge
    )
    future_discharge = (
        sum(max(v, 0.0) for v in remaining_available_discharge_kw)
        * DELTA_T_HOURS
        / storage_spec.eta_discharge
    )
    return (
        (energy_kwh - future_discharge - storage_spec.energy_at(upper_soc))
        * storage_spec.eta_discharge
        / DELTA_T_HOURS,
        (energy_kwh + future_charge - storage_spec.energy_at(lower_soc))
        * storage_spec.eta_discharge
        / DELTA_T_HOURS,
    )


def _commitment_shortfall_kw(
    power_kw: float,
    actual_load_kw: float,
    actual_pv_kw: float,
    commitments: ExecutionCommitments | None,
    interval_index: int,
) -> float:
    minimum, _ = _commitment_min_power(
        actual_load_kw=actual_load_kw,
        actual_pv_kw=actual_pv_kw,
        commitments=commitments,
        interval_index=interval_index,
    )
    return max(minimum - power_kw, 0.0) if minimum > -float("inf") else 0.0


def _terminal_soc_interval_deviation_percent(
    power_kw: float,
    energy_kwh: float,
    storage_spec: StorageSpec,
    remaining_charge: list[float],
    remaining_discharge: list[float],
    commitments: ExecutionCommitments | None,
) -> float:
    if commitments is None:
        return 0.0
    next_energy = _next_energy(energy_kwh, power_kw, storage_spec)
    low = (
        next_energy
        - sum(max(v, 0.0) for v in remaining_discharge) * DELTA_T_HOURS / storage_spec.eta_discharge
    )
    high = (
        next_energy
        + sum(max(v, 0.0) for v in remaining_charge) * DELTA_T_HOURS * storage_spec.eta_charge
    )
    target_low = storage_spec.energy_at(
        max(
            storage_spec.soc_min_percent,
            commitments.terminal_soc_target_percent - commitments.terminal_soc_tolerance_percent,
        )
    )
    target_high = storage_spec.energy_at(
        min(
            storage_spec.soc_max_percent,
            commitments.terminal_soc_target_percent + commitments.terminal_soc_tolerance_percent,
        )
    )
    if high < target_low:
        return storage_spec.soc_at(target_low) - storage_spec.soc_at(high)
    if low > target_high:
        return storage_spec.soc_at(low) - storage_spec.soc_at(target_high)
    return 0.0


def _dr_active(start_time: str, end_time: str, interval_index: int) -> bool:
    minute = interval_index * 15
    start_hour, start_minute = start_time.split(":", maxsplit=1)
    end_hour, end_minute = end_time.split(":", maxsplit=1)
    return int(start_hour) * 60 + int(start_minute) <= minute < int(end_hour) * 60 + int(end_minute)


def _next_energy(energy_kwh: float, power_kw: float, storage_spec: StorageSpec) -> float:
    min_energy = storage_spec.energy_at(storage_spec.soc_min_percent)
    max_energy = storage_spec.energy_at(storage_spec.soc_max_percent)
    next_energy = (
        energy_kwh - power_kw * DELTA_T_HOURS / storage_spec.eta_discharge
        if power_kw >= 0
        else energy_kwh + (-power_kw) * DELTA_T_HOURS * storage_spec.eta_charge
    )
    return min(max(next_energy, min_energy), max_energy)


def _project(value: float, lower: float, upper: float) -> float:
    return min(max(value, lower), upper)


def _add_reason(reason_codes: list[str], reason_code: str) -> None:
    if reason_code not in reason_codes:
        reason_codes.append(reason_code)
