"""Pure display aggregation and strategy recommendation rules."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from pydantic import BaseModel

from energy_domain import ObjectiveProfile, OptimizationParameters, TelemetryPoint

INTERVAL_HOURS = 0.25


class DisplayWeather(BaseModel):
    temperature_c: float
    cloud_cover_percent: float
    irradiance_w_per_m2: float
    condition: str


class DailyEnergyTotals(BaseModel):
    load_kwh: float
    pv_generation_kwh: float
    grid_import_kwh: float
    grid_export_kwh: float
    storage_charge_kwh: float
    storage_discharge_kwh: float


class PvAllocation(BaseModel):
    direct_load_kwh: float
    storage_charge_kwh: float
    grid_export_kwh: float
    curtailed_kwh: float


class DisplayIndicators(BaseModel):
    pv_self_use_rate_percent: float
    grid_dependence_rate_percent: float
    equivalent_cycles: float
    peak_pv_kw: float
    peak_pv_at: datetime | None
    peak_grid_import_kw: float
    peak_grid_import_at: datetime | None
    peak_reduction_kw: float | None


class DisplaySeriesPoint(BaseModel):
    ts: datetime
    load_kw: float
    pv_kw: float
    grid_import_kw: float
    grid_export_kw: float
    storage_power_kw: float
    soc_percent: float


class DisplayAggregate(BaseModel):
    period_start: datetime
    period_end: datetime
    as_of: datetime
    interval_minutes: int = 15
    weather: DisplayWeather
    energy: DailyEnergyTotals
    pv_allocation: PvAllocation
    indicators: DisplayIndicators
    series: list[DisplaySeriesPoint]


def aggregate_day(
    points: list[TelemetryPoint],
    *,
    period_start: datetime,
    as_of: datetime,
    storage_capacity_kwh: float,
    peak_reduction_kw: float | None,
) -> DisplayAggregate:
    period_end = period_start + timedelta(days=1)
    by_ts: dict[datetime, dict[str, float]] = defaultdict(dict)
    for telemetry_point in points:
        if (
            period_start <= telemetry_point.ts < period_end
            and telemetry_point.ts < as_of
        ):
            by_ts[telemetry_point.ts][telemetry_point.point_id] = telemetry_point.value

    series = [_series_point(ts, by_ts[ts]) for ts in sorted(by_ts)]
    load_kwh = _integral(series, "load_kw")
    pv_generation_kwh = _integral(series, "pv_kw")
    grid_import_kwh = _integral(series, "grid_import_kw")
    grid_export_kwh = _integral(series, "grid_export_kw")
    storage_charge_kwh = (
        sum(max(-point.storage_power_kw, 0.0) for point in series) * INTERVAL_HOURS
    )
    storage_discharge_kwh = (
        sum(max(point.storage_power_kw, 0.0) for point in series) * INTERVAL_HOURS
    )

    direct_load_kwh = 0.0
    pv_storage_kwh = 0.0
    pv_export_kwh = 0.0
    curtailed_kwh = 0.0
    for display_point in series:
        direct_kw = min(display_point.pv_kw, display_point.load_kw)
        surplus_kw = max(display_point.pv_kw - direct_kw, 0.0)
        pv_storage_kw = min(max(-display_point.storage_power_kw, 0.0), surplus_kw)
        remaining_kw = max(surplus_kw - pv_storage_kw, 0.0)
        pv_export_kw = min(display_point.grid_export_kw, remaining_kw)
        direct_load_kwh += direct_kw * INTERVAL_HOURS
        pv_storage_kwh += pv_storage_kw * INTERVAL_HOURS
        pv_export_kwh += pv_export_kw * INTERVAL_HOURS
        curtailed_kwh += max(remaining_kw - pv_export_kw, 0.0) * INTERVAL_HOURS

    peak_pv = _peak(series, "pv_kw")
    peak_grid = _peak(series, "grid_import_kw")
    latest_values = by_ts[max(by_ts)] if by_ts else {}
    weather = _weather(latest_values)
    throughput_kwh = storage_charge_kwh + storage_discharge_kwh
    equivalent_cycles = (
        throughput_kwh / (2.0 * storage_capacity_kwh) if storage_capacity_kwh > 0 else 0.0
    )
    return DisplayAggregate(
        period_start=period_start,
        period_end=period_end,
        as_of=as_of,
        weather=weather,
        energy=DailyEnergyTotals(
            load_kwh=load_kwh,
            pv_generation_kwh=pv_generation_kwh,
            grid_import_kwh=grid_import_kwh,
            grid_export_kwh=grid_export_kwh,
            storage_charge_kwh=storage_charge_kwh,
            storage_discharge_kwh=storage_discharge_kwh,
        ),
        pv_allocation=PvAllocation(
            direct_load_kwh=direct_load_kwh,
            storage_charge_kwh=pv_storage_kwh,
            grid_export_kwh=pv_export_kwh,
            curtailed_kwh=curtailed_kwh,
        ),
        indicators=DisplayIndicators(
            pv_self_use_rate_percent=_percent(
                direct_load_kwh + pv_storage_kwh, pv_generation_kwh
            ),
            grid_dependence_rate_percent=_percent(grid_import_kwh, load_kwh),
            equivalent_cycles=equivalent_cycles,
            peak_pv_kw=peak_pv[1],
            peak_pv_at=peak_pv[0],
            peak_grid_import_kw=peak_grid[1],
            peak_grid_import_at=peak_grid[0],
            peak_reduction_kw=peak_reduction_kw,
        ),
        series=series,
    )


def recommend_strategy(
    *,
    parameters: OptimizationParameters,
    forecast_load_kw: list[float],
    forecast_pv_kw: list[float],
    grid_capacity_kw: float,
) -> tuple[ObjectiveProfile, list[str]]:
    dr_active = bool(
        parameters.dr_start_time
        and parameters.dr_end_time
        and parameters.dr_max_kw is not None
        and parameters.dr_max_kw > 0
    )
    capacity_active = bool(
        parameters.grid_import_cap_kw is not None
        or parameters.demand_price_yuan_per_kw_day is not None
    )
    if dr_active and capacity_active:
        return ObjectiveProfile.COMPREHENSIVE_VALUE, ["MULTIPLE_VALUE_CONSTRAINTS"]
    if dr_active:
        return ObjectiveProfile.DEMAND_RESPONSE, ["ACTIVE_DEMAND_RESPONSE"]

    effective_capacity = parameters.grid_import_cap_kw or grid_capacity_kw
    forecast_peak = max(
        (
            max(load - pv, 0.0)
            for load, pv in zip(forecast_load_kw, forecast_pv_kw, strict=True)
        ),
        default=0.0,
    )
    has_capacity_risk = capacity_active and forecast_peak >= effective_capacity * 0.85
    if has_capacity_risk or parameters.demand_price_yuan_per_kw_day is not None:
        return ObjectiveProfile.DEMAND_CAPACITY_CONTROL, ["CAPACITY_RISK"]
    return ObjectiveProfile.ECONOMIC_OPTIMAL, ["ECONOMIC_OPERATION"]


def _series_point(ts: datetime, values: dict[str, float]) -> DisplaySeriesPoint:
    return DisplaySeriesPoint(
        ts=ts,
        load_kw=max(values.get("mp_load_total", 0.0), 0.0),
        pv_kw=max(values.get("mp_pv_power", 0.0), 0.0),
        grid_import_kw=max(values.get("mp_grid_import", 0.0), 0.0),
        grid_export_kw=max(values.get("mp_grid_export", 0.0), 0.0),
        storage_power_kw=values.get("mp_storage_power", 0.0),
        soc_percent=min(max(values.get("mp_storage_soc", 50.0), 0.0), 100.0),
    )


def _integral(series: list[DisplaySeriesPoint], field: str) -> float:
    return sum(float(getattr(point, field)) for point in series) * INTERVAL_HOURS


def _peak(series: list[DisplaySeriesPoint], field: str) -> tuple[datetime | None, float]:
    if not series:
        return None, 0.0
    point = max(series, key=lambda item: float(getattr(item, field)))
    return point.ts, float(getattr(point, field))


def _weather(values: dict[str, float]) -> DisplayWeather:
    temperature = values.get("mp_weather_temperature", 0.0)
    cloud_cover = min(max(values.get("mp_weather_cloud_cover", 0.0), 0.0), 100.0)
    irradiance = max(values.get("mp_weather_irradiance", 0.0), 0.0)
    if cloud_cover >= 90.0 and irradiance < 100.0:
        condition = "雨"
    elif cloud_cover >= 70.0:
        condition = "阴"
    elif cloud_cover >= 30.0:
        condition = "多云"
    else:
        condition = "晴"
    return DisplayWeather(
        temperature_c=temperature,
        cloud_cover_percent=cloud_cover,
        irradiance_w_per_m2=irradiance,
        condition=condition,
    )


def _percent(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return numerator / denominator * 100.0
