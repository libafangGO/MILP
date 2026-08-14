from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def test_day_ahead_workflow_runs_forecast_optimize_and_publish(client: TestClient) -> None:
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "scenario_id": "scn_S01",
            "plan_date": "2026-08-05",
            "history_days": 15,
            "initial_soc_percent": 50.0,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["park_id"] == "park_demo_001"
    assert data["plan_date"] == "2026-08-05"
    assert data["scenario"]["scenario_id"] == "scn_S01"
    assert data["scenario"]["days"] == 15
    assert data["load_forecast_run_id"].startswith("fc_load_")
    assert data["pv_forecast_run_id"].startswith("fc_pv_")
    assert data["plan_id"].startswith("plan_")
    assert data["plan_status"] == "PUBLISHED_SIMULATION"
    assert data["point_count"] == 96
    assert data["net_benefit_yuan"] > 0

    plan = client.get(f"/api/v1/dispatch-plans/{data['plan_id']}").json()["data"]
    assert plan["plan_status"] == "PUBLISHED_SIMULATION"
    assert len(plan["points"]) == 96


def test_day_ahead_workflow_replaces_legacy_generator_with_citylearn_provider(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "scenario_id": "scn_S01",
            "plan_date": "2026-08-05",
            "history_days": 15,
            "initial_soc_percent": 50.0,
        },
    )

    assert response.status_code == 201

    telemetry = client.get(
        "/api/v1/telemetry",
        params=[
            ("point_ids", "mp_load_total"),
            ("point_ids", "mp_grid_import"),
            ("point_ids", "mp_storage_soc"),
            ("start", "2026-08-05T00:00:00+02:00"),
            ("end", "2026-08-06T00:00:00+02:00"),
        ],
    )
    assert telemetry.status_code == 200
    items = telemetry.json()["data"]["items"]
    assert len(items) == 288
    assert {item["point_id"] for item in items} == {
        "mp_load_total",
        "mp_grid_import",
        "mp_storage_soc",
    }
    assert {item["source"] for item in items} == {
        "CITYLEARN:baeda_3dem:scn_S01"
    }
    assert all("+02:00" in item["ts"] for item in items)


def test_day_ahead_workflow_uses_simulation_clock_date_by_default(client: TestClient) -> None:
    clock = client.get("/api/v1/simulation/clock").json()["data"]
    expected_plan_date = clock["now"][:10]

    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "scenario_id": "scn_S03"},
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["plan_date"] == expected_plan_date
    assert data["scenario"]["scenario_id"] == "scn_S03"


def test_day_ahead_workflow_accepts_frontend_friendly_alias(client: TestClient) -> None:
    response = client.post(
        "/api/v1/workflows/day-ahead/run",
        json={"park_id": "park_demo_001", "scenario_id": "scn_S02"},
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["scenario"]["scenario_id"] == "scn_S02"
    assert data["load_forecast_run_id"].startswith("fc_load_")
    assert data["pv_forecast_run_id"].startswith("fc_pv_")
    assert data["plan_status"] == "PUBLISHED_SIMULATION"


def test_day_ahead_workflow_can_run_seven_simulation_days(client: TestClient) -> None:
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "scenario_id": "scn_S01",
            "plan_date": "2026-08-05",
            "run_days": 7,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["run_days"] == 7
    assert len(data["days"]) == 7
    assert [item["plan_date"] for item in data["days"]] == [
        "2026-08-05",
        "2026-08-06",
        "2026-08-07",
        "2026-08-08",
        "2026-08-09",
        "2026-08-10",
        "2026-08-11",
    ]
    assert all(item["plan_status"] == "PUBLISHED_SIMULATION" for item in data["days"])
    assert all(item["point_count"] == 96 for item in data["days"])


def test_day_ahead_workflow_runs_on_europe_dst_start_day(client: TestClient) -> None:
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "scenario_id": "scn_S01",
            "plan_date": "2026-03-29",
            "history_days": 15,
            "initial_soc_percent": 50.0,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["plan_date"] == "2026-03-29"
    assert data["point_count"] == 96

    plan = client.get(f"/api/v1/dispatch-plans/{data['plan_id']}").json()["data"]
    timestamps = [point["time"] for point in plan["points"]]
    assert len(timestamps) == 96
    assert len(set(timestamps)) == 96
