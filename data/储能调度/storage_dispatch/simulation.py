from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .tariff import POINTS_PER_DAY, build_hangzhou_industrial_tou_prices


@dataclass
class SimData:
    timeline: pd.DatetimeIndex
    price: np.ndarray
    load_actual: np.ndarray
    pv_actual: np.ndarray
    load_da: np.ndarray
    pv_da: np.ndarray


def _make_load_profile(t: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    base = 540 + 140 * np.sin((t - 24) / 96 * 2 * np.pi) ** 2
    morning_peak = 190 * np.exp(-0.5 * ((t - 34) / 7.5) ** 2)
    evening_peak = 260 * np.exp(-0.5 * ((t - 75) / 8.5) ** 2)
    noise = rng.normal(0, 20, size=t.size)
    load = np.clip(base + morning_peak + evening_peak + noise, 250, None)
    return load


def _make_pv_profile(t: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    sun_curve = np.exp(-0.5 * ((t - 48) / 13.0) ** 2)
    pv_clear = 900 * sun_curve
    cloud_noise = rng.normal(0, 25, size=t.size)
    pv = np.clip(pv_clear + cloud_noise, 0, None)
    return pv


def _inject_forecast_bias_for_pv(pv_da: np.ndarray) -> np.ndarray:
    pv_actual = pv_da.copy()
    # 11:30 - 14:30 发生云层遮挡，实际明显低于日前预测
    start = int((11 * 60 + 30) / 15)
    end = int((14 * 60 + 30) / 15)
    pv_actual[start:end] *= 0.45
    return pv_actual


def build_simulation_data(seed: int = 7) -> SimData:
    rng = np.random.default_rng(seed)
    t = np.arange(POINTS_PER_DAY)
    timeline = pd.date_range("2026-08-13", periods=POINTS_PER_DAY, freq="15min")

    load_base = _make_load_profile(t, rng)
    pv_base = _make_pv_profile(t, rng)

    load_actual = np.clip(load_base * (1 + rng.normal(0, 0.02, POINTS_PER_DAY)), 200, None)
    pv_da = np.clip(pv_base * (1 + rng.normal(0, 0.06, POINTS_PER_DAY)), 0, None)
    pv_actual = _inject_forecast_bias_for_pv(pv_da)
    pv_actual = np.clip(pv_actual * (1 + rng.normal(0, 0.08, POINTS_PER_DAY)), 0, None)
    load_da = np.clip(load_actual * (1 + rng.normal(0, 0.04, POINTS_PER_DAY)), 200, None)

    price = build_hangzhou_industrial_tou_prices()

    return SimData(
        timeline=timeline,
        price=price,
        load_actual=load_actual,
        pv_actual=pv_actual,
        load_da=load_da,
        pv_da=pv_da,
    )

