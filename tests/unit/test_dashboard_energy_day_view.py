from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from energy_api.modules.dashboard.service import (
    DisplaySeriesPoint,
    EnergyDayTimelinePoint,
    ForecastPlanValues,
    aggregate_energy_day_snapshot,
    build_energy_day_view_timeline,
)

BERLIN = ZoneInfo("Europe/Berlin")


def _grid() -> list[datetime]:
    start = datetime(2026, 8, 19, tzinfo=BERLIN)
    return [start + timedelta(minutes=15 * index) for index in range(96)]


def _display(
    ts: datetime,
    *,
    load_kw: float,
    pv_kw: float = 0.0,
    grid_import_kw: float = 0.0,
    grid_export_kw: float = 0.0,
    storage_power_kw: float = 0.0,
    soc_percent: float = 50.0,
) -> DisplaySeriesPoint:
    return DisplaySeriesPoint(
        ts=ts,
        load_kw=load_kw,
        pv_kw=pv_kw,
        grid_import_kw=grid_import_kw,
        grid_export_kw=grid_export_kw,
        storage_power_kw=storage_power_kw,
        soc_percent=soc_percent,
    )


def _forecast_plan(
    *,
    load_kw: float,
    pv_kw: float = 0.0,
    grid_import_kw: float = 0.0,
    grid_export_kw: float = 0.0,
    storage_power_kw: float = 0.0,
    soc_percent: float = 50.0,
) -> ForecastPlanValues:
    return ForecastPlanValues(
        load_kw=load_kw,
        pv_kw=pv_kw,
        grid_import_kw=grid_import_kw,
        grid_export_kw=grid_export_kw,
        storage_power_kw=storage_power_kw,
        soc_percent=soc_percent,
    )


def _timeline(
    ts: datetime,
    *,
    load_kw: float,
    pv_kw: float = 0.0,
    grid_import_kw: float = 0.0,
    grid_export_kw: float = 0.0,
    storage_power_kw: float = 0.0,
    soc_percent: float = 50.0,
    source: str = "FORECAST_PLAN",
) -> EnergyDayTimelinePoint:
    return EnergyDayTimelinePoint(
        ts=ts,
        load_kw=load_kw,
        pv_kw=pv_kw,
        grid_import_kw=grid_import_kw,
        grid_export_kw=grid_export_kw,
        storage_power_kw=storage_power_kw,
        soc_percent=soc_percent,
        source=source,
    )


def test_today_timeline_switches_from_actual_to_forecast_after_cutoff() -> None:
    grid = _grid()
    forecast = {
        ts: _forecast_plan(
            load_kw=120.0,
            pv_kw=10.0,
            grid_import_kw=130.0,
            storage_power_kw=-20.0,
            soc_percent=51.0,
        )
        for ts in grid
    }

    timeline = build_energy_day_view_timeline(
        grid=grid,
        actual_by_ts={
            grid[0]: _display(
                grid[0],
                load_kw=100.0,
                pv_kw=5.0,
                grid_import_kw=90.0,
                storage_power_kw=5.0,
                soc_percent=49.0,
            )
        },
        forecast_plan_by_ts=forecast,
        cutoff_index=1,
    )

    assert len(timeline) == 96
    assert timeline[0].source == "ACTUAL_EXECUTION"
    assert timeline[0].load_kw == pytest.approx(100.0)
    assert timeline[0].storage_power_kw == pytest.approx(5.0)
    assert timeline[1].source == "FORECAST_PLAN"
    assert timeline[1].load_kw == pytest.approx(120.0)
    assert timeline[1].grid_import_kw == pytest.approx(130.0)
    assert timeline[1].storage_power_kw == pytest.approx(-20.0)


def test_timeline_uses_forecast_when_actual_cutoff_point_is_missing() -> None:
    grid = _grid()
    forecast = {
        ts: _forecast_plan(load_kw=200.0 + index, grid_import_kw=180.0 + index)
        for index, ts in enumerate(grid)
    }

    timeline = build_energy_day_view_timeline(
        grid=grid,
        actual_by_ts={},
        forecast_plan_by_ts=forecast,
        cutoff_index=2,
    )

    assert timeline[0].source == "FORECAST_PLAN"
    assert timeline[0].load_kw == pytest.approx(200.0)
    assert timeline[1].source == "FORECAST_PLAN"
    assert timeline[1].grid_import_kw == pytest.approx(181.0)


def test_snapshot_includes_selected_interval_in_cumulative_energy() -> None:
    grid = _grid()
    timeline = [
        _timeline(grid[0], load_kw=100.0),
        _timeline(grid[1], load_kw=200.0),
    ]

    snapshot = aggregate_energy_day_snapshot(
        timeline=timeline,
        selected_index=1,
        storage_capacity_kwh=100.0,
        peak_reduction_kw=None,
    )

    assert snapshot.selected_slot_start == grid[1]
    assert snapshot.as_of == grid[1] + timedelta(minutes=15)
    assert snapshot.energy.load_kwh == pytest.approx(75.0)


def test_snapshot_uses_shared_pv_allocation_and_storage_sign_metrics() -> None:
    grid = _grid()
    timeline = [
        _timeline(
            grid[0],
            load_kw=100.0,
            pv_kw=140.0,
            grid_export_kw=20.0,
            storage_power_kw=-10.0,
            soc_percent=55.0,
        ),
        _timeline(
            grid[1],
            load_kw=100.0,
            pv_kw=20.0,
            grid_import_kw=60.0,
            storage_power_kw=20.0,
            soc_percent=54.0,
        ),
    ]

    snapshot = aggregate_energy_day_snapshot(
        timeline=timeline,
        selected_index=1,
        storage_capacity_kwh=100.0,
        peak_reduction_kw=12.5,
    )

    assert snapshot.energy.storage_charge_kwh == pytest.approx(2.5)
    assert snapshot.energy.storage_discharge_kwh == pytest.approx(5.0)
    assert snapshot.pv_allocation.direct_load_kwh == pytest.approx(30.0)
    assert snapshot.pv_allocation.storage_charge_kwh == pytest.approx(2.5)
    assert snapshot.pv_allocation.grid_export_kwh == pytest.approx(5.0)
    assert snapshot.pv_allocation.curtailed_kwh == pytest.approx(2.5)
    assert snapshot.indicators.equivalent_cycles == pytest.approx(0.0375)
    assert snapshot.indicators.peak_reduction_kw == pytest.approx(12.5)
    assert snapshot.flow.branches[2].direction == "DISCHARGE"
    assert snapshot.flow.branches[2].power_kw == pytest.approx(20.0)
    assert snapshot.pv_kw == pytest.approx(20.0)
    assert snapshot.storage_power_kw == pytest.approx(20.0)
    assert snapshot.storage_soc_percent == pytest.approx(54.0)
    assert snapshot.storage_status == "DISCHARGING"
