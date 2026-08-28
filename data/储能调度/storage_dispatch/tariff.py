from __future__ import annotations

import numpy as np

POINTS_PER_DAY = 96


def _idx(hour: int, minute: int = 0) -> int:
    return (hour * 60 + minute) // 15


def build_hangzhou_industrial_tou_prices() -> np.ndarray:
    """
    杭州市两部制工商业分时电价（示例化参数，单位：元/kWh）。

    时段划分（15分钟）：
    - 谷: 00:00-08:00, 23:00-24:00
    - 平: 08:00-11:00, 13:00-17:00, 21:00-23:00
    - 峰: 11:00-13:00, 17:00-19:00
    - 尖峰: 19:00-21:00
    """
    valley = 0.38
    flat = 0.78
    peak = 1.18
    critical_peak = 1.38

    price = np.full(POINTS_PER_DAY, flat, dtype=float)
    price[_idx(0):_idx(8)] = valley
    price[_idx(23):_idx(24)] = valley
    price[_idx(11):_idx(13)] = peak
    price[_idx(17):_idx(19)] = peak
    price[_idx(19):_idx(21)] = critical_peak
    return price


def build_shanghai_industrial_tou_prices() -> np.ndarray:
    """
    上海市两部制工商业分时电价（示例化参数，单位：元/kWh）。

    时段划分（15分钟）：
    - 谷: 00:00-06:00, 22:00-24:00
    - 平: 06:00-08:00, 11:00-13:00, 17:00-19:00, 21:00-22:00
    - 峰: 08:00-11:00, 13:00-17:00
    - 尖峰: 19:00-21:00
    """
    valley = 0.34
    flat = 0.73
    peak = 1.09
    critical_peak = 1.29

    price = np.full(POINTS_PER_DAY, flat, dtype=float)
    price[_idx(0):_idx(6)] = valley
    price[_idx(22):_idx(24)] = valley
    price[_idx(8):_idx(11)] = peak
    price[_idx(13):_idx(17)] = peak
    price[_idx(19):_idx(21)] = critical_peak
    return price


def build_tariff_catalog() -> dict[str, dict[str, object]]:
    return {
        "hangzhou": {
            "label": "杭州市两部制工商业分时电价",
            "price": build_hangzhou_industrial_tou_prices(),
        },
        "shanghai": {
            "label": "上海市两部制工商业分时电价",
            "price": build_shanghai_industrial_tou_prices(),
        },
    }


def get_tariff_or_default(tariff_key: str | None) -> tuple[str, dict[str, object]]:
    catalog = build_tariff_catalog()
    key = tariff_key if tariff_key in catalog else "hangzhou"
    return key, catalog[key]

