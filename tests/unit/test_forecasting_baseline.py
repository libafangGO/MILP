from __future__ import annotations

from datetime import datetime, timedelta

from energy_core.timegrid import PARK_TIMEZONE
from energy_domain import TelemetryPoint
from energy_forecasting import forecast_load_same_time_average, forecast_pv_physical


def _point(point_id: str, ts: datetime, value: float) -> TelemetryPoint:
    return TelemetryPoint(point_id=point_id, ts=ts, value=value, received_at=ts)


def test_load_baseline_returns_96_points_from_same_time_history() -> None:
    horizon_start = datetime(2026, 8, 5, tzinfo=PARK_TIMEZONE)
    history: list[TelemetryPoint] = []
    for day_offset, base in ((7, 1000.0), (14, 1200.0)):
        day_start = horizon_start - timedelta(days=day_offset)
        for index in range(96):
            history.append(
                _point("mp_load_total", day_start + timedelta(minutes=15 * index), base + index)
            )

    result = forecast_load_same_time_average(
        "fc_load_test",
        history,
        horizon_start,
        horizon_start + timedelta(days=1),
    )

    assert len(result.points) == 96
    assert result.points[0].p50 == 1100.0
    assert result.points[95].p50 == 1195.0
    assert result.points[0].p10 is None
    assert result.metrics.sample_count == 192


def test_pv_physical_forecast_uses_irradiance_and_is_zero_at_night() -> None:
    horizon_start = datetime(2026, 8, 5, tzinfo=PARK_TIMEZONE)
    weather: list[TelemetryPoint] = []
    for index in range(96):
        ts = horizon_start + timedelta(minutes=15 * index)
        hour = ts.hour + ts.minute / 60
        irradiance = 800.0 if 12 <= hour < 13 else 0.0
        temperature = 35.0
        weather.append(_point("mp_weather_irradiance", ts, irradiance))
        weather.append(_point("mp_weather_temperature", ts, temperature))

    result = forecast_pv_physical(
        "fc_pv_test",
        weather,
        horizon_start,
        horizon_start + timedelta(days=1),
    )

    assert len(result.points) == 96
    assert all(
        point.p50 == 0.0
        for point in result.points
        if point.ts.hour < 6 or point.ts.hour >= 19
    )
    noon = next(point for point in result.points if point.ts.hour == 12 and point.ts.minute == 0)
    assert noon.p50 == 1474.56


def test_metrics_are_calculated_against_actuals_without_touching_predictions() -> None:
    horizon_start = datetime(2026, 8, 5, tzinfo=PARK_TIMEZONE)
    history = [
        _point(
            "mp_load_total",
            horizon_start - timedelta(days=7) + timedelta(minutes=15 * i),
            100.0,
        )
        for i in range(96)
    ]
    actuals = [
        _point("mp_load_total", horizon_start + timedelta(minutes=15 * i), 110.0)
        for i in range(96)
    ]

    result = forecast_load_same_time_average(
        "fc_load_metric",
        history,
        horizon_start,
        horizon_start + timedelta(days=1),
        actuals=actuals,
    )

    assert result.metrics.mae == 10.0
    assert result.metrics.rmse == 10.0
    assert result.metrics.wape == 0.090909
