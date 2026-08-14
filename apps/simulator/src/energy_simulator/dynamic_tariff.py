"""CityLearn-backed dynamic electricity price curves."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd  # type: ignore[import-untyped]

from energy_core.timegrid import POINTS_PER_DAY, fixed_demo_day_grid

from .europe_provider import DEFAULT_DATASET_DIR, _dataset_dir

PRICE_COLUMN = "Electricity Pricing [$/kWh]"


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
    points: list[DynamicTariffPoint]


def dynamic_tariff_curve(park_id: str, day: date) -> DynamicTariffCurve:
    dataset_dir = _dataset_dir()
    hourly_prices = _read_hourly_prices(dataset_dir)
    base_hour = _base_hour_index(hourly_prices, day)
    hourly_indices = [(base_hour + hour) % len(hourly_prices) for hour in range(24)]
    expanded = [
        hourly_prices[index]
        for index in hourly_indices
        for _quarter in range(POINTS_PER_DAY // 24)
    ]
    grid = fixed_demo_day_grid(day)
    return DynamicTariffCurve(
        park_id=park_id,
        day=day,
        interval_minutes=15,
        source=f"CITYLEARN:{dataset_dir.name}:pricing",
        unit="元/kWh",
        points=[
            DynamicTariffPoint(ts=ts, price_yuan_per_kwh=round(float(price), 6))
            for ts, price in zip(grid, expanded, strict=True)
        ],
    )


def dynamic_price_series(day: date) -> list[float]:
    return [point.price_yuan_per_kwh for point in dynamic_tariff_curve("_", day).points]


def _read_hourly_prices(dataset_dir: Path) -> list[float]:
    path = dataset_dir / "pricing.csv"
    if not path.exists():
        path = DEFAULT_DATASET_DIR / "pricing.csv"
    frame = pd.read_csv(path)
    if PRICE_COLUMN not in frame.columns:
        raise ValueError(f"CityLearn pricing file is missing column: {PRICE_COLUMN}")
    values = [float(value) for value in frame[PRICE_COLUMN].tolist()]
    if len(values) < 24:
        raise ValueError("CityLearn pricing file must contain at least 24 hourly rows")
    if any(value < 0 for value in values):
        raise ValueError("dynamic tariff prices must be non-negative")
    return values


def _base_hour_index(hourly_prices: list[float], day: date) -> int:
    available_days = max(len(hourly_prices) // 24, 1)
    day_offset = (day - date(2026, 1, 1)).days % available_days
    return day_offset * 24
