"""Replay published storage plans through the execution controller."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from energy_api.repositories.execution_repository import ExecutionPointRecord
from energy_core.timegrid import POINTS_PER_DAY
from energy_domain import (
    DispatchPlan,
    ExecutionCommitments,
    ExecutionEvidence,
    ExecutionEvidenceSource,
    StorageSpec,
)

from .execution_controller import control_interval


@dataclass(frozen=True)
class ExecutionReplayPoint:
    asset_id: str
    ts: datetime
    planned_kw: float
    executed_kw: float
    actual_kw: float
    planned_soc_percent: float
    executed_soc_percent: float
    actual_soc_percent: float
    actual_grid_import_kw: float
    actual_grid_export_kw: float
    planned_grid_import_kw: float
    planned_grid_export_kw: float
    actual_load_kw: float
    actual_pv_kw: float
    available_charge_kw: float
    available_discharge_kw: float
    requested_storage_kw: float
    physical_min_kw: float
    physical_max_kw: float
    terminal_min_kw: float
    terminal_max_kw: float
    plan_storage_deviation_kw: float
    plan_grid_deviation_kw: float
    business_target_deviation_kw: float
    execution_mode: str
    status: str
    reason_codes: list[str]
    commitment_deviation_kw: float
    terminal_soc_deviation_percent: float


@dataclass(frozen=True)
class ExecutionReplayResult:
    points: list[ExecutionReplayPoint]
    final_soc_percent: float


def replay_execution(
    plan: DispatchPlan,
    *,
    storage_spec: StorageSpec,
    initial_soc_percent: float,
    actual_load_kw: list[float],
    actual_pv_kw: list[float],
    available_charge_kw: list[float],
    available_discharge_kw: list[float],
    commitments: ExecutionCommitments,
) -> ExecutionReplayResult:
    """Replay a full day of execution from actual load/PV and policy inputs."""
    _validate_96(plan.points, "plan.points")
    _validate_96(actual_load_kw, "actual_load_kw")
    _validate_96(actual_pv_kw, "actual_pv_kw")
    _validate_96(available_charge_kw, "available_charge_kw")
    _validate_96(available_discharge_kw, "available_discharge_kw")
    return _replay_execution_prefix(
        plan,
        point_count=POINTS_PER_DAY,
        storage_spec=storage_spec,
        initial_soc_percent=initial_soc_percent,
        actual_load_kw=actual_load_kw,
        actual_pv_kw=actual_pv_kw,
        available_charge_kw=available_charge_kw,
        available_discharge_kw=available_discharge_kw,
        commitments=commitments,
    )


def replay_execution_prefix(
    plan: DispatchPlan,
    *,
    point_count: int,
    storage_spec: StorageSpec,
    initial_soc_percent: float,
    actual_load_kw: list[float],
    actual_pv_kw: list[float],
    available_charge_kw: list[float],
    available_discharge_kw: list[float],
    commitments: ExecutionCommitments,
) -> ExecutionReplayResult:
    """Replay only completed intervals without creating future actual evidence."""
    _validate_96(plan.points, "plan.points")
    _validate_96(available_charge_kw, "available_charge_kw")
    _validate_96(available_discharge_kw, "available_discharge_kw")
    if point_count < 0 or point_count > POINTS_PER_DAY:
        raise ValueError(f"point_count must be between 0 and {POINTS_PER_DAY}")
    if len(actual_load_kw) < point_count:
        raise ValueError("actual_load_kw must cover all completed intervals")
    if len(actual_pv_kw) < point_count:
        raise ValueError("actual_pv_kw must cover all completed intervals")
    return _replay_execution_prefix(
        plan,
        point_count=point_count,
        storage_spec=storage_spec,
        initial_soc_percent=initial_soc_percent,
        actual_load_kw=actual_load_kw,
        actual_pv_kw=actual_pv_kw,
        available_charge_kw=available_charge_kw,
        available_discharge_kw=available_discharge_kw,
        commitments=commitments,
    )


def _replay_execution_prefix(
    plan: DispatchPlan,
    *,
    point_count: int,
    storage_spec: StorageSpec,
    initial_soc_percent: float,
    actual_load_kw: list[float],
    actual_pv_kw: list[float],
    available_charge_kw: list[float],
    available_discharge_kw: list[float],
    commitments: ExecutionCommitments,
) -> ExecutionReplayResult:

    energy_kwh = storage_spec.energy_at(initial_soc_percent)
    points: list[ExecutionReplayPoint] = []

    for index, point in enumerate(plan.points[:point_count]):
        control = control_interval(
            planned_storage_kw=point.storage_power_kw,
            planned_grid_net_kw=point.grid_import_kw - point.grid_export_kw,
            planned_soc_percent=point.planned_soc_percent,
            actual_load_kw=actual_load_kw[index],
            actual_pv_kw=actual_pv_kw[index],
            energy_kwh=energy_kwh,
            storage_spec=storage_spec,
            available_charge_kw=available_charge_kw[index],
            available_discharge_kw=available_discharge_kw[index],
            remaining_available_charge_kw=available_charge_kw[index + 1 :],
            remaining_available_discharge_kw=available_discharge_kw[index + 1 :],
            commitments=commitments,
            interval_index=index,
        )
        energy_kwh = control.next_energy_kwh
        points.append(
            ExecutionReplayPoint(
                asset_id=point.asset_id,
                ts=point.ts,
                planned_kw=point.storage_power_kw,
                executed_kw=control.executed_kw,
                actual_kw=control.executed_kw,
                planned_soc_percent=point.planned_soc_percent,
                executed_soc_percent=control.executed_soc_percent,
                actual_soc_percent=control.executed_soc_percent,
                actual_grid_import_kw=control.actual_grid_import_kw,
                actual_grid_export_kw=control.actual_grid_export_kw,
                planned_grid_import_kw=point.grid_import_kw,
                planned_grid_export_kw=point.grid_export_kw,
                actual_load_kw=actual_load_kw[index],
                actual_pv_kw=actual_pv_kw[index],
                available_charge_kw=available_charge_kw[index],
                available_discharge_kw=available_discharge_kw[index],
                requested_storage_kw=control.requested_storage_kw,
                physical_min_kw=control.physical_min_kw,
                physical_max_kw=control.physical_max_kw,
                terminal_min_kw=control.terminal_min_kw,
                terminal_max_kw=control.terminal_max_kw,
                plan_storage_deviation_kw=control.plan_storage_deviation_kw,
                plan_grid_deviation_kw=control.plan_grid_deviation_kw,
                business_target_deviation_kw=control.business_target_deviation_kw or 0.0,
                execution_mode=control.execution_mode,
                status=control.status,
                reason_codes=control.reason_codes,
                commitment_deviation_kw=control.commitment_deviation_kw,
                terminal_soc_deviation_percent=control.terminal_soc_deviation_percent,
            )
        )

    return ExecutionReplayResult(
        points=points,
        final_soc_percent=(
            points[-1].executed_soc_percent
            if points
            else initial_soc_percent
        ),
    )


def execution_record_from_replay_point(
    *,
    plan_id: str,
    point: ExecutionReplayPoint,
) -> ExecutionPointRecord:
    evidence = ExecutionEvidence(
        actual_load_kw=point.actual_load_kw,
        actual_pv_kw=point.actual_pv_kw,
        planned_grid_import_kw=point.planned_grid_import_kw,
        planned_grid_export_kw=point.planned_grid_export_kw,
        actual_grid_import_kw=point.actual_grid_import_kw,
        actual_grid_export_kw=point.actual_grid_export_kw,
        requested_storage_kw=point.requested_storage_kw,
        available_charge_kw=point.available_charge_kw,
        available_discharge_kw=point.available_discharge_kw,
        physical_min_kw=point.physical_min_kw,
        physical_max_kw=point.physical_max_kw,
        terminal_min_kw=point.terminal_min_kw,
        terminal_max_kw=point.terminal_max_kw,
        plan_storage_deviation_kw=point.plan_storage_deviation_kw,
        plan_grid_deviation_kw=point.plan_grid_deviation_kw,
        business_target_deviation_kw=point.business_target_deviation_kw,
    )
    return ExecutionPointRecord(
        plan_id=plan_id,
        asset_id=point.asset_id,
        ts=point.ts,
        planned_kw=point.planned_kw,
        actual_kw=point.actual_kw,
        planned_soc_percent=point.planned_soc_percent,
        actual_soc_percent=point.actual_soc_percent,
        status=point.status,
        reason_codes=point.reason_codes,
        commitment_deviation_kw=point.commitment_deviation_kw,
        terminal_soc_deviation_percent=point.terminal_soc_deviation_percent,
        evidence_source=ExecutionEvidenceSource.ACTUAL_EXECUTION_REPLAY,
        evidence=evidence,
        execution_mode=point.execution_mode,
    )


def _validate_96(values: list[object], name: str) -> None:
    if len(values) != POINTS_PER_DAY:
        raise ValueError(f"{name} must contain {POINTS_PER_DAY} points")
