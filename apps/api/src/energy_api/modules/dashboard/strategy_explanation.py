"""Deterministic explanations for a selected strategy interval."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

_EPSILON = 1e-9


class StrategyReasonEvidence(BaseModel):
    label: str
    value: float
    unit: Literal["kW", "%", "元/kWh"]


class StrategyReasonDetail(BaseModel):
    code: str
    title: str
    description: str
    priority: int
    evidence: list[StrategyReasonEvidence]


class StrategyDecisionLayer(BaseModel):
    level: Literal[1, 2, 3, 4]
    code: str
    title: str


class StrategyDayAheadExplanation(BaseModel):
    available: Literal[True] = True
    action: Literal["CHARGE", "DISCHARGE", "IDLE"]
    forecast_load_kw: float
    forecast_pv_kw: float
    tariff_price_yuan_per_kwh: float
    storage_power_kw: float
    planned_soc_start_percent: float
    planned_soc_end_percent: float
    grid_import_kw: float
    grid_export_kw: float
    pv_curtail_kw: float
    primary_reason: StrategyReasonDetail
    secondary_reasons: list[StrategyReasonDetail]


class StrategyExecutionExplanation(BaseModel):
    available: bool
    availability_reason: (
        Literal[
            "PENDING",
            "NO_PERSISTED_EVIDENCE",
            "PLAN_FOLLOW_COMPATIBILITY",
        ]
        | None
    )
    source: Literal[
        "ACTUAL_EXECUTION_REPLAY",
        "PLAN_FOLLOW_COMPATIBILITY",
        "LEGACY_UNKNOWN",
    ]
    action: Literal["CHARGE", "DISCHARGE", "IDLE"] | None
    actual_load_kw: float | None
    actual_pv_kw: float | None
    executed_storage_kw: float | None
    executed_soc_start_percent: float | None
    executed_soc_end_percent: float | None
    actual_grid_import_kw: float | None
    actual_grid_export_kw: float | None
    storage_deviation_kw: float | None
    grid_deviation_kw: float | None
    actual_net_load_kw: float | None
    requested_storage_kw: float | None
    physical_min_kw: float | None
    physical_max_kw: float | None
    terminal_min_kw: float | None
    terminal_max_kw: float | None
    business_target_deviation_kw: float | None
    baseline_layer: StrategyDecisionLayer
    adjustment_trigger_layer: StrategyDecisionLayer | None
    final_limiting_layer: StrategyDecisionLayer | None
    active_layers: list[StrategyDecisionLayer]
    execution_mode: str | None
    status: str | None
    primary_reason: StrategyReasonDetail | None
    secondary_reasons: list[StrategyReasonDetail]


class StrategyPointExplanation(BaseModel):
    park_id: str
    plan_id: str
    plan_version: int
    snapshot_id: str
    day: date
    slot_start: datetime
    slot_end: datetime
    interval_index: int
    day_status: Literal["HISTORY", "TODAY", "FUTURE"]
    selection_state: Literal["EXECUTED", "PENDING"]
    day_ahead: StrategyDayAheadExplanation
    execution: StrategyExecutionExplanation


@dataclass(frozen=True)
class DayAheadExplanationInput:
    reason_codes: list[str]
    forecast_load_kw: float
    forecast_pv_kw: float
    tariff_price_yuan_per_kwh: float
    storage_power_kw: float
    planned_soc_start_percent: float
    planned_soc_end_percent: float
    grid_import_kw: float
    grid_export_kw: float
    available_charge_kw: float
    available_discharge_kw: float
    pv_curtail_kw: float = 0.0
    export_limit_kw: float = 0.0


@dataclass(frozen=True)
class ExecutionExplanationInput:
    reason_codes: list[str]
    planned_kw: float
    executed_kw: float
    actual_load_kw: float
    actual_pv_kw: float
    actual_grid_import_kw: float
    actual_grid_export_kw: float
    requested_storage_kw: float
    physical_min_kw: float
    physical_max_kw: float
    terminal_min_kw: float
    terminal_max_kw: float
    plan_storage_deviation_kw: float
    plan_grid_deviation_kw: float
    actual_soc_start_percent: float
    actual_soc_end_percent: float
    execution_mode: str
    status: str
    business_target_deviation_kw: float = 0.0


_REASON_PRIORITY: dict[str, int] = {
    "FAULT_DERATE": 10,
    "SOC_BOUND": 20,
    "CAPACITY_LIMIT": 30,
    "EXPORT_LIMIT": 40,
    "TERMINAL_SOC_GUARD": 50,
    "TERMINAL_SOC": 50,
    "DAY_AHEAD_PLAN_DEVIATION": 60,
    "GRID_IMPORT_CAP_CORRECTION": 60,
    "HIGH_PRICE_DISCHARGE": 70,
    "LOW_PRICE_CHARGE": 70,
    "PV_SURPLUS_ABSORB": 70,
    "PLAN_FOLLOWED": 80,
    "NO_ACTION_LOW_SPREAD": 90,
}

_BASELINE_LAYER = StrategyDecisionLayer(
    level=4,
    code="DAY_AHEAD_STORAGE_PLAN_FOLLOWING",
    title="日前储能计划跟随层",
)
_LAYER_DEFINITIONS = {
    1: StrategyDecisionLayer(level=1, code="PHYSICAL_SAFETY", title="物理安全层"),
    2: StrategyDecisionLayer(level=2, code="BUSINESS_COMMITMENT", title="业务约束层"),
    3: StrategyDecisionLayer(level=3, code="TERMINAL_SOC", title="期末 SOC 层"),
}
_LAYER_REASON_CODES = {
    1: {"SOC_BOUND", "FAULT_DERATE", "PHYSICAL_POWER_BOUND"},
    2: {
        "GRID_IMPORT_CAP_CORRECTION",
        "DR_COMMITMENT_CORRECTION",
        "CORE_TARGET_UNREACHABLE",
    },
    3: {"TERMINAL_SOC", "TERMINAL_SOC_GUARD", "TERMINAL_SOC_UNREACHABLE"},
}


def explain_day_ahead(data: DayAheadExplanationInput) -> StrategyDayAheadExplanation:
    reasons = [_day_ahead_reason(code, data) for code in data.reason_codes]
    if not reasons:
        reasons = [_day_ahead_reason("PLAN_FOLLOWED", data)]
    reasons = _sort_reasons(reasons)
    return StrategyDayAheadExplanation(
        action=_action(data.storage_power_kw),
        forecast_load_kw=data.forecast_load_kw,
        forecast_pv_kw=data.forecast_pv_kw,
        tariff_price_yuan_per_kwh=data.tariff_price_yuan_per_kwh,
        storage_power_kw=data.storage_power_kw,
        planned_soc_start_percent=data.planned_soc_start_percent,
        planned_soc_end_percent=data.planned_soc_end_percent,
        grid_import_kw=data.grid_import_kw,
        grid_export_kw=data.grid_export_kw,
        pv_curtail_kw=data.pv_curtail_kw,
        primary_reason=reasons[0],
        secondary_reasons=reasons[1:],
    )


def explain_execution(data: ExecutionExplanationInput) -> StrategyExecutionExplanation:
    reasons = [_execution_reason(code, data) for code in data.reason_codes]
    if not reasons:
        reasons = [_execution_reason("PLAN_FOLLOWED", data)]
    reasons = _sort_reasons(reasons)
    adjustment_layer, final_layer, active_layers = _decision_layers(data)
    return StrategyExecutionExplanation(
        available=True,
        availability_reason=None,
        source="ACTUAL_EXECUTION_REPLAY",
        action=_action(data.executed_kw),
        actual_load_kw=data.actual_load_kw,
        actual_pv_kw=data.actual_pv_kw,
        executed_storage_kw=data.executed_kw,
        executed_soc_start_percent=data.actual_soc_start_percent,
        executed_soc_end_percent=data.actual_soc_end_percent,
        actual_grid_import_kw=data.actual_grid_import_kw,
        actual_grid_export_kw=data.actual_grid_export_kw,
        storage_deviation_kw=data.plan_storage_deviation_kw,
        grid_deviation_kw=data.plan_grid_deviation_kw,
        actual_net_load_kw=data.actual_load_kw - data.actual_pv_kw,
        requested_storage_kw=data.requested_storage_kw,
        physical_min_kw=data.physical_min_kw,
        physical_max_kw=data.physical_max_kw,
        terminal_min_kw=data.terminal_min_kw,
        terminal_max_kw=data.terminal_max_kw,
        business_target_deviation_kw=data.business_target_deviation_kw,
        baseline_layer=_BASELINE_LAYER,
        adjustment_trigger_layer=adjustment_layer,
        final_limiting_layer=final_layer,
        active_layers=active_layers,
        execution_mode=data.execution_mode,
        status=data.status,
        primary_reason=reasons[0],
        secondary_reasons=reasons[1:],
    )


def unavailable_execution(
    *,
    source: Literal["PLAN_FOLLOW_COMPATIBILITY", "LEGACY_UNKNOWN"],
    reason: Literal["PENDING", "NO_PERSISTED_EVIDENCE", "PLAN_FOLLOW_COMPATIBILITY"],
) -> StrategyExecutionExplanation:
    return StrategyExecutionExplanation(
        available=False,
        availability_reason=reason,
        source=source,
        action=None,
        actual_load_kw=None,
        actual_pv_kw=None,
        executed_storage_kw=None,
        executed_soc_start_percent=None,
        executed_soc_end_percent=None,
        actual_grid_import_kw=None,
        actual_grid_export_kw=None,
        storage_deviation_kw=None,
        grid_deviation_kw=None,
        actual_net_load_kw=None,
        requested_storage_kw=None,
        physical_min_kw=None,
        physical_max_kw=None,
        terminal_min_kw=None,
        terminal_max_kw=None,
        business_target_deviation_kw=None,
        baseline_layer=_BASELINE_LAYER,
        adjustment_trigger_layer=None,
        final_limiting_layer=None,
        active_layers=[],
        execution_mode=None,
        status=None,
        primary_reason=None,
        secondary_reasons=[],
    )


def _decision_layers(
    data: ExecutionExplanationInput,
) -> tuple[StrategyDecisionLayer | None, StrategyDecisionLayer | None, list[StrategyDecisionLayer]]:
    reason_codes = set(data.reason_codes)
    trigger_levels = {
        level
        for level, codes in _LAYER_REASON_CODES.items()
        if reason_codes.intersection(codes)
    }
    if (
        data.planned_kw < data.physical_min_kw - _EPSILON
        or data.planned_kw > data.physical_max_kw + _EPSILON
    ):
        trigger_levels.add(1)
    if (
        data.planned_kw < data.terminal_min_kw - _EPSILON
        or data.planned_kw > data.terminal_max_kw + _EPSILON
    ):
        trigger_levels.add(3)
    if abs(data.business_target_deviation_kw) > _EPSILON:
        trigger_levels.add(2)

    active_levels = set(trigger_levels)
    physical_limit_active = (
        abs(data.executed_kw - data.physical_min_kw) <= _EPSILON
        or abs(data.executed_kw - data.physical_max_kw) <= _EPSILON
    )
    terminal_limit_active = (
        abs(data.executed_kw - data.terminal_min_kw) <= _EPSILON
        or abs(data.executed_kw - data.terminal_max_kw) <= _EPSILON
    )
    if physical_limit_active:
        active_levels.add(1)
    if terminal_limit_active and 3 in trigger_levels:
        active_levels.add(3)

    active_layers = [_LAYER_DEFINITIONS[level] for level in sorted(active_levels)]
    if not trigger_levels or abs(data.executed_kw - data.planned_kw) <= _EPSILON:
        return None, None, active_layers

    trigger_layer = _LAYER_DEFINITIONS[min(trigger_levels)]
    final_level: int | None = None
    if physical_limit_active:
        final_level = 1
    elif terminal_limit_active and 3 in trigger_levels:
        final_level = 3
    elif 2 in trigger_levels:
        final_level = 2
    elif active_layers:
        final_level = active_layers[-1].level
    return trigger_layer, _LAYER_DEFINITIONS[final_level] if final_level else None, active_layers


def _day_ahead_reason(code: str, data: DayAheadExplanationInput) -> StrategyReasonDetail:
    if code in {
        "EXPORT_LIMIT",
        "CAPACITY_LIMIT",
        "FAULT_DERATE",
        "DEMAND_CAPACITY_CONTROL",
        "DEMAND_RESPONSE",
        "PV_CURTAILMENT",
    }:
        return _dedicated_day_ahead_reason(code, data)
    if code == "HIGH_PRICE_DISCHARGE":
        return StrategyReasonDetail(
            code=code,
            title="高价时段放电",
            description=(
                f"当前电价 {_price(data.tariff_price_yuan_per_kwh)} 元/kWh，"
                f"计划放电 {_kw(abs(data.storage_power_kw))} kW，以减少高价购电。"
            ),
            priority=_priority(code),
            evidence=[
                _evidence("当前电价", data.tariff_price_yuan_per_kwh, "元/kWh"),
                _evidence("计划储能功率", data.storage_power_kw, "kW"),
            ],
        )
    if code == "LOW_PRICE_CHARGE":
        return _simple_reason(
            code,
            "低价时段充电",
            (
                f"当前电价 {_price(data.tariff_price_yuan_per_kwh)} 元/kWh，"
                f"计划充电 {_kw(abs(data.storage_power_kw))} kW，以转移至低价时段用电。"
            ),
            [_evidence("当前电价", data.tariff_price_yuan_per_kwh, "元/kWh")],
        )
    if code == "PV_SURPLUS_ABSORB":
        return _simple_reason(
            code,
            "吸收光伏富余",
            (
                f"预测光伏 {_kw(data.forecast_pv_kw)} kW，"
                f"计划充电 {_kw(abs(data.storage_power_kw))} kW，优先吸收园区内的光伏富余。"
            ),
            [_evidence("预测光伏", data.forecast_pv_kw, "kW")],
        )
    if code == "SOC_BOUND":
        return _simple_reason(
            code,
            "受 SOC 边界约束",
            (
                f"计划 SOC 从 {_percent(data.planned_soc_start_percent)}% "
                f"变化至 {_percent(data.planned_soc_end_percent)}%，动作受储能 SOC 边界限制。"
            ),
            [_evidence("计划起始 SOC", data.planned_soc_start_percent, "%")],
        )
    if code in {"TERMINAL_SOC", "TERMINAL_SOC_GUARD"}:
        return _simple_reason(
            code,
            "满足期末 SOC 约束",
            (
                f"计划 SOC 从 {_percent(data.planned_soc_start_percent)}% "
                f"变化至 {_percent(data.planned_soc_end_percent)}%，"
                "为满足期末 SOC 目标保留调节空间。"
            ),
            [_evidence("计划结束 SOC", data.planned_soc_end_percent, "%")],
        )
    if code == "NO_ACTION_LOW_SPREAD":
        return _simple_reason(
            code,
            "价差不足保持待机",
            (
                f"当前计划储能功率为 {_kw(data.storage_power_kw)} kW，"
                "当前价差不足以覆盖储能运行代价，因此保持待机。"
            ),
            [_evidence("计划储能功率", data.storage_power_kw, "kW")],
        )
    if code == "PLAN_FOLLOWED":
        return _simple_reason(
            code,
            "按日前计划执行",
            f"计划储能功率为 {_kw(data.storage_power_kw)} kW，未触发额外约束，按日前计划执行。",
            [_evidence("计划储能功率", data.storage_power_kw, "kW")],
        )
    return _unknown_reason(code)


def _dedicated_day_ahead_reason(
    code: str, data: DayAheadExplanationInput
) -> StrategyReasonDetail:
    planned_absorption_kw = max(-data.storage_power_kw, 0.0)
    pv_surplus_kw = max(data.forecast_pv_kw - data.forecast_load_kw, 0.0)
    evidence = [
        _evidence("预测光伏", data.forecast_pv_kw, "kW"),
        _evidence("预测负荷", data.forecast_load_kw, "kW"),
        _evidence("储能计划吸收", planned_absorption_kw, "kW"),
        _evidence("计划上网", data.grid_export_kw, "kW"),
    ]
    if code == "PV_CURTAILMENT":
        return _simple_reason(
            code,
            "光伏弃光",
            (
                f"预测光伏 {_kw(data.forecast_pv_kw)} kW、预测负荷 "
                f"{_kw(data.forecast_load_kw)} kW，"
                f"形成光伏富余 {_kw(pv_surplus_kw)} kW；储能计划吸收 "
                f"{_kw(planned_absorption_kw)} kW，"
                f"计划上网 {_kw(data.grid_export_kw)} kW，计划弃光 {_kw(data.pv_curtail_kw)} kW。"
                "可用储能充电能力和上网通道无法继续消纳剩余光伏。"
            ),
            [*evidence, _evidence("计划弃光", data.pv_curtail_kw, "kW")],
        )
    if code == "EXPORT_LIMIT":
        return _simple_reason(
            code,
            "上网功率限制",
            (
                f"预测光伏富余 {_kw(pv_surplus_kw)} kW，计划上网 {_kw(data.grid_export_kw)} kW，"
                f"上网限值 {_kw(data.export_limit_kw)} kW；超出上网通道的部分由储能吸收或弃光。"
            ),
            [*evidence, _evidence("上网限值", data.export_limit_kw, "kW")],
        )
    if code == "CAPACITY_LIMIT":
        return _simple_reason(
            code,
            "容量或功率约束",
            (
                f"计划储能功率 {_kw(data.storage_power_kw)} kW，当前可用充电能力 "
                f"{_kw(data.available_charge_kw)} kW、可用放电能力 "
                f"{_kw(data.available_discharge_kw)} kW，"
                "动作受到设备容量或功率边界约束。"
            ),
            [
                *evidence,
                _evidence("可用充电能力", data.available_charge_kw, "kW"),
                _evidence("可用放电能力", data.available_discharge_kw, "kW"),
            ],
        )
    if code == "FAULT_DERATE":
        return _simple_reason(
            code,
            "设备降容",
            (
                f"当前可用充电能力 {_kw(data.available_charge_kw)} kW、可用放电能力 "
                f"{_kw(data.available_discharge_kw)} kW，设备可用能力低于额定运行范围，"
                "计划动作按降容能力执行。"
            ),
            [
                *evidence,
                _evidence("可用充电能力", data.available_charge_kw, "kW"),
                _evidence("可用放电能力", data.available_discharge_kw, "kW"),
            ],
        )
    if code == "DEMAND_CAPACITY_CONTROL":
        return _simple_reason(
            code,
            "需量与容量控制",
            (
                f"预测负荷 {_kw(data.forecast_load_kw)} kW、预测光伏 "
                f"{_kw(data.forecast_pv_kw)} kW，"
                f"计划储能功率 {_kw(data.storage_power_kw)} kW，用于降低并网需量或"
                "满足容量控制要求。"
            ),
            [*evidence, _evidence("计划储能功率", data.storage_power_kw, "kW")],
        )
    return _simple_reason(
        code,
        "需求响应执行",
        (
            f"当前计划储能功率 {_kw(data.storage_power_kw)} kW，配合预测负荷 "
            f"{_kw(data.forecast_load_kw)} kW和预测光伏 "
            f"{_kw(data.forecast_pv_kw)} kW执行需求响应承诺。"
        ),
        [*evidence, _evidence("计划储能功率", data.storage_power_kw, "kW")],
    )


def _execution_reason(code: str, data: ExecutionExplanationInput) -> StrategyReasonDetail:
    if code == "DAY_AHEAD_PLAN_DEVIATION":
        return _simple_reason(
            code,
            "前三层约束使计划发生偏离",
            (
                f"日前计划储能功率 {_kw(data.planned_kw)} kW，控制器请求 "
                f"{_kw(data.requested_storage_kw)} kW，"
                f"最终执行 {_kw(data.executed_kw)} kW；偏离来自物理安全、业务承诺或期末 SOC 约束，"
                f"实际净负荷为 {_kw(data.actual_load_kw - data.actual_pv_kw)} kW。"
            ),
            [
                _evidence("日前计划功率", data.planned_kw, "kW"),
                _evidence("请求功率", data.requested_storage_kw, "kW"),
                _evidence("执行功率", data.executed_kw, "kW"),
            ],
        )
    if code == "PLAN_FOLLOWED":
        return _simple_reason(
            code,
            "按日前储能计划执行",
            (
                f"日前计划储能功率 {_kw(data.planned_kw)} kW，实际执行 {_kw(data.executed_kw)} kW。"
                f"实测净负荷为 {_kw(data.actual_load_kw - data.actual_pv_kw)} kW，"
                "负荷和光伏偏差由电网吸收，未引起储能功率调整。"
            ),
            [
                _evidence("日前计划功率", data.planned_kw, "kW"),
                _evidence("实际执行功率", data.executed_kw, "kW"),
                _evidence("实测净负荷", data.actual_load_kw - data.actual_pv_kw, "kW"),
            ],
        )
    if code == "SOC_BOUND":
        return _simple_reason(
            code,
            "受 SOC 边界约束",
            (
                f"实际 SOC 从 {_percent(data.actual_soc_start_percent)}% "
                f"变化至 {_percent(data.actual_soc_end_percent)}%，"
                f"实际执行 {_kw(data.executed_kw)} kW，受 SOC 边界限制。"
            ),
            [
                _evidence("实际结束 SOC", data.actual_soc_end_percent, "%"),
                _evidence("实际执行功率", data.executed_kw, "kW"),
            ],
        )
    if code in {"TERMINAL_SOC_GUARD", "TERMINAL_SOC_UNREACHABLE"}:
        return _simple_reason(
            code,
            "保护期末 SOC 目标",
            (
                f"实际执行 {_kw(data.executed_kw)} kW，控制器优先保护期末 SOC 目标，"
                f"较计划偏差 {_kw(abs(data.plan_storage_deviation_kw))} kW。"
            ),
            [_evidence("储能功率偏差", data.plan_storage_deviation_kw, "kW")],
        )
    if code in {"GRID_IMPORT_CAP_CORRECTION", "DR_COMMITMENT_CORRECTION"}:
        return _simple_reason(
            code,
            "满足业务约束",
            f"实际购电 {_kw(data.actual_grid_import_kw)} kW，控制器优先满足已冻结的业务约束。",
            [_evidence("实际购电", data.actual_grid_import_kw, "kW")],
        )
    if code == "PLAN_FOLLOWED":
        return _simple_reason(
            code,
            "按日前计划执行",
            (
                f"实测负荷 {_kw(data.actual_load_kw)} kW、实测光伏 {_kw(data.actual_pv_kw)} kW，"
                f"实际执行 {_kw(data.executed_kw)} kW，与日前计划一致。"
            ),
            [_evidence("实际执行功率", data.executed_kw, "kW")],
        )
    return _unknown_reason(code)


def _simple_reason(
    code: str,
    title: str,
    description: str,
    evidence: list[StrategyReasonEvidence],
) -> StrategyReasonDetail:
    return StrategyReasonDetail(
        code=code,
        title=title,
        description=description,
        priority=_priority(code),
        evidence=evidence,
    )


def _unknown_reason(code: str) -> StrategyReasonDetail:
    return _simple_reason(
        code,
        "已记录的其他约束",
        f"后端记录原因码 {code}，当前版本没有更细的数值说明。",
        [],
    )


def _sort_reasons(reasons: list[StrategyReasonDetail]) -> list[StrategyReasonDetail]:
    return sorted(reasons, key=lambda item: (item.priority, item.code))


def _priority(code: str) -> int:
    return _REASON_PRIORITY.get(code, 100)


def _action(power_kw: float) -> Literal["CHARGE", "DISCHARGE", "IDLE"]:
    if power_kw > _EPSILON:
        return "DISCHARGE"
    if power_kw < -_EPSILON:
        return "CHARGE"
    return "IDLE"


def _evidence(
    label: str, value: float, unit: Literal["kW", "%", "元/kWh"]
) -> StrategyReasonEvidence:
    return StrategyReasonEvidence(label=label, value=value, unit=unit)


def _kw(value: float) -> str:
    return f"{value:.0f}"


def _percent(value: float) -> str:
    return f"{value:.1f}"


def _price(value: float) -> str:
    return f"{value:.3f}"
