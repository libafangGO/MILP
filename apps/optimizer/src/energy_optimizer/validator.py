"""独立约束校验器。

这里刻意不复用 Pyomo 模型中的表达式，按物理公式重新计算。
"""

from __future__ import annotations

from energy_core.timegrid import DELTA_T_HOURS, validate_day_grid
from energy_domain import DispatchPlan, ObjectiveProfile, SnapshotContent

_ABS_TOLERANCE = 1e-6


class DispatchValidationError(ValueError):
    """调度计划未通过物理约束校验。"""


def _tolerance(snapshot: SnapshotContent) -> float:
    rating_kw = max(
        snapshot.storage_spec.max_charge_kw,
        snapshot.storage_spec.max_discharge_kw,
        snapshot.grid_connection.capacity_kw,
        snapshot.grid_connection.export_limit_kw,
        max(snapshot.forecast_load_kw, default=0.0),
        max(snapshot.forecast_pv_kw, default=0.0),
        1.0,
    )
    return _ABS_TOLERANCE * rating_kw


def _close(actual: float, expected: float, tolerance: float) -> bool:
    return abs(actual - expected) <= tolerance


def validate_dispatch_plan(snapshot: SnapshotContent, plan: DispatchPlan) -> None:
    """校验计划满足阶段一优化契约。"""
    validate_day_grid([point.ts for point in plan.points])
    if [point.ts for point in plan.points] != snapshot.timestamps:
        raise DispatchValidationError("计划时点与快照时点不一致")

    tolerance = _tolerance(snapshot)
    spec = snapshot.storage_spec
    params = snapshot.parameters
    previous_energy_kwh = spec.energy_at(snapshot.initial_soc_percent)
    min_energy_kwh = spec.energy_at(spec.soc_min_percent)
    max_energy_kwh = spec.energy_at(spec.soc_max_percent)

    for index, point in enumerate(plan.points):
        da_charge_max = spec.max_charge_kw * (1.0 - params.dispatch_reserve_ratio)
        da_discharge_max = spec.max_discharge_kw * (1.0 - params.dispatch_reserve_ratio)
        charge_limit_kw = min(da_charge_max, snapshot.available_charge_kw[index])
        discharge_limit_kw = min(da_discharge_max, snapshot.available_discharge_kw[index])

        if point.charge_kw > charge_limit_kw + tolerance:
            raise DispatchValidationError(
                f"{point.ts.isoformat()} 日前充电功率上限：{point.charge_kw} > {charge_limit_kw}"
            )
        if point.discharge_kw > discharge_limit_kw + tolerance:
            raise DispatchValidationError(
                f"{point.ts.isoformat()} 日前放电功率上限："
                f"{point.discharge_kw} > {discharge_limit_kw}"
            )
        if point.charge_kw > tolerance and point.charge_kw + tolerance < params.min_charge_kw:
            raise DispatchValidationError(
                f"{point.ts.isoformat()} 充电功率低于最小充电功率："
                f"{point.charge_kw} < {params.min_charge_kw}"
            )
        if (
            point.discharge_kw > tolerance
            and point.discharge_kw + tolerance < params.min_discharge_kw
        ):
            raise DispatchValidationError(
                f"{point.ts.isoformat()} 放电功率低于最小放电功率："
                f"{point.discharge_kw} < {params.min_discharge_kw}"
            )
        if point.grid_import_kw > snapshot.grid_connection.capacity_kw + tolerance:
            raise DispatchValidationError(
                f"{point.ts.isoformat()} 购电功率超过变压器容量："
                f"{point.grid_import_kw} > {snapshot.grid_connection.capacity_kw}"
            )
        if point.grid_export_kw > snapshot.grid_connection.export_limit_kw + tolerance:
            raise DispatchValidationError(
                f"{point.ts.isoformat()} 上网功率超过限值："
                f"{point.grid_export_kw} > {snapshot.grid_connection.export_limit_kw}"
            )
        if _uses_demand_capacity(snapshot.parameters.objective_profile) and (
            snapshot.parameters.grid_import_cap_kw is not None
        ) and (
            point.grid_import_kw > snapshot.parameters.grid_import_cap_kw + tolerance
        ):
            raise DispatchValidationError(
                f"{point.ts.isoformat()} 购电功率超过策略容量上限："
                f"{point.grid_import_kw} > {snapshot.parameters.grid_import_cap_kw}"
            )
        if point.pv_curtail_kw > snapshot.forecast_pv_kw[index] + tolerance:
            raise DispatchValidationError(f"{point.ts.isoformat()} 弃光功率超过光伏出力")
        dr_limit_kw = _dr_limit_kw(snapshot, index)
        if point.dr_kw > dr_limit_kw + tolerance:
            raise DispatchValidationError(
                f"{point.ts.isoformat()} DR 功率超过上限：{point.dr_kw} > {dr_limit_kw}"
            )
        if point.charge_kw > tolerance and point.discharge_kw > tolerance:
            raise DispatchValidationError(f"{point.ts.isoformat()} 违反充放互斥")
        if point.grid_import_kw > tolerance and point.grid_export_kw > tolerance:
            raise DispatchValidationError(f"{point.ts.isoformat()} 同时购电与上网")

        left_kw = (
            point.grid_import_kw
            + snapshot.forecast_pv_kw[index]
            + point.discharge_kw
            + point.dr_kw
        )
        right_kw = (
            snapshot.forecast_load_kw[index]
            + point.charge_kw
            + point.grid_export_kw
            + point.pv_curtail_kw
        )
        if not _close(left_kw, right_kw, tolerance):
            raise DispatchValidationError(
                f"{point.ts.isoformat()} 功率平衡不成立：{left_kw} != {right_kw}"
            )

        expected_energy_kwh = (
            previous_energy_kwh
            + spec.eta_charge * point.charge_kw * DELTA_T_HOURS
            - point.discharge_kw * DELTA_T_HOURS / spec.eta_discharge
        )
        actual_energy_kwh = spec.energy_at(point.planned_soc_percent)
        if not _close(actual_energy_kwh, expected_energy_kwh, tolerance):
            raise DispatchValidationError(
                f"{point.ts.isoformat()} SOC 演化不成立："
                f"{actual_energy_kwh} != {expected_energy_kwh}"
            )
        if actual_energy_kwh < min_energy_kwh - tolerance:
            raise DispatchValidationError(f"{point.ts.isoformat()} SOC 低于下限")
        if actual_energy_kwh > max_energy_kwh + tolerance:
            raise DispatchValidationError(f"{point.ts.isoformat()} SOC 高于上限")

        previous_energy_kwh = actual_energy_kwh

    initial_energy_kwh = spec.energy_at(snapshot.initial_soc_percent)
    terminal_tolerance_kwh = (
        spec.capacity_kwh * snapshot.parameters.terminal_soc_tolerance_percent / 100.0
    )
    if abs(previous_energy_kwh - initial_energy_kwh) > terminal_tolerance_kwh + tolerance:
        raise DispatchValidationError(
            f"期末 SOC 不满足约束：{previous_energy_kwh} 与初始 {initial_energy_kwh} 偏差过大"
        )

    if snapshot.parameters.dr_energy_kwh is not None:
        actual_dr_energy_kwh = sum(point.dr_kw * DELTA_T_HOURS for point in plan.points)
        if not _close(actual_dr_energy_kwh, snapshot.parameters.dr_energy_kwh, tolerance):
            raise DispatchValidationError(
                f"DR 电量不满足约束：{actual_dr_energy_kwh} != {snapshot.parameters.dr_energy_kwh}"
            )


def _dr_limit_kw(snapshot: SnapshotContent, index: int) -> float:
    params = snapshot.parameters
    if params.objective_profile not in {
        ObjectiveProfile.DEMAND_RESPONSE,
        ObjectiveProfile.COMPREHENSIVE_VALUE,
    }:
        return 0.0
    if params.dr_max_kw is None or params.dr_start_time is None or params.dr_end_time is None:
        return 0.0
    value = snapshot.timestamps[index].hour * 60 + snapshot.timestamps[index].minute
    start = _parse_hhmm(params.dr_start_time)
    end = _parse_hhmm(params.dr_end_time)
    spans_midnight = start > end and (value >= start or value < end)
    within_same_day = start < end and start <= value < end
    if start == end or within_same_day or spans_midnight:
        return params.dr_max_kw
    return 0.0


def _uses_demand_capacity(objective_profile: ObjectiveProfile) -> bool:
    return objective_profile in {
        ObjectiveProfile.DEMAND_CAPACITY_CONTROL,
        ObjectiveProfile.COMPREHENSIVE_VALUE,
    }


def _parse_hhmm(value: str) -> int:
    hour_text, minute_text = value.split(":", maxsplit=1)
    return int(hour_text) * 60 + int(minute_text)
