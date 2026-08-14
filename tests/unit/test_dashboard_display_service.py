from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from energy_api.modules.dashboard.service import aggregate_day, recommend_strategy
from energy_domain import ObjectiveProfile, OptimizationParameters, QualityCode, TelemetryPoint

BERLIN = ZoneInfo("Europe/Berlin")


def _point(point_id: str, ts: datetime, value: float) -> TelemetryPoint:
    return TelemetryPoint(
        point_id=point_id,
        ts=ts,
        value=value,
        quality=QualityCode.GOOD,
        source="SIMULATOR",
        received_at=ts,
    )


def test_aggregate_day_preserves_signs_and_integrates_quarter_hours() -> None:
    start = datetime(2026, 8, 5, tzinfo=BERLIN)
    rows = [
        (100.0, 0.0, 120.0, 0.0, -20.0, 50.0, 20.0, 80.0, 0.0),
        (100.0, 60.0, 20.0, 0.0, -20.0, 51.0, 21.0, 40.0, 300.0),
        (100.0, 140.0, 0.0, 20.0, -20.0, 52.0, 22.0, 10.0, 700.0),
        (100.0, 20.0, 60.0, 0.0, 20.0, 51.0, 22.0, 20.0, 100.0),
    ]
    points: list[TelemetryPoint] = []
    point_ids = [
        "mp_load_total",
        "mp_pv_power",
        "mp_grid_import",
        "mp_grid_export",
        "mp_storage_power",
        "mp_storage_soc",
        "mp_weather_temperature",
        "mp_weather_cloud_cover",
        "mp_weather_irradiance",
    ]
    for index, values in enumerate(rows):
        ts = start + timedelta(minutes=15 * index)
        points.extend(
            _point(point_id, ts, value)
            for point_id, value in zip(point_ids, values, strict=True)
        )

    result = aggregate_day(
        points,
        period_start=start,
        as_of=start + timedelta(hours=1),
        storage_capacity_kwh=100.0,
        peak_reduction_kw=25.0,
    )

    assert result.energy.load_kwh == pytest.approx(100.0)
    assert result.energy.pv_generation_kwh == pytest.approx(55.0)
    assert result.energy.grid_import_kwh == pytest.approx(50.0)
    assert result.energy.grid_export_kwh == pytest.approx(5.0)
    assert result.energy.storage_charge_kwh == pytest.approx(15.0)
    assert result.energy.storage_discharge_kwh == pytest.approx(5.0)
    assert result.pv_allocation.direct_load_kwh == pytest.approx(45.0)
    assert result.pv_allocation.storage_charge_kwh == pytest.approx(5.0)
    assert result.pv_allocation.grid_export_kwh == pytest.approx(5.0)
    assert result.indicators.pv_self_use_rate_percent == pytest.approx(90.9090909)
    assert result.indicators.grid_dependence_rate_percent == pytest.approx(50.0)
    assert result.indicators.equivalent_cycles == pytest.approx(0.1)
    assert result.indicators.peak_pv_kw == pytest.approx(140.0)
    assert result.indicators.peak_pv_at == start + timedelta(minutes=30)
    assert result.indicators.peak_grid_import_kw == pytest.approx(120.0)
    assert result.indicators.peak_grid_import_at == start
    assert result.indicators.peak_reduction_kw == pytest.approx(25.0)
    assert result.weather.condition == "晴"
    assert len(result.series) == 4
    assert result.series[0].storage_power_kw == pytest.approx(-20.0)
    assert result.series[0].grid_import_kw == pytest.approx(120.0)
    assert result.series[0].grid_export_kw == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("parameters", "load", "pv", "capacity", "expected", "reason"),
    [
        (
            OptimizationParameters(
                dr_start_time="18:00",
                dr_end_time="21:00",
                dr_max_kw=100.0,
                grid_import_cap_kw=500.0,
            ),
            [700.0],
            [0.0],
            600.0,
            ObjectiveProfile.COMPREHENSIVE_VALUE,
            "MULTIPLE_VALUE_CONSTRAINTS",
        ),
        (
            OptimizationParameters(
                dr_start_time="18:00", dr_end_time="21:00", dr_max_kw=100.0
            ),
            [400.0],
            [0.0],
            600.0,
            ObjectiveProfile.DEMAND_RESPONSE,
            "ACTIVE_DEMAND_RESPONSE",
        ),
        (
            OptimizationParameters(grid_import_cap_kw=500.0),
            [520.0],
            [0.0],
            600.0,
            ObjectiveProfile.DEMAND_CAPACITY_CONTROL,
            "CAPACITY_RISK",
        ),
        (
            OptimizationParameters(),
            [400.0],
            [50.0],
            600.0,
            ObjectiveProfile.ECONOMIC_OPTIMAL,
            "ECONOMIC_OPERATION",
        ),
    ],
)
def test_recommend_strategy_uses_deterministic_business_rules(
    parameters: OptimizationParameters,
    load: list[float],
    pv: list[float],
    capacity: float,
    expected: ObjectiveProfile,
    reason: str,
) -> None:
    profile, reasons = recommend_strategy(
        parameters=parameters,
        forecast_load_kw=load,
        forecast_pv_kw=pv,
        grid_capacity_kw=capacity,
    )

    assert profile == expected
    assert reasons == [reason]
