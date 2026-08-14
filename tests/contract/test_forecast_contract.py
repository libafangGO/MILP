from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def _run_history(client: TestClient) -> None:
    client.post(
        "/api/v1/scenarios/scn_S01:run",
        json={"start_date": "2026-07-22", "days": 15},
    )


def test_create_load_forecast_run_persists_96_points(client: TestClient) -> None:
    _run_history(client)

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


def test_create_pv_forecast_uses_weather_and_keeps_night_zero(client: TestClient) -> None:
    _run_history(client)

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
    assert data["run"]["model_name"] == "pv_physical_irradiance"
    assert len(data["points"]) == 96
    assert data["points"][0]["p50"] == 0.0
    assert data["points"][-1]["p50"] == 0.0
    assert max(point["p50"] for point in data["points"]) > 1000.0


def test_forecast_runs_are_listed_without_writing_telemetry(client: TestClient) -> None:
    _run_history(client)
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
