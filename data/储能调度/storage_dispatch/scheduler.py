from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .optimizer import optimize_dispatch_dp, propagate_soc_with_efficiency_curve
from .simulation import SimData, build_simulation_data
from .tariff import POINTS_PER_DAY, build_tariff_catalog, get_tariff_or_default


@dataclass
class BatteryParams:
    capacity_kwh: float = 2200.0
    pmax_kw: float = 900.0
    preferred_operating_ratio: float = 0.6
    max_continuous_ratio: float = 0.85
    reserve_margin_ratio: float = 0.08
    min_operating_ratio: float = 0.10
    soc_min_ratio: float = 0.1
    soc_max_ratio: float = 0.95
    soc_init_ratio: float = 0.5
    eta_c: float = 0.95
    eta_d: float = 0.95
    efficiency_breakpoints: tuple[float, ...] = (0.0, 0.30, 0.65, 1.0)
    charge_efficiency_curve: tuple[float, ...] = (0.92, 0.955, 0.94)
    discharge_efficiency_curve: tuple[float, ...] = (0.91, 0.95, 0.935)
    degradation_cost_charge_curve: tuple[float, ...] = (0.004, 0.010, 0.020)
    degradation_cost_discharge_curve: tuple[float, ...] = (0.005, 0.012, 0.024)
    switch_cost: float = 12.0
    throughput_cost: float = 0.018
    dt_h: float = 0.25
    ramp_cost: float = 0.02


def _normalize_profile(values: list[float] | np.ndarray, *, minimum: float = 0.0) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.shape != (POINTS_PER_DAY,):
        raise ValueError(f"曲线长度必须为{POINTS_PER_DAY}个点。")
    return np.clip(arr, minimum, None)


def _build_power_bounds(
    price: np.ndarray,
    load_kw: np.ndarray,
    pv_kw: np.ndarray,
    pmax_kw: float,
    allow_flat_discharge: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    unique_prices = np.unique(np.round(price, 4))
    valley_price = float(unique_prices[0])
    peak_price = float(unique_prices[-2] if unique_prices.size >= 2 else unique_prices[-1])
    valley_mask = price <= valley_price + 1e-6
    peak_mask = price >= peak_price - 1e-6
    pv_surplus = np.maximum(pv_kw - load_kw, 0.0)

    min_power = -np.minimum(pmax_kw, pv_surplus)
    max_power = np.zeros_like(price, dtype=float)

    min_power[valley_mask] = -pmax_kw
    if allow_flat_discharge:
        max_power = np.where(
            valley_mask,
            0.0,
            np.minimum(pmax_kw, np.maximum(load_kw - pv_kw, 0.0)),
        )
    else:
        max_power = np.where(
            peak_mask,
            np.minimum(pmax_kw, np.maximum(load_kw - pv_kw, 0.0) + 0.5 * pmax_kw),
            0.0,
        )

    return min_power, max_power


def _build_bms_power_limits(reference_soc_kwh: np.ndarray, pmax_kw: float, capacity_kwh: float) -> tuple[np.ndarray, np.ndarray]:
    soc_ratio = np.clip(np.asarray(reference_soc_kwh, dtype=float) / capacity_kwh, 0.0, 1.0)
    charge_limit = np.full(soc_ratio.shape, pmax_kw, dtype=float)
    discharge_limit = np.full(soc_ratio.shape, pmax_kw, dtype=float)

    charge_limit = np.where(soc_ratio >= 0.94, 0.18 * pmax_kw, charge_limit)
    charge_limit = np.where((soc_ratio >= 0.90) & (soc_ratio < 0.94), 0.35 * pmax_kw, charge_limit)
    charge_limit = np.where((soc_ratio >= 0.84) & (soc_ratio < 0.90), 0.60 * pmax_kw, charge_limit)

    discharge_limit = np.where(soc_ratio <= 0.11, 0.18 * pmax_kw, discharge_limit)
    discharge_limit = np.where((soc_ratio > 0.11) & (soc_ratio <= 0.16), 0.35 * pmax_kw, discharge_limit)
    discharge_limit = np.where((soc_ratio > 0.16) & (soc_ratio <= 0.22), 0.60 * pmax_kw, discharge_limit)
    return charge_limit, discharge_limit


def _apply_bms_limits(
    min_power: np.ndarray,
    max_power: np.ndarray,
    charge_limit_kw: np.ndarray,
    discharge_limit_kw: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    limited_min = np.maximum(min_power, -np.asarray(charge_limit_kw, dtype=float))
    limited_max = np.minimum(max_power, np.asarray(discharge_limit_kw, dtype=float))
    return limited_min, limited_max


def _build_ramp_controls(price: np.ndarray, pv_kw: np.ndarray, load_kw: np.ndarray, pmax_kw: float) -> tuple[np.ndarray, np.ndarray]:
    valley_price = float(np.min(price))
    valley_mask = price <= valley_price + 1e-6
    no_pv_mask = pv_kw <= np.maximum(80.0, 0.15 * np.maximum(load_kw, 1.0))

    ramp_cost = np.full(price.shape, 0.008, dtype=float)
    ramp_limit = np.full(price.shape, 520.0, dtype=float)

    ramp_cost = np.where(valley_mask & no_pv_mask, 0.03, ramp_cost)
    ramp_limit = np.where(valley_mask & no_pv_mask, 360.0, ramp_limit)

    ramp_cost = np.where(valley_mask & ~no_pv_mask, 0.018, ramp_cost)
    ramp_limit = np.where(valley_mask & ~no_pv_mask, 300.0, ramp_limit)

    return ramp_cost, ramp_limit


def _classify_pv_deviation(pv_da: float, pv_actual: float) -> tuple[int, float]:
    if pv_da < 120.0:
        return 0, 0.0
    denom = max(pv_da, 120.0)
    dev = abs(pv_actual - pv_da) / denom
    if dev < 0.10:
        return 0, dev
    if dev < 0.25:
        return 1, dev
    if dev < 0.50:
        return 2, dev
    return 3, dev


def _signed_pv_deviation_ratio(pv_da: float, pv_actual: float) -> float:
    if pv_da < 120.0:
        return 0.0
    denom = max(pv_da, 120.0)
    return (pv_actual - pv_da) / denom


def _detect_future_pv_surge(
    load_kw: np.ndarray,
    pv_kw: np.ndarray,
    dt_h: float,
    capacity_kwh: float,
) -> tuple[bool, float, int]:
    future_h = min(load_kw.size, 17)
    if future_h <= 1:
        return False, 0.0, 0

    future_surplus_kw = np.maximum(pv_kw[1:future_h] - load_kw[1:future_h], 0.0)
    if future_surplus_kw.size == 0:
        return False, 0.0, 0

    surplus_energy_kwh = float(np.sum(future_surplus_kw) * dt_h)
    max_surplus_kw = float(np.max(future_surplus_kw))
    significant = (surplus_energy_kwh >= 0.12 * capacity_kwh) or (max_surplus_kw >= 250.0)
    if not significant:
        return False, 0.0, 0

    first_idx = int(np.argmax(future_surplus_kw > 120.0)) + 1
    if not np.any(future_surplus_kw > 120.0):
        first_idx = 1
    desired_space_kwh = min(0.25 * capacity_kwh, surplus_energy_kwh * 0.85)
    return True, desired_space_kwh, first_idx


def _build_short_term_confidence(horizon: int, level: int, *, signal: str) -> np.ndarray:
    if horizon <= 0:
        return np.zeros(0, dtype=float)

    steps = np.arange(horizon, dtype=float)
    hours_ahead = steps * 0.25

    if signal == "pv":
        near_conf = {0: 0.88, 1: 0.90, 2: 0.93, 3: 0.95}[level]
        far_conf = {0: 0.38, 1: 0.46, 2: 0.56, 3: 0.62}[level]
    else:
        near_conf = {0: 0.84, 1: 0.87, 2: 0.90, 3: 0.92}[level]
        far_conf = {0: 0.45, 1: 0.52, 2: 0.60, 3: 0.66}[level]

    decay = np.exp(-hours_ahead / 1.6)
    confidence = far_conf + (near_conf - far_conf) * decay
    confidence[0] = min(0.96, near_conf)
    return np.clip(confidence, 0.25, 0.98)


def _apply_action(
    soc_kwh: float,
    p_cmd_kw: float,
    load_kw: float,
    pv_kw: float,
    bp: BatteryParams,
) -> tuple[float, float, float]:
    available_pmax_kw = bp.pmax_kw * bp.max_continuous_ratio * (1.0 - bp.reserve_margin_ratio)
    soc_next = propagate_soc_with_efficiency_curve(
        soc_kwh=soc_kwh,
        p_cmd_kw=p_cmd_kw,
        dt_h=bp.dt_h,
        p_limit_kw=available_pmax_kw,
        eta_c=bp.eta_c,
        eta_d=bp.eta_d,
        efficiency_breakpoints=bp.efficiency_breakpoints,
        charge_efficiency_curve=bp.charge_efficiency_curve,
        discharge_efficiency_curve=bp.discharge_efficiency_curve,
    )

    soc_min = bp.soc_min_ratio * bp.capacity_kwh
    soc_max = bp.soc_max_ratio * bp.capacity_kwh
    soc_next = float(np.clip(soc_next, soc_min, soc_max))
    realized_delta = soc_next - soc_kwh

    if realized_delta >= 0:
        p_real = -(realized_delta / (bp.dt_h * bp.eta_c))
    else:
        p_real = -realized_delta * bp.eta_d / bp.dt_h

    grid_purchase_kw = max(load_kw - pv_kw - p_real, 0.0)
    return soc_next, p_real, grid_purchase_kw


def build_dispatch_case(
    seed: int = 7,
    tariff_key: str = "hangzhou",
    load_da_override: list[float] | np.ndarray | None = None,
    pv_da_override: list[float] | np.ndarray | None = None,
    load_actual_override: list[float] | np.ndarray | None = None,
    pv_actual_override: list[float] | np.ndarray | None = None,
) -> dict[str, Any]:
    sim: SimData = build_simulation_data(seed=seed)
    bp = BatteryParams()
    n = POINTS_PER_DAY
    continuous_pmax_kw = bp.pmax_kw * bp.max_continuous_ratio
    dispatchable_pmax_kw = continuous_pmax_kw * (1.0 - bp.reserve_margin_ratio)
    preferred_operating_power_kw = bp.pmax_kw * bp.preferred_operating_ratio
    min_operating_power_kw = bp.pmax_kw * bp.min_operating_ratio
    operating_band_cost = 0.028
    tariff_name, tariff_info = get_tariff_or_default(tariff_key)
    all_tariffs = build_tariff_catalog()
    selected_price = np.array(tariff_info["price"], dtype=float)
    soc_min = bp.soc_min_ratio * bp.capacity_kwh
    soc_max = bp.soc_max_ratio * bp.capacity_kwh
    soc_init = bp.soc_init_ratio * bp.capacity_kwh

    if load_da_override is not None:
        sim.load_da = _normalize_profile(load_da_override, minimum=50.0)
    if pv_da_override is not None:
        sim.pv_da = _normalize_profile(pv_da_override, minimum=0.0)
    if load_actual_override is not None:
        sim.load_actual = _normalize_profile(load_actual_override, minimum=50.0)
    if pv_actual_override is not None:
        sim.pv_actual = _normalize_profile(pv_actual_override, minimum=0.0)

    da_min_power, da_max_power = _build_power_bounds(
        selected_price, sim.load_da, sim.pv_da, dispatchable_pmax_kw, allow_flat_discharge=False
    )
    da_ramp_cost, da_ramp_limit = _build_ramp_controls(selected_price, sim.pv_da, sim.load_da, dispatchable_pmax_kw)

    # 1) 日前计划（基于日前预测）
    da_result_seed = optimize_dispatch_dp(
        load_kw=sim.load_da,
        pv_kw=sim.pv_da,
        price_yuan_per_kwh=selected_price,
        init_soc_kwh=soc_init,
        soc_min_kwh=soc_min,
        soc_max_kwh=soc_max,
        capacity_kwh=bp.capacity_kwh,
        pmax_kw=dispatchable_pmax_kw,
        prev_mode=0,
        dt_h=bp.dt_h,
        eta_c=bp.eta_c,
        eta_d=bp.eta_d,
        switch_cost=bp.switch_cost,
        throughput_cost=bp.throughput_cost,
        terminal_soc_target_kwh=soc_init,
        terminal_penalty=0.05,
        pmax_scale=1.0,
        power_levels=9,
        soc_levels=81,
        min_power_kw=da_min_power,
        max_power_kw=da_max_power,
        min_charge_power_kw=min_operating_power_kw,
        min_discharge_power_kw=min_operating_power_kw,
        target_charge_power_kw=preferred_operating_power_kw,
        target_discharge_power_kw=preferred_operating_power_kw,
        operating_band_cost=operating_band_cost,
        prev_power_kw=0.0,
        ramp_cost=da_ramp_cost,
        ramp_limit_kw=da_ramp_limit,
        efficiency_breakpoints=bp.efficiency_breakpoints,
        charge_efficiency_curve=bp.charge_efficiency_curve,
        discharge_efficiency_curve=bp.discharge_efficiency_curve,
        degradation_cost_charge_curve=bp.degradation_cost_charge_curve,
        degradation_cost_discharge_curve=bp.degradation_cost_discharge_curve,
        forbid_reverse_first_step=False,
    )
    da_charge_limit, da_discharge_limit = _build_bms_power_limits(
        da_result_seed.soc[:-1], dispatchable_pmax_kw, bp.capacity_kwh
    )
    da_min_power, da_max_power = _apply_bms_limits(da_min_power, da_max_power, da_charge_limit, da_discharge_limit)
    da_result = optimize_dispatch_dp(
        load_kw=sim.load_da,
        pv_kw=sim.pv_da,
        price_yuan_per_kwh=selected_price,
        init_soc_kwh=soc_init,
        soc_min_kwh=soc_min,
        soc_max_kwh=soc_max,
        capacity_kwh=bp.capacity_kwh,
        pmax_kw=dispatchable_pmax_kw,
        prev_mode=0,
        dt_h=bp.dt_h,
        eta_c=bp.eta_c,
        eta_d=bp.eta_d,
        switch_cost=bp.switch_cost,
        throughput_cost=bp.throughput_cost,
        terminal_soc_target_kwh=soc_init,
        terminal_penalty=0.05,
        pmax_scale=1.0,
        power_levels=9,
        soc_levels=81,
        min_power_kw=da_min_power,
        max_power_kw=da_max_power,
        min_charge_power_kw=min_operating_power_kw,
        min_discharge_power_kw=min_operating_power_kw,
        target_charge_power_kw=preferred_operating_power_kw,
        target_discharge_power_kw=preferred_operating_power_kw,
        operating_band_cost=operating_band_cost,
        prev_power_kw=0.0,
        ramp_cost=da_ramp_cost,
        ramp_limit_kw=da_ramp_limit,
        efficiency_breakpoints=bp.efficiency_breakpoints,
        charge_efficiency_curve=bp.charge_efficiency_curve,
        discharge_efficiency_curve=bp.discharge_efficiency_curve,
        degradation_cost_charge_curve=bp.degradation_cost_charge_curve,
        degradation_cost_discharge_curve=bp.degradation_cost_discharge_curve,
        forbid_reverse_first_step=False,
    )

    day_ahead_power = da_result.power
    day_ahead_soc = da_result.soc
    corridor_low = np.clip(day_ahead_soc - 0.05 * bp.capacity_kwh, soc_min, soc_max)
    corridor_high = np.clip(day_ahead_soc + 0.05 * bp.capacity_kwh, soc_min, soc_max)

    # 2) 基线：严格按日前计划执行（用于对比）
    baseline_soc = np.zeros(n + 1)
    baseline_soc[0] = soc_init
    baseline_power = np.zeros(n)
    baseline_grid = np.zeros(n)
    for t in range(n):
        soc_next, p_real, grid = _apply_action(
            baseline_soc[t], day_ahead_power[t], sim.load_actual[t], sim.pv_actual[t], bp
        )
        baseline_soc[t + 1] = soc_next
        baseline_power[t] = p_real
        baseline_grid[t] = grid

    # 3) 滚动优化+异常修正
    rolling_soc = np.zeros(n + 1)
    rolling_soc[0] = soc_init
    rolling_power = np.zeros(n)
    rolling_grid = np.zeros(n)
    level = np.zeros(n, dtype=int)
    deviation = np.zeros(n)
    strategy_text: list[str] = []
    short_pv_now = np.zeros(n)
    short_load_now = np.zeros(n)
    short_forecast_windows: list[dict[str, Any]] = []
    issued_mode = np.zeros(n, dtype=int)

    rng = np.random.default_rng(seed + 100)
    prev_mode = 0
    horizon = n  # 全天96点视角；每次仅优化剩余区间[t, 95]

    for t in range(n):
        lv, dev = _classify_pv_deviation(sim.pv_da[t], sim.pv_actual[t])
        signed_dev = _signed_pv_deviation_ratio(sim.pv_da[t], sim.pv_actual[t])
        pv_surge_now = signed_dev > 0
        level[t] = lv
        deviation[t] = dev

        # 全日视角下，过去[0, t-1]已执行锁定，不再优化；只优化剩余[t, 95]
        h = n - t
        idx = np.arange(t, t + h)
        w_da = {0: 0.30, 1: 0.15, 2: 0.05, 3: 0.0}[lv]
        pmax_scale = {0: 1.0, 1: 1.0, 2: 0.85, 3: (1.0 if pv_surge_now else 0.0)}[lv]
        terminal_penalty = {0: 0.18, 1: 0.12, 2: 0.06, 3: (0.04 if pv_surge_now else 0.0)}[lv]
        forbid_reverse = lv >= 2 and not pv_surge_now

        load_sigma = np.linspace(0.01, 0.05, h)
        pv_sigma = np.linspace(0.03, 0.18, h)
        load_st = np.clip(sim.load_actual[idx] * (1 + rng.normal(0, load_sigma)), 150, None)
        pv_st = np.clip(sim.pv_actual[idx] * (1 + rng.normal(0, pv_sigma)), 0, None)

        load_conf = _build_short_term_confidence(h, lv, signal="load")
        pv_conf = _build_short_term_confidence(h, lv, signal="pv")
        load_st_weight = np.clip(load_conf * (1 - w_da) + 0.05, 0.30, 0.98)
        pv_st_weight = np.clip(pv_conf * (1 - 0.7 * w_da) + 0.08, 0.35, 0.99)

        load_mix = load_st_weight * load_st + (1 - load_st_weight) * sim.load_da[idx]
        pv_mix = pv_st_weight * pv_st + (1 - pv_st_weight) * sim.pv_da[idx]
        # 当前点t已观测到真实值，作为优化锚点；其后点使用滚动融合预测
        load_mix[0] = sim.load_actual[t]
        pv_mix[0] = sim.pv_actual[t]
        future_surge, desired_space_kwh, first_surge_idx = _detect_future_pv_surge(
            load_mix, pv_mix, bp.dt_h, bp.capacity_kwh
        )
        roll_min_power, roll_max_power = _build_power_bounds(
            selected_price[idx],
            load_mix,
            pv_mix,
            dispatchable_pmax_kw * pmax_scale,
            allow_flat_discharge=(lv >= 2) or future_surge,
        )
        reference_soc_window = np.concatenate((
            [rolling_soc[t]],
            np.clip(day_ahead_soc[t + 1:t + h + 1], soc_min, soc_max),
        ))
        bms_charge_limit, bms_discharge_limit = _build_bms_power_limits(
            reference_soc_window[:-1], dispatchable_pmax_kw * pmax_scale, bp.capacity_kwh
        )
        roll_min_power, roll_max_power = _apply_bms_limits(
            roll_min_power, roll_max_power, bms_charge_limit, bms_discharge_limit
        )
        if pv_surge_now and lv == 3:
            roll_max_power = np.minimum(roll_max_power, 0.0)
        ramp_cost_arr, ramp_limit_arr = _build_ramp_controls(
            selected_price[idx], pv_mix, load_mix, dispatchable_pmax_kw * pmax_scale
        )

        short_load_now[t] = float(load_mix[0])
        short_pv_now[t] = float(pv_mix[0])

        corridor_margin = {0: 0.01, 1: 0.03, 2: 0.08, 3: 0.20}[lv] * bp.capacity_kwh
        roll_soc_low = np.clip(corridor_low[t:t + h + 1] - corridor_margin, soc_min, soc_max)
        roll_soc_high = np.clip(corridor_high[t:t + h + 1] + corridor_margin, soc_min, soc_max)
        roll_soc_low[0] = rolling_soc[t]
        roll_soc_high[0] = rolling_soc[t]

        soc_target = day_ahead_soc[t + h]
        preferred_power = np.array(day_ahead_power[idx], dtype=float)
        power_deviation_cost = {0: 0.10, 1: 0.06, 2: 0.02, 3: (0.02 if pv_surge_now else 0.0)}[lv]
        current_surplus_kw = max(pv_mix[0] - load_mix[0], 0.0)
        charge_room_kw = max(0.0, (soc_max - rolling_soc[t]) / (bp.dt_h * bp.eta_c))
        surge_charge_kw = min(dispatchable_pmax_kw * max(pmax_scale, 0.0), current_surplus_kw, charge_room_kw)
        heuristic_space_target = 0.0

        if future_surge and desired_space_kwh > 0:
            release_kwh = min(desired_space_kwh, max(0.0, rolling_soc[t] - 0.45 * bp.capacity_kwh))
            if release_kwh > 0:
                roll_soc_low = np.clip(roll_soc_low - release_kwh, soc_min, soc_max)
                soc_target = min(soc_target, soc_max - release_kwh)
                power_deviation_cost *= 0.4
                heuristic_space_target = max(0.55 * bp.capacity_kwh, soc_max - release_kwh)
                discharge_bias_kw = min(0.70 * dispatchable_pmax_kw, release_kwh / bp.dt_h * bp.eta_d)
                pre_end = max(1, min(first_surge_idx, preferred_power.size))
                for j in range(pre_end):
                    preferred_power[j] = max(
                        preferred_power[j],
                        min(discharge_bias_kw, max(load_mix[j] - pv_mix[j], 0.0) + 120.0),
                    )

        if lv == 3 and not pv_surge_now:
            p_cmd = 0.0
            action = "L3-骤降: 光伏显著低于日前，进入保守待机。"
        else:
            try:
                roll_result = optimize_dispatch_dp(
                    load_kw=load_mix,
                    pv_kw=pv_mix,
                    price_yuan_per_kwh=selected_price[idx],
                    init_soc_kwh=rolling_soc[t],
                    soc_min_kwh=soc_min,
                    soc_max_kwh=soc_max,
                    capacity_kwh=bp.capacity_kwh,
                    pmax_kw=dispatchable_pmax_kw,
                    prev_mode=prev_mode,
                    dt_h=bp.dt_h,
                    eta_c=bp.eta_c,
                    eta_d=bp.eta_d,
                    switch_cost=bp.switch_cost,
                    throughput_cost=bp.throughput_cost,
                    terminal_soc_target_kwh=soc_target,
                    terminal_penalty=terminal_penalty,
                    pmax_scale=pmax_scale,
                    power_levels=7,
                    soc_levels=41,
                    min_power_kw=roll_min_power,
                    max_power_kw=roll_max_power,
                    min_charge_power_kw=min_operating_power_kw,
                    min_discharge_power_kw=min_operating_power_kw,
                    target_charge_power_kw=preferred_operating_power_kw,
                    target_discharge_power_kw=preferred_operating_power_kw,
                    operating_band_cost=operating_band_cost,
                    prev_power_kw=0.0 if t == 0 else rolling_power[t - 1],
                    ramp_cost=ramp_cost_arr,
                    ramp_limit_kw=ramp_limit_arr,
                    efficiency_breakpoints=bp.efficiency_breakpoints,
                    charge_efficiency_curve=bp.charge_efficiency_curve,
                    discharge_efficiency_curve=bp.discharge_efficiency_curve,
                    degradation_cost_charge_curve=bp.degradation_cost_charge_curve,
                    degradation_cost_discharge_curve=bp.degradation_cost_discharge_curve,
                    soc_lower_path_kwh=roll_soc_low,
                    soc_upper_path_kwh=roll_soc_high,
                    preferred_power_kw=preferred_power,
                    power_deviation_cost=power_deviation_cost,
                    forbid_reverse_first_step=forbid_reverse,
                )
            except RuntimeError:
                relaxed_margin = corridor_margin + 0.03 * bp.capacity_kwh
                relaxed_low = np.clip(corridor_low[t:t + h + 1] - relaxed_margin, soc_min, soc_max)
                relaxed_high = np.clip(corridor_high[t:t + h + 1] + relaxed_margin, soc_min, soc_max)
                relaxed_low[0] = rolling_soc[t]
                relaxed_high[0] = rolling_soc[t]
                try:
                    roll_result = optimize_dispatch_dp(
                        load_kw=load_mix,
                        pv_kw=pv_mix,
                        price_yuan_per_kwh=selected_price[idx],
                        init_soc_kwh=rolling_soc[t],
                        soc_min_kwh=soc_min,
                        soc_max_kwh=soc_max,
                        capacity_kwh=bp.capacity_kwh,
                        pmax_kw=dispatchable_pmax_kw,
                        prev_mode=prev_mode,
                        dt_h=bp.dt_h,
                        eta_c=bp.eta_c,
                        eta_d=bp.eta_d,
                        switch_cost=bp.switch_cost,
                        throughput_cost=bp.throughput_cost,
                        terminal_soc_target_kwh=soc_target,
                        terminal_penalty=max(0.04, terminal_penalty * 0.6),
                        pmax_scale=pmax_scale,
                        power_levels=7,
                        soc_levels=81,
                        min_power_kw=roll_min_power,
                        max_power_kw=roll_max_power,
                        min_charge_power_kw=min_operating_power_kw,
                        min_discharge_power_kw=min_operating_power_kw,
                        target_charge_power_kw=preferred_operating_power_kw,
                        target_discharge_power_kw=preferred_operating_power_kw,
                        operating_band_cost=operating_band_cost,
                        prev_power_kw=0.0 if t == 0 else rolling_power[t - 1],
                        ramp_cost=ramp_cost_arr,
                        ramp_limit_kw=ramp_limit_arr,
                        efficiency_breakpoints=bp.efficiency_breakpoints,
                        charge_efficiency_curve=bp.charge_efficiency_curve,
                        discharge_efficiency_curve=bp.discharge_efficiency_curve,
                        degradation_cost_charge_curve=bp.degradation_cost_charge_curve,
                        degradation_cost_discharge_curve=bp.degradation_cost_discharge_curve,
                        soc_lower_path_kwh=relaxed_low,
                        soc_upper_path_kwh=relaxed_high,
                        preferred_power_kw=preferred_power,
                        power_deviation_cost=power_deviation_cost * 0.6,
                        forbid_reverse_first_step=forbid_reverse,
                    )
                    p_cmd = float(roll_result.power[0])
                    action = "滚动求解收紧约束失败，已放宽走廊后重算。"
                except RuntimeError:
                    p_cmd = float(np.clip(day_ahead_power[t], roll_min_power[0], roll_max_power[0]))
                    action = "滚动求解失败，退回日前计划当前点执行。"
            else:
                p_cmd = float(roll_result.power[0])
                if lv == 3 and pv_surge_now:
                    action = "L3-暴增: 光伏显著高于日前，允许吸纳充电并预留后续空间。"
                elif future_surge and desired_space_kwh > 0:
                    action = "未来2-4小时预计光伏富余，提前放电腾仓并等待后续充电。"
                elif lv == 0:
                    action = "L0: 偏差<10%，按常规滚动微调。"
                elif lv == 1:
                    action = "L1: 偏差10%-25%，加强滚动修正。"
                else:
                    action = "L2: 偏差25%-50%，保守模式，降低功率并限制反向切换。"

        if lv == 3 and pv_surge_now and surge_charge_kw > 80.0 and abs(p_cmd) < 1e-6:
            p_cmd = -surge_charge_kw
            action = "L3-暴增: 当前已出现大富余光伏，直接吸纳充电。"
        elif future_surge and heuristic_space_target > 0 and abs(p_cmd) < 1e-6:
            discharge_need_kwh = max(0.0, rolling_soc[t] - heuristic_space_target)
            heuristic_discharge_kw = min(
                0.70 * dispatchable_pmax_kw,
                discharge_need_kwh * bp.eta_d / bp.dt_h,
                max(load_mix[0] - pv_mix[0], 0.0) + 180.0,
            )
            non_valley_price = selected_price[t] > float(np.min(selected_price[idx])) + 0.12
            if non_valley_price and heuristic_discharge_kw > 80.0:
                p_cmd = heuristic_discharge_kw
                action = "未来2-4小时预计光伏富余，启发式提前放电腾仓。"

        soc_next, p_real, grid = _apply_action(
            rolling_soc[t], p_cmd, sim.load_actual[t], sim.pv_actual[t], bp
        )
        rolling_soc[t + 1] = soc_next
        rolling_power[t] = p_real
        rolling_grid[t] = grid

        if p_real > 1e-6:
            prev_mode = 1
        elif p_real < -1e-6:
            prev_mode = -1
        else:
            prev_mode = 0
        issued_mode[t] = prev_mode
        strategy_text.append(action)

        short_forecast_windows.append(
            {
                "start_index": int(t),
                "end_index": int(n - 1),
                "full_day_points": int(n),
                "x": [sim.timeline[i].strftime("%H:%M") for i in idx],
                "load_short_raw": [float(v) for v in load_st],
                "pv_short_raw": [float(v) for v in pv_st],
                "load_short_weight": [float(v) for v in load_st_weight],
                "pv_short_weight": [float(v) for v in pv_st_weight],
                "pv_short": [float(v) for v in pv_mix],
                "load_short": [float(v) for v in load_mix],
                "pv_da_window": [float(v) for v in sim.pv_da[idx]],
                "load_da_window": [float(v) for v in sim.load_da[idx]],
                "pv_actual_window": [float(v) for v in sim.pv_actual[idx]],
                "load_actual_window": [float(v) for v in sim.load_actual[idx]],
                "solver_load_full": [
                    float(sim.load_actual[i]) if i < t else float(load_mix[i - t])
                    for i in range(n)
                ],
                "solver_pv_full": [
                    float(sim.pv_actual[i]) if i < t else float(pv_mix[i - t])
                    for i in range(n)
                ],
            }
        )

    baseline_cost = float(np.sum(baseline_grid * selected_price * bp.dt_h))
    rolling_cost = float(np.sum(rolling_grid * selected_price * bp.dt_h))
    savings = baseline_cost - rolling_cost

    return {
        "meta": {
            "title": "储能峰谷套利：日前+15分钟滚动优化+异常修正（光伏偏差驱动）",
            "selected_tariff": tariff_name,
            "selected_tariff_label": str(tariff_info["label"]),
            "seed": seed,
            "rolling_horizon_mode": "remaining-day",
            "rolling_horizon_points_at_start": int(horizon),
            "tariff_options": [
                {"key": key, "label": str(info["label"])}
                for key, info in all_tariffs.items()
            ],
            "battery": {
                "capacity_kwh": bp.capacity_kwh,
                "pmax_kw": bp.pmax_kw,
                "continuous_pmax_kw": continuous_pmax_kw,
                "dispatchable_pmax_kw": dispatchable_pmax_kw,
                "reserve_margin_ratio": bp.reserve_margin_ratio,
                "preferred_operating_power_kw": preferred_operating_power_kw,
                "min_operating_power_kw": min_operating_power_kw,
                "efficiency_breakpoints": [float(v) for v in bp.efficiency_breakpoints],
                "charge_efficiency_curve": [float(v) for v in bp.charge_efficiency_curve],
                "discharge_efficiency_curve": [float(v) for v in bp.discharge_efficiency_curve],
                "degradation_cost_charge_curve": [float(v) for v in bp.degradation_cost_charge_curve],
                "degradation_cost_discharge_curve": [float(v) for v in bp.degradation_cost_discharge_curve],
                "soc_min": bp.soc_min_ratio,
                "soc_max": bp.soc_max_ratio,
                "soc_init": bp.soc_init_ratio,
            },
            "cost_summary": {
                "baseline_cost_yuan": round(baseline_cost, 2),
                "rolling_cost_yuan": round(rolling_cost, 2),
                "savings_yuan": round(savings, 2),
            },
        },
        "timeline": [ts.strftime("%H:%M") for ts in sim.timeline],
        "price": [float(v) for v in selected_price],
        "tariffs": {
            key: {
                "label": str(info["label"]),
                "price": [float(v) for v in np.array(info["price"], dtype=float)],
            }
            for key, info in all_tariffs.items()
        },
        "load_actual": [float(v) for v in sim.load_actual],
        "pv_actual": [float(v) for v in sim.pv_actual],
        "load_da": [float(v) for v in sim.load_da],
        "pv_da": [float(v) for v in sim.pv_da],
        "day_ahead_power": [float(v) for v in day_ahead_power],
        "day_ahead_soc": [float(v) for v in day_ahead_soc],
        "corridor_low": [float(v) for v in corridor_low],
        "corridor_high": [float(v) for v in corridor_high],
        "baseline_power": [float(v) for v in baseline_power],
        "baseline_soc": [float(v) for v in baseline_soc],
        "rolling_power": [float(v) for v in rolling_power],
        "rolling_soc": [float(v) for v in rolling_soc],
        "short_pv_now": [float(v) for v in short_pv_now],
        "short_load_now": [float(v) for v in short_load_now],
        "deviation_level": [int(v) for v in level],
        "deviation_ratio": [float(v) for v in deviation],
        "strategy_text": strategy_text,
        "short_windows": short_forecast_windows,
    }
