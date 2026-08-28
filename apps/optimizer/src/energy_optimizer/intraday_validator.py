"""日内滚动提案的独立物理约束校验。"""

from __future__ import annotations

from energy_core.timegrid import DELTA_T_HOURS
from energy_domain import (
    IntradayDispatchProposal,
    IntradaySnapshotContent,
    ObjectiveProfile,
)

_ABS_TOLERANCE = 1e-6


class IntradayDispatchValidationError(ValueError):
    """日内滚动提案不满足快照约束。"""


def validate_intraday_proposal(
    snapshot: IntradaySnapshotContent,
    proposal: IntradayDispatchProposal,
) -> None:
    if [point.ts for point in proposal.points] != snapshot.timestamps:
        raise IntradayDispatchValidationError("日内提案时点与快照时点不一致")

    tolerance = _tolerance(snapshot)
    spec = snapshot.storage_spec
    params = snapshot.day_ahead_parameters
    previous_energy_kwh = spec.energy_at(snapshot.current_soc_percent)
    min_energy_kwh = spec.energy_at(spec.soc_min_percent)
    max_energy_kwh = spec.energy_at(spec.soc_max_percent)
    intraday_charge_max = spec.max_charge_kw * (1.0 - snapshot.parameters.intraday_reserve_ratio)
    intraday_discharge_max = spec.max_discharge_kw * (
        1.0 - snapshot.parameters.intraday_reserve_ratio
    )

    for index, point in enumerate(proposal.points):
        charge_limit_kw = min(intraday_charge_max, snapshot.available_charge_kw[index])
        discharge_limit_kw = min(
            intraday_discharge_max,
            snapshot.available_discharge_kw[index],
        )
        if point.charge_kw > charge_limit_kw + tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 日内充电功率超过上限")
        if point.discharge_kw > discharge_limit_kw + tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 日内放电功率超过上限")
        if 0.0 < point.charge_kw < params.min_charge_kw - tolerance:
            raise IntradayDispatchValidationError(
                f"{point.ts.isoformat()} 充电功率低于最小调度功率"
            )
        if 0.0 < point.discharge_kw < params.min_discharge_kw - tolerance:
            raise IntradayDispatchValidationError(
                f"{point.ts.isoformat()} 放电功率低于最小调度功率"
            )
        if point.charge_kw > tolerance and point.discharge_kw > tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 违反充放电互斥")
        if point.grid_import_kw > snapshot.grid_connection.capacity_kw + tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 购电功率超过并网容量")
        if point.grid_export_kw > snapshot.grid_connection.export_limit_kw + tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 上网功率超过限值")
        if point.grid_import_kw > tolerance and point.grid_export_kw > tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 同时购电和上网")
        if _uses_demand_capacity(params.objective_profile) and (
            params.grid_import_cap_kw is not None
            and point.grid_import_kw > params.grid_import_cap_kw + tolerance
        ):
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 购电功率超过策略上限")
        if point.pv_curtail_kw > snapshot.forecast_pv_kw[index] + tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 弃光功率超过预测光伏")
        if point.dr_kw > _dr_limit_kw(snapshot, index) + tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} DR 功率超过上限")

        supplied_kw = (
            point.grid_import_kw
            + snapshot.forecast_pv_kw[index]
            + point.discharge_kw
            + point.dr_kw
        )
        consumed_kw = (
            snapshot.forecast_load_kw[index]
            + point.charge_kw
            + point.grid_export_kw
            + point.pv_curtail_kw
        )
        if abs(supplied_kw - consumed_kw) > tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 功率平衡不成立")

        expected_energy_kwh = (
            previous_energy_kwh
            + spec.eta_charge * point.charge_kw * DELTA_T_HOURS
            - point.discharge_kw * DELTA_T_HOURS / spec.eta_discharge
        )
        actual_energy_kwh = spec.energy_at(point.planned_soc_percent)
        if abs(actual_energy_kwh - expected_energy_kwh) > tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} SOC 演化不成立")
        if actual_energy_kwh < min_energy_kwh - tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} SOC 低于下限")
        if actual_energy_kwh > max_energy_kwh + tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} SOC 超过上限")
        expected_deviation_kw = abs(
            point.storage_power_kw - snapshot.day_ahead_storage_power_kw[index]
        )
        if abs(point.day_ahead_deviation_kw - expected_deviation_kw) > tolerance:
            raise IntradayDispatchValidationError(f"{point.ts.isoformat()} 日前偏差计算不成立")
        previous_energy_kwh = actual_energy_kwh

    terminal_energy_kwh = spec.energy_at(snapshot.execution_commitments.terminal_soc_target_percent)
    terminal_tolerance_kwh = (
        spec.capacity_kwh * snapshot.execution_commitments.terminal_soc_tolerance_percent / 100.0
    )
    if abs(previous_energy_kwh - terminal_energy_kwh) > terminal_tolerance_kwh + tolerance:
        raise IntradayDispatchValidationError("日内期末 SOC 不满足日前承诺")
    if snapshot.day_ahead_parameters.dr_energy_kwh is not None:
        actual_dr_energy_kwh = sum(point.dr_kw * DELTA_T_HOURS for point in proposal.points)
        if abs(actual_dr_energy_kwh - snapshot.remaining_dr_energy_kwh) > tolerance:
            raise IntradayDispatchValidationError("日内剩余 DR 电量不满足约束")


def _tolerance(snapshot: IntradaySnapshotContent) -> float:
    return _ABS_TOLERANCE * max(
        snapshot.storage_spec.max_charge_kw,
        snapshot.storage_spec.max_discharge_kw,
        snapshot.grid_connection.capacity_kw,
        snapshot.grid_connection.export_limit_kw,
        max(snapshot.forecast_load_kw, default=0.0),
        max(snapshot.forecast_pv_kw, default=0.0),
        1.0,
    )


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


def _uses_demand_capacity(profile: ObjectiveProfile) -> bool:
    return profile in {
        ObjectiveProfile.DEMAND_CAPACITY_CONTROL,
        ObjectiveProfile.COMPREHENSIVE_VALUE,
    }


def _parse_hhmm(value: str) -> int:
    hour_text, minute_text = value.split(":", maxsplit=1)
    return int(hour_text) * 60 + int(minute_text)
