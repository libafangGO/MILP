"""CityLearn CSV backed European telemetry provider."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd  # type: ignore[import-untyped]

from energy_core.errors import DataQualityError
from energy_core.timegrid import fixed_demo_day_grid
from energy_domain import QualityCode, Scenario, TelemetryPoint

REGION_ID = "DE_LU"
SOURCE_NAME = "CITYLEARN"
DEFAULT_DATASET_DIR = Path("data/external/citylearn/baeda_3dem")

POINT_IDS = (
    "mp_weather_irradiance",
    "mp_weather_temperature",
    "mp_weather_cloud_cover",
    "mp_load_total",
    "mp_pv_power",
    "mp_grid_import",
    "mp_grid_export",
    "mp_storage_power",
    "mp_storage_soc",
)


class CityLearnDatasetNotFound(DataQualityError):
    """Raised when the project-local CityLearn dataset has not been prepared."""

    code = "CITYLEARN_DATASET_NOT_FOUND"
    http_status = 422


@dataclass(frozen=True)
class SimulatedTelemetryBatch:
    scenario_id: str
    start: date
    days: int
    points: list[TelemetryPoint]
    fingerprint: str


@dataclass(frozen=True)
class CityLearnHourlyData:
    dataset_dir: Path
    load_kwh: list[float]
    pv_w_per_kw: list[float]
    temperature_c: list[float]
    irradiance_w_per_m2: list[float]


def generate_scenario_telemetry(
    scenario: Scenario,
    start: date,
    days: int = 1,
) -> SimulatedTelemetryBatch:
    """Read project-local CityLearn CSV data and normalize it for the backend."""
    if days <= 0:
        raise ValueError("days must be positive")

    dataset = _read_citylearn_dataset(_dataset_dir())
    points: list[TelemetryPoint] = []
    for day_index in range(days):
        current_day = start + timedelta(days=day_index)
        points.extend(_normalize_one_day(dataset, scenario, current_day))

    return SimulatedTelemetryBatch(
        scenario_id=scenario.id,
        start=start,
        days=days,
        points=points,
        fingerprint=_fingerprint(points),
    )


def _dataset_dir() -> Path:
    configured = os.getenv("ENERGY_CITYLEARN_DATASET_DIR")
    return Path(configured) if configured else DEFAULT_DATASET_DIR


def _read_citylearn_dataset(dataset_dir: Path) -> CityLearnHourlyData:
    required = [dataset_dir / "weather.csv", dataset_dir / "pricing.csv"]
    building_files = sorted(dataset_dir.glob("Building_*.csv"))
    required.extend(building_files)
    missing = [path for path in required if not path.exists()]
    if not dataset_dir.exists() or not building_files or missing:
        raise CityLearnDatasetNotFound(
            "CityLearn dataset not found. Prepare it under "
            f"{DEFAULT_DATASET_DIR.as_posix()} with "
            "`uv run python scripts/prepare_citylearn_dataset.py`, "
            "or set ENERGY_CITYLEARN_DATASET_DIR."
        )

    buildings = [_read_csv(path) for path in building_files]
    weather = _read_csv(dataset_dir / "weather.csv")

    row_count = min(len(weather), *(len(building) for building in buildings))
    if row_count < 24:
        raise ValueError("CityLearn dataset must contain at least 24 hourly rows")

    load_kwh = [
        sum(
            _column_value(building, "Equipment Electric Power [kWh]", index)
            for building in buildings
        )
        for index in range(row_count)
    ]
    pv_w_per_kw = [
        sum(_column_value(building, "Solar Generation [W/kW]", index) for building in buildings)
        / len(buildings)
        for index in range(row_count)
    ]
    temperature_c = [
        _column_value(weather, "Outdoor Drybulb Temperature [C]", index)
        for index in range(row_count)
    ]
    diffuse = [
        _column_value(weather, "Diffuse Solar Radiation [W/m2]", index)
        for index in range(row_count)
    ]
    direct = [
        _column_value(weather, "Direct Solar Radiation [W/m2]", index)
        for index in range(row_count)
    ]
    irradiance = [max(diffuse[index] + direct[index], 0.0) for index in range(row_count)]

    return CityLearnHourlyData(
        dataset_dir=dataset_dir,
        load_kwh=load_kwh,
        pv_w_per_kw=pv_w_per_kw,
        temperature_c=temperature_c,
        irradiance_w_per_m2=irradiance,
    )


def _read_csv(path: Path) -> Any:
    return pd.read_csv(path)


def _column_value(frame: Any, column: str, index: int) -> float:
    if column not in frame.columns:
        raise ValueError(f"CityLearn file is missing column: {column}")
    value = frame.iloc[index][column]
    return float(value)


def _normalize_one_day(
    dataset: CityLearnHourlyData,
    scenario: Scenario,
    current_day: date,
) -> list[TelemetryPoint]:
    base_hour = _base_hour_index(dataset, scenario, current_day)
    hourly_indices = [(base_hour + hour) % len(dataset.load_kwh) for hour in range(24)]
    load_hourly = [dataset.load_kwh[index] for index in hourly_indices]
    pv_hourly = [dataset.pv_w_per_kw[index] for index in hourly_indices]
    temperature_hourly = [dataset.temperature_c[index] for index in hourly_indices]
    irradiance_hourly = [dataset.irradiance_w_per_m2[index] for index in hourly_indices]

    load = _expand_hourly([value * 4.0 for value in load_hourly])
    load = _scale(load, target_mean=1800.0)
    load = [
        max(
            min(
                value * scenario.parameters.load_growth_factor
                + _temperature_load_adjustment(temp),
                5000.0,
            ),
            0.0,
        )
        for value, temp in zip(load, _expand_hourly(temperature_hourly), strict=True)
    ]

    pv = _expand_hourly(pv_hourly)
    pv = _scale(pv, target_max=1800.0)
    pv = [max(min(value * scenario.parameters.pv_availability, 1800.0), 0.0) for value in pv]
    irradiance = [max(value, 0.0) for value in _expand_hourly(irradiance_hourly)]
    temperature = [
        value + scenario.parameters.temperature_offset_c
        for value in _expand_hourly(temperature_hourly)
    ]
    cloud_cover = [_cloud_cover_from_irradiance(value) for value in irradiance]

    grid_import = [max(load[index] - pv[index], 0.0) for index in range(96)]
    grid_export = [min(max(pv[index] - load[index], 0.0), 500.0) for index in range(96)]
    storage_power = [0.0] * 96
    storage_soc = _storage_soc(scenario.parameters.storage_available_capacity_ratio)

    day_grid = fixed_demo_day_grid(current_day)
    source = f"{SOURCE_NAME}:{dataset.dataset_dir.name}:{scenario.id}"
    points: list[TelemetryPoint] = []
    for index in range(96):
        ts = day_grid[index]
        values = {
            "mp_weather_irradiance": irradiance[index],
            "mp_weather_temperature": temperature[index],
            "mp_weather_cloud_cover": cloud_cover[index],
            "mp_load_total": load[index],
            "mp_pv_power": pv[index],
            "mp_grid_import": grid_import[index],
            "mp_grid_export": grid_export[index],
            "mp_storage_power": storage_power[index],
            "mp_storage_soc": storage_soc[index],
        }
        for point_id in POINT_IDS:
            points.append(
                TelemetryPoint(
                    point_id=point_id,
                    ts=ts,
                    value=round(float(values[point_id]), 6),
                    quality=QualityCode.GOOD,
                    source=source,
                    received_at=ts,
                )
            )
    return points


def _base_hour_index(dataset: CityLearnHourlyData, scenario: Scenario, current_day: date) -> int:
    available_days = max(len(dataset.load_kwh) // 24, 1)
    day_offset = (
        current_day.toordinal()
        + scenario.seed
        + int(hashlib.sha256(scenario.id.encode("utf-8")).hexdigest()[:8], 16)
    ) % available_days
    return day_offset * 24


def _expand_hourly(values: list[float]) -> list[float]:
    expanded: list[float] = []
    for index, value in enumerate(values):
        next_value = values[index + 1] if index < len(values) - 1 else value
        for quarter in range(4):
            ratio = quarter / 4.0
            expanded.append(value + (next_value - value) * ratio)
    return expanded


def _scale(
    values: list[float],
    *,
    target_mean: float | None = None,
    target_max: float | None = None,
) -> list[float]:
    if target_mean is not None:
        current = sum(values) / len(values)
    elif target_max is not None:
        current = max(values)
    else:
        raise ValueError("target_mean or target_max is required")
    if current <= 0.0:
        return [0.0 for _ in values]
    target = target_mean if target_mean is not None else target_max
    if target is None:
        raise ValueError("target_mean or target_max is required")
    return [value * target / current for value in values]


def _temperature_load_adjustment(temperature_c: float) -> float:
    cooling_kw = max(temperature_c - 24.0, 0.0) * 55.0
    heating_kw = max(7.0 - temperature_c, 0.0) * 25.0
    return cooling_kw + heating_kw


def _cloud_cover_from_irradiance(irradiance_w_per_m2: float) -> float:
    daylight_reference = 900.0
    if irradiance_w_per_m2 <= 0.0:
        return 100.0
    return max(min(100.0 * (1.0 - irradiance_w_per_m2 / daylight_reference), 100.0), 0.0)


def _storage_soc(available_capacity_ratio: float) -> list[float]:
    available_factor = max(min(available_capacity_ratio, 1.0), 0.0)
    initial_soc = 50.0 if available_factor >= 0.8 else 45.0
    return [initial_soc] * 96


def _fingerprint(points: list[TelemetryPoint]) -> str:
    payload = [
        point.model_dump(mode="json", exclude={"received_at"})
        for point in sorted(points, key=lambda item: (item.point_id, item.ts))
    ]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
