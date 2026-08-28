from __future__ import annotations

from datetime import datetime, timedelta

from energy_core.timegrid import PARK_TIMEZONE
from energy_domain import TelemetryPoint
from energy_forecasting import forecast_load_same_time_average, forecast_pv_same_time_average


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


def test_pv_baseline_returns_96_points_from_same_time_history() -> None:
    horizon_start = datetime(2026, 8, 5, tzinfo=PARK_TIMEZONE)
    history: list[TelemetryPoint] = []
    for day_offset, base in ((7, 0.0), (14, 1000.0)):
        day_start = horizon_start - timedelta(days=day_offset)
        for index in range(96):
            hour = (index * 15) // 60
            value = base + index if 6 <= hour < 19 else 0.0
            history.append(
                _point("mp_pv_power", day_start + timedelta(minutes=15 * index), value)
            )

    result = forecast_pv_same_time_average(
        "fc_pv_test",
        history,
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
    assert noon.p50 == 548.0
    assert result.points[0].p10 is None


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
