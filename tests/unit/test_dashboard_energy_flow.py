from __future__ import annotations

from datetime import datetime, timedelta

from energy_api.modules.dashboard import router
from energy_api.repositories.execution_repository import ExecutionPointRecord
from energy_core.timegrid import PARK_TIMEZONE


def test_latest_execution_power_at_uses_the_last_completed_interval() -> None:
    as_of = datetime(2026, 8, 19, 10, 10, tzinfo=PARK_TIMEZONE)
    earlier = as_of - timedelta(minutes=10)
    later = as_of + timedelta(minutes=5)
    execution_points = [
        ExecutionPointRecord(
            plan_id="plan_demo",
            asset_id="storage_001",
            ts=earlier,
            planned_kw=-800.0,
            actual_kw=-760.0,
            planned_soc_percent=52.0,
            actual_soc_percent=51.5,
            status="ON_TRACK",
        ),
        ExecutionPointRecord(
            plan_id="plan_demo",
            asset_id="storage_001",
            ts=later,
            planned_kw=900.0,
            actual_kw=850.0,
            planned_soc_percent=54.0,
            actual_soc_percent=53.5,
            status="ON_TRACK",
        ),
    ]

    selector = getattr(router, "_latest_execution_power_at", lambda *_args, **_kwargs: None)
    power_kw = selector(execution_points, as_of=as_of)

    assert power_kw == -760.0
