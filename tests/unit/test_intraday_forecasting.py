from __future__ import annotations

from datetime import date

import pytest

from energy_core.timegrid import day_grid
from energy_domain import TelemetryPoint
from energy_forecasting import IntradayForecastParameters, forecast_intraday_remaining_day


def _point(point_id: str, ts_index: int, value: float) -> TelemetryPoint:
    timestamp = day_grid(date(2026, 8, 5))[ts_index]
    return TelemetryPoint(
        point_id=point_id,
        ts=timestamp,
        value=value,
        received_at=timestamp,
    )


def test_intraday_forecast_returns_only_remaining_day_points() -> None:
    grid = day_grid(date(2026, 8, 5))
    result = forecast_intraday_remaining_day(
        base_timestamps=grid,
        base_load_kw=[1000.0] * 96,
        base_pv_kw=[0.0] * 96,
        completed_load=[_point("mp_load_total", index, 1100.0) for index in range(48)],
        completed_pv=[_point("mp_pv_power", index, 0.0) for index in range(48)],
        data_cutoff_time=grid[48],
        parameters=IntradayForecastParameters(),
    )

    assert len(result.load.points) == 48
    assert len(result.pv.points) == 48
    assert result.load.points[0].ts == grid[48]
    assert result.load.points[0].p50 > 1000.0


def test_intraday_forecast_rejects_completed_actual_at_cutoff() -> None:
    grid = day_grid(date(2026, 8, 5))
    with pytest.raises(ValueError, match="earlier than data_cutoff_time"):
        forecast_intraday_remaining_day(
            base_timestamps=grid,
            base_load_kw=[1000.0] * 96,
            base_pv_kw=[0.0] * 96,
            completed_load=[_point("mp_load_total", 48, 999_999.0)],
            completed_pv=[],
            data_cutoff_time=grid[48],
            parameters=IntradayForecastParameters(),
        )
