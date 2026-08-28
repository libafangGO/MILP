"""适用于日前和日内的可变时域储能 MILP 约束内核。"""

from __future__ import annotations

from dataclasses import dataclass

import pyomo.environ as pyo  # type: ignore[import-untyped]

from energy_core.timegrid import DELTA_T_HOURS
from energy_domain import GridConnection, StorageOperatingState, StorageSpec


@dataclass(frozen=True)
class DispatchHorizonInput:
    """构建单储能调度时域模型所需的已冻结数值。"""

    forecast_load_kw: list[float]
    forecast_pv_kw: list[float]
    tariff_price_yuan_per_kwh: list[float]
    export_price_yuan_per_kwh: float
    storage_spec: StorageSpec
    grid_connection: GridConnection
    initial_soc_percent: float
    charge_limits_kw: list[float]
    discharge_limits_kw: list[float]
    min_charge_kw: float
    min_discharge_kw: float
    previous_storage_state: StorageOperatingState
    terminal_target_soc_percent: float
    terminal_tolerance_percent: float
    dr_limits_kw: list[float]
    dr_energy_kwh: float | None
    grid_import_cap_kw: float | None
    demand_price_yuan_per_kw_day: float | None
    realized_grid_import_peak_kw: float = 0.0
    charge_start_cost_yuan_per_start: float = 0.0
    discharge_start_cost_yuan_per_start: float = 0.0
    degradation_cost_per_kwh: float = 0.0
    dr_execution_cost_yuan_per_kwh: float = 0.0
    day_ahead_storage_power_kw: list[float] | None = None
    day_ahead_deviation_penalty_yuan_per_kwh: float = 0.0

    def __post_init__(self) -> None:
        horizon_length = len(self.forecast_load_kw)
        series = {
            "forecast_pv_kw": self.forecast_pv_kw,
            "tariff_price_yuan_per_kwh": self.tariff_price_yuan_per_kwh,
            "charge_limits_kw": self.charge_limits_kw,
            "discharge_limits_kw": self.discharge_limits_kw,
            "dr_limits_kw": self.dr_limits_kw,
        }
        if horizon_length < 1:
            raise ValueError("调度时域至少需要一个时点")
        if any(len(values) != horizon_length for values in series.values()):
            raise ValueError("调度时域输入序列长度必须一致")
        if self.day_ahead_storage_power_kw is not None and (
            len(self.day_ahead_storage_power_kw) != horizon_length
        ):
            raise ValueError("日前参考功率长度必须与调度时域一致")


def _build_horizon_model(input_data: DispatchHorizonInput) -> pyo.ConcreteModel:
    """仅用冻结输入构建 MILP；调用者负责求解、抽取和独立校验。"""
    spec = input_data.storage_spec
    horizon_length = len(input_data.forecast_load_kw)
    min_energy_kwh = spec.energy_at(spec.soc_min_percent)
    max_energy_kwh = spec.energy_at(spec.soc_max_percent)
    initial_energy_kwh = spec.energy_at(input_data.initial_soc_percent)
    terminal_target_energy_kwh = spec.energy_at(input_data.terminal_target_soc_percent)
    terminal_tolerance_kwh = spec.capacity_kwh * input_data.terminal_tolerance_percent / 100.0

    model = pyo.ConcreteModel()
    model.t = pyo.RangeSet(0, horizon_length - 1)
    model.grid_import_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=(0.0, input_data.grid_connection.capacity_kw),
    )
    model.grid_export_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=(0.0, input_data.grid_connection.export_limit_kw),
    )
    model.charge_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=lambda _model, t: (0.0, input_data.charge_limits_kw[t]),
    )
    model.discharge_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=lambda _model, t: (0.0, input_data.discharge_limits_kw[t]),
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
        bounds=lambda _model, t: (0.0, input_data.forecast_pv_kw[t]),
    )
    model.dr_kw = pyo.Var(
        model.t,
        domain=pyo.NonNegativeReals,
        bounds=lambda _model, t: (0.0, input_data.dr_limits_kw[t]),
    )

    model.power_balance = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.grid_import_kw[t]
            + input_data.forecast_pv_kw[t]
            + model_ref.discharge_kw[t]
            + model_ref.dr_kw[t]
            == input_data.forecast_load_kw[t]
            + model_ref.charge_kw[t]
            + model_ref.grid_export_kw[t]
            + model_ref.pv_curtail_kw[t]
        ),
    )
    model.soc_evolution = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.energy_kwh[t]
            == (initial_energy_kwh if t == 0 else model_ref.energy_kwh[t - 1])
            + spec.eta_charge * model_ref.charge_kw[t] * DELTA_T_HOURS
            - model_ref.discharge_kw[t] * DELTA_T_HOURS / spec.eta_discharge
        ),
    )
    model.storage_state = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: (
            model_ref.charge_on[t] + model_ref.discharge_on[t] + model_ref.idle_on[t] == 1
        ),
    )
    model.charge_minimum = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: model_ref.charge_kw[t]
        >= input_data.min_charge_kw * model_ref.charge_on[t],
    )
    model.charge_maximum = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: model_ref.charge_kw[t]
        <= input_data.charge_limits_kw[t] * model_ref.charge_on[t],
    )
    model.discharge_minimum = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: model_ref.discharge_kw[t]
        >= input_data.min_discharge_kw * model_ref.discharge_on[t],
    )
    model.discharge_maximum = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: model_ref.discharge_kw[t]
        <= input_data.discharge_limits_kw[t] * model_ref.discharge_on[t],
    )

    previous_charge_on = int(input_data.previous_storage_state is StorageOperatingState.CHARGE)
    previous_discharge_on = int(
        input_data.previous_storage_state is StorageOperatingState.DISCHARGE
    )
    model.charge_start_initial_lower = pyo.Constraint(
        expr=model.charge_start[0] >= model.charge_on[0] - previous_charge_on
    )
    model.charge_start_initial_current_upper = pyo.Constraint(
        expr=model.charge_start[0] <= model.charge_on[0]
    )
    model.charge_start_initial_previous_upper = pyo.Constraint(
        expr=model.charge_start[0] <= 1 - previous_charge_on
    )
    model.discharge_start_initial_lower = pyo.Constraint(
        expr=model.discharge_start[0] >= model.discharge_on[0] - previous_discharge_on
    )
    model.discharge_start_initial_current_upper = pyo.Constraint(
        expr=model.discharge_start[0] <= model.discharge_on[0]
    )
    model.discharge_start_initial_previous_upper = pyo.Constraint(
        expr=model.discharge_start[0] <= 1 - previous_discharge_on
    )
    if horizon_length > 1:
        transition_t = pyo.RangeSet(1, horizon_length - 1)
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
            rule=lambda model_ref, t: (
                model_ref.discharge_start[t] <= 1 - model_ref.discharge_on[t - 1]
            ),
        )
    model.import_mutex = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: model_ref.grid_import_kw[t]
        <= input_data.grid_connection.capacity_kw * model_ref.grid_mode[t],
    )
    model.export_mutex = pyo.Constraint(
        model.t,
        rule=lambda model_ref, t: model_ref.grid_export_kw[t]
        <= input_data.grid_connection.export_limit_kw * (1 - model_ref.grid_mode[t]),
    )
    if input_data.grid_import_cap_kw is not None:
        model.grid_import_cap = pyo.Constraint(
            model.t,
            rule=lambda model_ref, t: model_ref.grid_import_kw[t]
            <= input_data.grid_import_cap_kw,
        )
    if input_data.demand_price_yuan_per_kw_day is not None:
        model.peak_import_kw = pyo.Var(domain=pyo.NonNegativeReals)
        model.realized_peak = pyo.Constraint(
            expr=model.peak_import_kw >= input_data.realized_grid_import_peak_kw
        )
        model.peak_import_definition = pyo.Constraint(
            model.t,
            rule=lambda model_ref, t: model_ref.peak_import_kw >= model_ref.grid_import_kw[t],
        )
    if input_data.dr_energy_kwh is not None:
        model.dr_energy = pyo.Constraint(
            expr=sum(model.dr_kw[t] * DELTA_T_HOURS for t in model.t) == input_data.dr_energy_kwh
        )
    model.terminal_soc_low = pyo.Constraint(
        expr=model.energy_kwh[horizon_length - 1]
        >= terminal_target_energy_kwh - terminal_tolerance_kwh
    )
    model.terminal_soc_high = pyo.Constraint(
        expr=model.energy_kwh[horizon_length - 1]
        <= terminal_target_energy_kwh + terminal_tolerance_kwh
    )

    objective = sum(
        (
            input_data.tariff_price_yuan_per_kwh[t] * model.grid_import_kw[t]
            - input_data.export_price_yuan_per_kwh * model.grid_export_kw[t]
            + input_data.degradation_cost_per_kwh * (model.charge_kw[t] + model.discharge_kw[t])
            + input_data.dr_execution_cost_yuan_per_kwh * model.dr_kw[t]
        )
        * DELTA_T_HOURS
        for t in model.t
    )
    objective += (input_data.demand_price_yuan_per_kw_day or 0.0) * getattr(
        model, "peak_import_kw", 0.0
    )
    objective += input_data.charge_start_cost_yuan_per_start * sum(
        model.charge_start[t] for t in model.t
    )
    objective += input_data.discharge_start_cost_yuan_per_start * sum(
        model.discharge_start[t] for t in model.t
    )
    if input_data.day_ahead_storage_power_kw is not None:
        model.da_deviation_abs_kw = pyo.Var(model.t, domain=pyo.NonNegativeReals)
        model.da_deviation_positive = pyo.Constraint(
            model.t,
            rule=lambda model_ref, t: model_ref.da_deviation_abs_kw[t]
            >= model_ref.discharge_kw[t]
            - model_ref.charge_kw[t]
            - input_data.day_ahead_storage_power_kw[t],
        )
        model.da_deviation_negative = pyo.Constraint(
            model.t,
            rule=lambda model_ref, t: model_ref.da_deviation_abs_kw[t]
            >= input_data.day_ahead_storage_power_kw[t]
            - (model_ref.discharge_kw[t] - model_ref.charge_kw[t]),
        )
        objective += input_data.day_ahead_deviation_penalty_yuan_per_kwh * sum(
            model.da_deviation_abs_kw[t] * DELTA_T_HOURS for t in model.t
        )
    model.objective = pyo.Objective(expr=objective, sense=pyo.minimize)
    return model
