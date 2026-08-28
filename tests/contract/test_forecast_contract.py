from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from energy_api.db.session import session_scope
from energy_api.repositories.forecast_repository import ForecastRepository
from energy_core.timegrid import fixed_demo_day_grid
from energy_domain import (
    Confidence,
    ForecastMetrics,
    ForecastPoint,
    ForecastPurpose,
    ForecastRun,
    ForecastTarget,
    RunStatus,
)

pytestmark = pytest.mark.contract


def _run_history(seed_telemetry) -> None:
    seed_telemetry(date(2026, 7, 22), 15)


def test_create_load_forecast_run_persists_96_points(client: TestClient, seed_telemetry) -> None:
    _run_history(seed_telemetry)

    response = client.post(
        "/api/v1/forecasts/runs",
        json={
            "park_id": "park_demo_001",
            "target": "LOAD",
            "horizon_start": "2026-08-05T00:00:00+02:00",
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["run"]["target"] == "LOAD"
    assert data["run"]["status"] == "SUCCEEDED"
    assert data["run"]["model_name"] == "same_time_average"
    assert len(data["points"]) == 96
    assert data["points"][0]["p10"] is None
    assert data["points"][0]["p50"] > 0
    assert data["run"]["metrics"]["sample_count"] > 0

    fetched = client.get(f"/api/v1/forecasts/runs/{data['run']['id']}").json()["data"]
    assert fetched["run"]["id"] == data["run"]["id"]
    assert len(fetched["points"]) == 96


def test_create_pv_forecast_uses_history_and_keeps_night_zero(
    client: TestClient,
    seed_telemetry,
) -> None:
    _run_history(seed_telemetry)

    response = client.post(
        "/api/v1/forecasts/runs",
        json={
            "park_id": "park_demo_001",
            "target": "PV",
            "horizon_start": "2026-08-05T00:00:00+02:00",
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["run"]["target"] == "PV"
    assert data["run"]["model_name"] == "pv_same_time_average"
    assert len(data["points"]) == 96
    assert data["points"][0]["p50"] == 0.0
    assert data["points"][-1]["p50"] == 0.0
    assert max(point["p50"] for point in data["points"]) > 1000.0


def test_forecast_runs_are_listed_without_writing_telemetry(
    client: TestClient,
    seed_telemetry,
) -> None:
    _run_history(seed_telemetry)
    before = client.get(
        "/api/v1/telemetry",
        params={
            "point_ids": ["mp_load_total"],
            "start": "2026-08-05T00:00:00+02:00",
            "end": "2026-08-06T00:00:00+02:00",
        },
    ).json()["data"]["total"]

    first = client.post(
        "/api/v1/forecasts/runs",
        json={
            "park_id": "park_demo_001",
            "target": "LOAD",
            "horizon_start": "2026-08-05T00:00:00+02:00",
        },
    ).json()["data"]["run"]
    second = client.post(
        "/api/v1/forecasts/runs",
        json={
            "park_id": "park_demo_001",
            "target": "PV",
            "horizon_start": "2026-08-05T00:00:00+02:00",
        },
    ).json()["data"]["run"]

    after = client.get(
        "/api/v1/telemetry",
        params={
            "point_ids": ["mp_load_total"],
            "start": "2026-08-05T00:00:00+02:00",
            "end": "2026-08-06T00:00:00+02:00",
        },
    ).json()["data"]["total"]
    runs = client.get(
        "/api/v1/forecasts/runs",
        params={"park_id": "park_demo_001"},
    ).json()["data"]

    assert before == 96
    assert after == before
    assert runs["total"] == 2
    assert {item["id"] for item in runs["items"]} == {first["id"], second["id"]}


def test_forecast_runs_can_be_filtered_to_day_ahead_purpose(
    client: TestClient,
    seed_telemetry,
) -> None:
    _run_history(seed_telemetry)
    workflow = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": "2026-08-05"},
    )
    assert workflow.status_code == 201

    grid = fixed_demo_day_grid(date(2026, 8, 5))
    intraday_run = ForecastRun(
        id="fc_load_intraday_contract",
        park_id="park_demo_001",
        target=ForecastTarget.LOAD,
        purpose=ForecastPurpose.INTRADAY,
        issue_time=grid[48],
        data_cutoff_time=grid[48],
        base_plan_id=workflow.json()["data"]["plan_id"],
        horizon_start=grid[48],
        horizon_end=grid[-1] + (grid[1] - grid[0]),
        model_name="intraday_load_residual",
        model_version="intraday-v1",
        baseline_model="intraday_load_residual",
        status=RunStatus.SUCCEEDED,
        metrics=ForecastMetrics(),
        metrics_baseline=ForecastMetrics(),
        created_at=grid[48],
    )
    with session_scope() as session:
        ForecastRepository(session).create_run(
            intraday_run,
            [
                ForecastPoint(
                    run_id=intraday_run.id,
                    ts=grid[48],
                    p50=100.0,
                    confidence=Confidence.MEDIUM,
                    confidence_score=0.5,
                )
            ],
        )

    response = client.get(
        "/api/v1/forecasts/runs",
        params={"park_id": "park_demo_001", "purpose": "DAY_AHEAD"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total"] == 2
    assert {item["purpose"] for item in data["items"]} == {"DAY_AHEAD"}
