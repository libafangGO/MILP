from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pulp import (
    LpBinary,
    LpMinimize,
    LpProblem,
    LpStatus,
    LpVariable,
    PULP_CBC_CMD,
    lpSum,
    value,
)


@dataclass
class OptimizeResult:
    power: np.ndarray
    soc: np.ndarray
    total_cost: float


def _build_piecewise_segments(
    p_limit_kw: float,
    eta_c: float,
    eta_d: float,
    efficiency_breakpoints: tuple[float, ...] | None,
    charge_efficiency_curve: tuple[float, ...] | None,
    discharge_efficiency_curve: tuple[float, ...] | None,
    degradation_cost_charge_curve: tuple[float, ...] | None,
    degradation_cost_discharge_curve: tuple[float, ...] | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    if p_limit_kw <= 0:
        zeros = np.zeros(1, dtype=float)
        return zeros, np.array([eta_c]), np.array([eta_d]), zeros, zeros

    if efficiency_breakpoints is None:
        seg_caps = np.array([p_limit_kw], dtype=float)
        return (
            seg_caps,
            np.array([eta_c], dtype=float),
            np.array([eta_d], dtype=float),
            np.array([0.0], dtype=float),
            np.array([0.0], dtype=float),
        )

    bp = np.asarray(efficiency_breakpoints, dtype=float)
    if bp.ndim != 1 or bp.size < 2:
        raise ValueError("efficiency_breakpoints至少包含两个递增点。")
    if abs(float(bp[0])) > 1e-9 or abs(float(bp[-1]) - 1.0) > 1e-9:
        raise ValueError("efficiency_breakpoints必须以0.0开始并以1.0结束。")
    if np.any(np.diff(bp) <= 0):
        raise ValueError("efficiency_breakpoints必须严格递增。")

    segment_count = bp.size - 1
    charge_eff = np.asarray(charge_efficiency_curve, dtype=float) if charge_efficiency_curve is not None else np.full(segment_count, eta_c, dtype=float)
    discharge_eff = np.asarray(discharge_efficiency_curve, dtype=float) if discharge_efficiency_curve is not None else np.full(segment_count, eta_d, dtype=float)
    deg_charge = np.asarray(degradation_cost_charge_curve, dtype=float) if degradation_cost_charge_curve is not None else np.zeros(segment_count, dtype=float)
    deg_discharge = np.asarray(degradation_cost_discharge_curve, dtype=float) if degradation_cost_discharge_curve is not None else np.zeros(segment_count, dtype=float)

    if charge_eff.shape != (segment_count,) or discharge_eff.shape != (segment_count,):
        raise ValueError("效率曲线长度必须等于breakpoint分段数。")
    if deg_charge.shape != (segment_count,) or deg_discharge.shape != (segment_count,):
        raise ValueError("退化成本曲线长度必须等于breakpoint分段数。")
    if np.any(charge_eff <= 0) or np.any(charge_eff > 1.0) or np.any(discharge_eff <= 0) or np.any(discharge_eff > 1.0):
        raise ValueError("分段效率必须在(0,1]范围内。")
    if np.any(deg_charge < 0) or np.any(deg_discharge < 0):
        raise ValueError("退化成本不能为负。")

    seg_caps = np.diff(bp) * p_limit_kw
    return seg_caps, charge_eff, discharge_eff, deg_charge, deg_discharge


def propagate_soc_with_efficiency_curve(
    soc_kwh: float,
    p_cmd_kw: float,
    dt_h: float,
    p_limit_kw: float,
    eta_c: float,
    eta_d: float,
    efficiency_breakpoints: tuple[float, ...] | None = None,
    charge_efficiency_curve: tuple[float, ...] | None = None,
    discharge_efficiency_curve: tuple[float, ...] | None = None,
) -> float:
    seg_caps, charge_eff, discharge_eff, _, _ = _build_piecewise_segments(
        p_limit_kw=max(0.0, float(p_limit_kw)),
        eta_c=eta_c,
        eta_d=eta_d,
        efficiency_breakpoints=efficiency_breakpoints,
        charge_efficiency_curve=charge_efficiency_curve,
        discharge_efficiency_curve=discharge_efficiency_curve,
        degradation_cost_charge_curve=None,
        degradation_cost_discharge_curve=None,
    )
    p_abs = min(abs(float(p_cmd_kw)), max(0.0, float(p_limit_kw)))
    remain = p_abs

    if p_cmd_kw <= 0:
        gain_kwh = 0.0
        for cap_kw, eff in zip(seg_caps, charge_eff):
            if remain <= 0:
                break
            use_kw = min(remain, float(cap_kw))
            gain_kwh += use_kw * dt_h * float(eff)
            remain -= use_kw
        return soc_kwh + gain_kwh

    loss_kwh = 0.0
    for cap_kw, eff in zip(seg_caps, discharge_eff):
        if remain <= 0:
            break
        use_kw = min(remain, float(cap_kw))
        loss_kwh += use_kw * dt_h / float(eff)
        remain -= use_kw
    return soc_kwh - loss_kwh


def optimize_dispatch_dp(
    load_kw: np.ndarray,
    pv_kw: np.ndarray,
    price_yuan_per_kwh: np.ndarray,
    init_soc_kwh: float,
    soc_min_kwh: float,
    soc_max_kwh: float,
    capacity_kwh: float,
    pmax_kw: float,
    prev_mode: int,
    dt_h: float = 0.25,
    eta_c: float = 0.95,
    eta_d: float = 0.95,
    switch_cost: float = 10.0,
    throughput_cost: float = 0.015,
    terminal_soc_target_kwh: float | None = None,
    terminal_penalty: float = 0.0,
    pmax_scale: float = 1.0,
    power_levels: int = 11,
    soc_levels: int = 81,
    min_power_kw: np.ndarray | None = None,
    max_power_kw: np.ndarray | None = None,
    soc_lower_path_kwh: np.ndarray | None = None,
    soc_upper_path_kwh: np.ndarray | None = None,
    preferred_power_kw: np.ndarray | None = None,
    power_deviation_cost: float = 0.0,
    forbid_reverse_first_step: bool = False,
    min_charge_power_kw: float = 120.0,
    min_discharge_power_kw: float = 120.0,
    target_charge_power_kw: float = 0.0,
    target_discharge_power_kw: float = 0.0,
    operating_band_cost: float = 0.0,
    prev_power_kw: float = 0.0,
    ramp_cost: float | np.ndarray = 0.0,
    ramp_limit_kw: float | np.ndarray | None = None,
    efficiency_breakpoints: tuple[float, ...] | None = None,
    charge_efficiency_curve: tuple[float, ...] | None = None,
    discharge_efficiency_curve: tuple[float, ...] | None = None,
    degradation_cost_charge_curve: tuple[float, ...] | None = None,
    degradation_cost_discharge_curve: tuple[float, ...] | None = None,
) -> OptimizeResult:
    del power_levels, soc_levels

    load = np.asarray(load_kw, dtype=float)
    pv = np.asarray(pv_kw, dtype=float)
    price = np.asarray(price_yuan_per_kwh, dtype=float)
    n = load.size
    p_limit = float(max(0.0, pmax_kw * pmax_scale))

    min_power = np.full(n, -p_limit, dtype=float) if min_power_kw is None else np.asarray(min_power_kw, dtype=float)
    max_power = np.full(n, p_limit, dtype=float) if max_power_kw is None else np.asarray(max_power_kw, dtype=float)
    if min_power.shape != (n,) or max_power.shape != (n,):
        raise ValueError("功率边界长度必须与优化窗口一致。")

    soc_lower = (
        np.full(n + 1, soc_min_kwh, dtype=float)
        if soc_lower_path_kwh is None
        else np.asarray(soc_lower_path_kwh, dtype=float)
    )
    soc_upper = (
        np.full(n + 1, soc_max_kwh, dtype=float)
        if soc_upper_path_kwh is None
        else np.asarray(soc_upper_path_kwh, dtype=float)
    )
    if soc_lower.shape != (n + 1,) or soc_upper.shape != (n + 1,):
        raise ValueError("SOC路径边界长度必须为窗口长度+1。")

    preferred_power = None if preferred_power_kw is None else np.asarray(preferred_power_kw, dtype=float)
    if preferred_power is not None and preferred_power.shape != (n,):
        raise ValueError("偏好功率长度必须与优化窗口一致。")
    ramp_cost_arr = np.full(n, float(ramp_cost), dtype=float) if np.isscalar(ramp_cost) else np.asarray(ramp_cost, dtype=float)
    if ramp_cost_arr.shape != (n,):
        raise ValueError("ramp_cost长度必须与优化窗口一致。")
    ramp_limit_arr = None
    if ramp_limit_kw is not None:
        ramp_limit_arr = (
            np.full(n, float(ramp_limit_kw), dtype=float)
            if np.isscalar(ramp_limit_kw)
            else np.asarray(ramp_limit_kw, dtype=float)
        )
        if ramp_limit_arr.shape != (n,):
            raise ValueError("ramp_limit_kw长度必须与优化窗口一致。")

    problem = LpProblem("storage_dispatch_milp", LpMinimize)
    segment_caps, charge_eff_curve, discharge_eff_curve, deg_charge_curve, deg_discharge_curve = _build_piecewise_segments(
        p_limit_kw=p_limit,
        eta_c=eta_c,
        eta_d=eta_d,
        efficiency_breakpoints=efficiency_breakpoints,
        charge_efficiency_curve=charge_efficiency_curve,
        discharge_efficiency_curve=discharge_efficiency_curve,
        degradation_cost_charge_curve=degradation_cost_charge_curve,
        degradation_cost_discharge_curve=degradation_cost_discharge_curve,
    )
    segment_count = int(segment_caps.size)

    charge = [LpVariable(f"charge_{t}", lowBound=0.0, upBound=p_limit) for t in range(n)]
    discharge = [LpVariable(f"discharge_{t}", lowBound=0.0, upBound=p_limit) for t in range(n)]
    charge_on = [LpVariable(f"charge_on_{t}", cat=LpBinary) for t in range(n)]
    discharge_on = [LpVariable(f"discharge_on_{t}", cat=LpBinary) for t in range(n)]
    idle_on = [LpVariable(f"idle_on_{t}", cat=LpBinary) for t in range(n)]
    charge_start = [LpVariable(f"charge_start_{t}", cat=LpBinary) for t in range(n)]
    discharge_start = [LpVariable(f"discharge_start_{t}", cat=LpBinary) for t in range(n)]
    idle_start = [LpVariable(f"idle_start_{t}", cat=LpBinary) for t in range(n)]
    grid_import = [LpVariable(f"grid_import_{t}", lowBound=0.0) for t in range(n)]
    soc = [LpVariable(f"soc_{t}", lowBound=soc_min_kwh, upBound=soc_max_kwh) for t in range(n + 1)]
    charge_seg = [
        [LpVariable(f"charge_seg_{s}_{t}", lowBound=0.0, upBound=float(segment_caps[s])) for s in range(segment_count)]
        for t in range(n)
    ]
    discharge_seg = [
        [LpVariable(f"discharge_seg_{s}_{t}", lowBound=0.0, upBound=float(segment_caps[s])) for s in range(segment_count)]
        for t in range(n)
    ]
    ramp_abs = [LpVariable(f"ramp_abs_{t}", lowBound=0.0) for t in range(n)]
    charge_shortfall = [LpVariable(f"charge_shortfall_{t}", lowBound=0.0) for t in range(n)]
    discharge_shortfall = [LpVariable(f"discharge_shortfall_{t}", lowBound=0.0) for t in range(n)]
    dev_abs = [LpVariable(f"dev_abs_{t}", lowBound=0.0) for t in range(n)] if preferred_power is not None else []
    terminal_dev = (
        LpVariable("terminal_dev", lowBound=0.0)
        if terminal_soc_target_kwh is not None and terminal_penalty > 0
        else None
    )

    problem += soc[0] == init_soc_kwh
    problem += soc[0] >= soc_lower[0]
    problem += soc[0] <= soc_upper[0]

    prev_charge_on = 1 if prev_mode < 0 else 0
    prev_discharge_on = 1 if prev_mode > 0 else 0
    prev_idle_on = 1 if prev_mode == 0 else 0

    for t in range(n):
        min_p_t = float(min_power[t])
        max_p_t = float(max_power[t])
        max_charge_cap = max(0.0, min(p_limit, -min_p_t if min_p_t < 0 else 0.0))
        max_discharge_cap = max(0.0, min(p_limit, max_p_t if max_p_t > 0 else 0.0))
        min_charge_cap = min(max_charge_cap, min_charge_power_kw)
        min_discharge_cap = min(max_discharge_cap, min_discharge_power_kw)

        problem += charge[t] <= max_charge_cap
        problem += discharge[t] <= max_discharge_cap
        problem += charge[t] <= max_charge_cap * charge_on[t]
        problem += discharge[t] <= max_discharge_cap * discharge_on[t]
        problem += charge[t] >= min_charge_cap * charge_on[t]
        problem += discharge[t] >= min_discharge_cap * discharge_on[t]
        problem += lpSum(charge_seg[t][s] for s in range(segment_count)) == charge[t]
        problem += lpSum(discharge_seg[t][s] for s in range(segment_count)) == discharge[t]
        for s in range(segment_count):
            problem += charge_seg[t][s] <= float(segment_caps[s]) * charge_on[t]
            problem += discharge_seg[t][s] <= float(segment_caps[s]) * discharge_on[t]
        problem += charge_on[t] + discharge_on[t] + idle_on[t] == 1
        problem += charge_shortfall[t] >= target_charge_power_kw * charge_on[t] - charge[t]
        problem += discharge_shortfall[t] >= target_discharge_power_kw * discharge_on[t] - discharge[t]

        net_power = discharge[t] - charge[t]
        problem += net_power >= min_p_t
        problem += net_power <= max_p_t

        if forbid_reverse_first_step and t == 0:
            if prev_mode > 0:
                problem += charge_on[t] == 0
            elif prev_mode < 0:
                problem += discharge_on[t] == 0

        charge_soc_gain = lpSum(charge_seg[t][s] * float(charge_eff_curve[s]) for s in range(segment_count))
        discharge_soc_loss = lpSum(discharge_seg[t][s] / float(discharge_eff_curve[s]) for s in range(segment_count))
        problem += soc[t + 1] == soc[t] + charge_soc_gain * dt_h - discharge_soc_loss * dt_h
        problem += soc[t + 1] >= float(soc_lower[t + 1])
        problem += soc[t + 1] <= float(soc_upper[t + 1])

        problem += grid_import[t] >= load[t] - pv[t] - net_power

        prev_net_power = prev_power_kw if t == 0 else discharge[t - 1] - charge[t - 1]
        problem += ramp_abs[t] >= net_power - prev_net_power
        problem += ramp_abs[t] >= prev_net_power - net_power
        if ramp_limit_arr is not None:
            limit = float(ramp_limit_arr[t])
            problem += net_power - prev_net_power <= limit
            problem += prev_net_power - net_power <= limit

        last_charge = prev_charge_on if t == 0 else charge_on[t - 1]
        last_discharge = prev_discharge_on if t == 0 else discharge_on[t - 1]
        last_idle = prev_idle_on if t == 0 else idle_on[t - 1]

        problem += charge_start[t] >= charge_on[t] - last_charge
        problem += charge_start[t] <= charge_on[t]
        problem += charge_start[t] <= 1 - last_charge

        problem += discharge_start[t] >= discharge_on[t] - last_discharge
        problem += discharge_start[t] <= discharge_on[t]
        problem += discharge_start[t] <= 1 - last_discharge

        problem += idle_start[t] >= idle_on[t] - last_idle
        problem += idle_start[t] <= idle_on[t]
        problem += idle_start[t] <= 1 - last_idle

        if preferred_power is not None:
            pref = float(preferred_power[t])
            problem += dev_abs[t] >= net_power - pref
            problem += dev_abs[t] >= pref - net_power

    objective_terms = [
        grid_import[t] * price[t] * dt_h
        + (charge[t] + discharge[t]) * throughput_cost * dt_h
        + (
            lpSum(
                charge_seg[t][s] * float(deg_charge_curve[s]) + discharge_seg[t][s] * float(deg_discharge_curve[s])
                for s in range(segment_count)
            )
            * dt_h
        )
        + (charge_start[t] + discharge_start[t] + idle_start[t]) * switch_cost
        + ramp_abs[t] * float(ramp_cost_arr[t])
        + (charge_shortfall[t] + discharge_shortfall[t]) * operating_band_cost
        for t in range(n)
    ]

    if preferred_power is not None and power_deviation_cost > 0:
        objective_terms.extend(dev_abs[t] * power_deviation_cost for t in range(n))

    if terminal_dev is not None and terminal_soc_target_kwh is not None:
        problem += terminal_dev >= soc[n] - terminal_soc_target_kwh
        problem += terminal_dev >= terminal_soc_target_kwh - soc[n]
        objective_terms.append(terminal_dev * terminal_penalty)

    problem += lpSum(objective_terms)

    solver = PULP_CBC_CMD(msg=False, timeLimit=20)
    status = problem.solve(solver)
    if LpStatus[status] != "Optimal":
        raise RuntimeError(f"MILP求解失败，状态: {LpStatus[status]}")

    power = np.array([value(discharge[t]) - value(charge[t]) for t in range(n)], dtype=float)
    soc_values = np.array([value(soc[t]) for t in range(n + 1)], dtype=float)
    total_cost = float(value(problem.objective))
    return OptimizeResult(power=power, soc=soc_values, total_cost=total_cost)
