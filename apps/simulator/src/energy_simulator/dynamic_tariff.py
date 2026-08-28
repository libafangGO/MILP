"""ENTSO-E-backed dynamic electricity price curves."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd  # type: ignore[import-untyped]

from energy_core.timegrid import POINTS_PER_DAY, fixed_demo_day_grid

SOURCE_START_DATE = date(2025, 10, 11)
SOURCE_END_DATE = date(2026, 7, 31)
TARGET_START_DATE = date(2026, 1, 1)
DEFAULT_ENTSOE_PRICE_CACHE = Path(
    "data/external/entsoe/de_lu_day_ahead_2025-10-11_2026-07-31.csv"
)
SOURCE_TS_COLUMN = "source_ts"
PRICE_EUR_PER_MWH_COLUMN = "price_eur_per_mwh"
DEFAULT_PRICE_SMOOTHING_WINDOW = 3
EUR_TO_CNY_RATE = 7.80
EUR_TO_CNY_RATE_VERSION = "FIXED_EUR_CNY_7.80"


@dataclass(frozen=True)
class DynamicTariffPoint:
    ts: datetime
    price_yuan_per_kwh: float


@dataclass(frozen=True)
class DynamicTariffCurve:
    park_id: str
    day: date
    interval_minutes: int
    source: str
    unit: str
    conversion: str
    points: list[DynamicTariffPoint]


def dynamic_tariff_curve(park_id: str, day: date) -> DynamicTariffCurve:
    source_day = _source_day_for_target(day)
    prices_eur_per_kwh = smooth_price_series(
        _read_entsoe_prices_for_day(_cache_path(), source_day)
    )
    prices_cny_per_kwh = [price * EUR_TO_CNY_RATE for price in prices_eur_per_kwh]
    grid = fixed_demo_day_grid(day)
    return DynamicTariffCurve(
        park_id=park_id,
        day=day,
        interval_minutes=15,
        source=(
            "ENTSOE:DE_LU:"
            f"{SOURCE_START_DATE.isoformat()}..{SOURCE_END_DATE.isoformat()}:"
            f"shifted_from:{source_day.isoformat()}:"
            f"{EUR_TO_CNY_RATE_VERSION}"
        ),
        unit="CNY/kWh",
        conversion="ENTSO-E EUR/MWh ÷ 1000 × 7.80 = CNY/kWh",
        points=[
            DynamicTariffPoint(ts=ts, price_yuan_per_kwh=round(float(price), 6))
            for ts, price in zip(grid, prices_cny_per_kwh, strict=True)
        ],
    )


def dynamic_price_series(day: date) -> list[float]:
    return [point.price_yuan_per_kwh for point in dynamic_tariff_curve("_", day).points]


def smooth_price_series(
    prices: list[float],
    *,
    window: int = DEFAULT_PRICE_SMOOTHING_WINDOW,
) -> list[float]:
    """Return a centered moving average while preserving the 96-point horizon."""
    if window <= 1 or len(prices) <= 1:
        return [float(price) for price in prices]
    if window % 2 == 0:
        raise ValueError("price smoothing window must be odd")
    radius = window // 2
    smoothed: list[float] = []
    for index in range(len(prices)):
        start = max(index - radius, 0)
        end = min(index + radius + 1, len(prices))
        values = prices[start:end]
        smoothed.append(sum(values) / len(values))
    return smoothed


def _cache_path() -> Path:
    return Path(os.environ.get("ENERGY_ENTSOE_PRICE_CACHE", DEFAULT_ENTSOE_PRICE_CACHE))


def _source_day_for_target(target_day: date) -> date:
    source_day = SOURCE_START_DATE + (target_day - TARGET_START_DATE)
    if source_day < SOURCE_START_DATE or source_day > SOURCE_END_DATE:
        raise ValueError(
            "ENTSO-E shifted price cache only covers target dates from "
            f"{TARGET_START_DATE.isoformat()} to "
            f"{(TARGET_START_DATE + (SOURCE_END_DATE - SOURCE_START_DATE)).isoformat()}"
        )
    return source_day


def _read_entsoe_prices_for_day(path: Path, source_day: date) -> list[float]:
    if not path.exists():
        raise FileNotFoundError(
            f"ENTSO-E price cache not found at {path}. "
            "Fetch DE_LU day-ahead prices before running dynamic tariff endpoints."
        )
    frame = pd.read_csv(path)
    missing = {SOURCE_TS_COLUMN, PRICE_EUR_PER_MWH_COLUMN} - set(frame.columns)
    if missing:
        raise ValueError(f"ENTSO-E price cache is missing columns: {sorted(missing)}")

    source_ts = pd.to_datetime(frame[SOURCE_TS_COLUMN], utc=True).dt.tz_convert("Europe/Berlin")
    prices_eur_per_mwh = pd.to_numeric(frame[PRICE_EUR_PER_MWH_COLUMN], errors="raise")
    day_frame = frame.loc[source_ts.dt.date == source_day].copy()
    day_frame["_source_ts"] = source_ts[source_ts.dt.date == source_day]
    day_frame["_price_eur_per_mwh"] = prices_eur_per_mwh[source_ts.dt.date == source_day]
    day_frame = day_frame.sort_values("_source_ts")

    prices = [float(value) / 1000.0 for value in day_frame["_price_eur_per_mwh"].tolist()]
    if len(prices) == POINTS_PER_DAY:
        return prices
    if len(prices) == 24:
        return [price for price in prices for _quarter in range(POINTS_PER_DAY // 24)]
    if len(prices) == POINTS_PER_DAY + 1:
        return prices[:POINTS_PER_DAY]
    if prices:
        return _resample_prices_to_96(prices)

    raise ValueError(
        f"ENTSO-E source day {source_day.isoformat()} must contain at least one price row; "
        f"got {len(prices)}"
    )


def _resample_prices_to_96(prices: list[float]) -> list[float]:
    source_positions = np.linspace(0.0, 1.0, num=len(prices))
    target_positions = np.linspace(0.0, 1.0, num=POINTS_PER_DAY)
    return [float(value) for value in np.interp(target_positions, source_positions, prices)]
