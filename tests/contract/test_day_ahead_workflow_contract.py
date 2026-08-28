from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def test_day_ahead_workflow_runs_forecast_optimize_and_publish(
    client: TestClient,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 7, 22), 15)
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "plan_date": "2026-08-05",
            "initial_soc_percent": 50.0,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["park_id"] == "park_demo_001"
    assert data["plan_date"] == "2026-08-05"
    assert data["load_forecast_run_id"].startswith("fc_load_")
    assert data["pv_forecast_run_id"].startswith("fc_pv_")
    assert data["plan_id"].startswith("plan_")
    assert data["plan_status"] == "PUBLISHED_SIMULATION"
    assert data["point_count"] == 96
    assert data["net_benefit_yuan"] > 0

    plan = client.get(f"/api/v1/dispatch-plans/{data['plan_id']}").json()["data"]
    assert plan["plan_status"] == "PUBLISHED_SIMULATION"
    assert len(plan["points"]) == 96


def test_day_ahead_workflow_uses_simulation_clock_date_by_default(
    client: TestClient,
    seed_telemetry,
) -> None:
    clock = client.get("/api/v1/simulation/clock").json()["data"]
    expected_plan_date = date.fromisoformat(clock["now"][:10])
    seed_telemetry(expected_plan_date - timedelta(days=15), 17)

    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001"},
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["plan_date"] == expected_plan_date.isoformat()


def test_day_ahead_workflow_accepts_frontend_friendly_alias(
    client: TestClient,
    seed_telemetry,
) -> None:
    clock = client.get("/api/v1/simulation/clock").json()["data"]
    plan_date = date.fromisoformat(clock["now"][:10])
    seed_telemetry(plan_date - timedelta(days=15), 17)

    response = client.post(
        "/api/v1/workflows/day-ahead/run",
        json={"park_id": "park_demo_001"},
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["load_forecast_run_id"].startswith("fc_load_")
    assert data["pv_forecast_run_id"].startswith("fc_pv_")
    assert data["plan_status"] == "PUBLISHED_SIMULATION"


def test_day_ahead_workflow_can_run_seven_simulation_days(
    client: TestClient,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 7, 21), 22)
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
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


def test_day_ahead_workflow_uses_plan_snapshot_for_execution(
    client: TestClient,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 7, 22), 15)
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "plan_date": "2026-08-05",
        },
    )

    assert response.status_code == 201
    workflow = response.json()["data"]
    review = client.get(
        "/api/v1/reviews/daily",
        params={"park_id": "park_demo_001", "day": "2026-08-05"},
    ).json()["data"]

    assert review["plan_id"] == workflow["plan_id"]
    assert all("status" in point for point in review["execution_points"])


def test_day_ahead_workflow_replays_actual_load_pv_while_following_plan_power(
    client: TestClient,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 7, 22), 15)
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": "2026-08-05"},
    )

    assert response.status_code == 201
    view = client.get(
        "/api/v1/parks/park_demo_001/strategy-day-view",
        params={"day": "2026-08-05"},
    ).json()["data"]
    soc_plan = [point["value"] for point in view["storage"]["soc_plan"]]
    soc_actual = [point["value"] for point in view["storage"]["soc_actual"]]

    assert all(
        abs(plan - actual) <= 1e-3
        for plan, actual in zip(soc_plan, soc_actual, strict=True)
        if plan is not None and actual is not None
    )
    assert all(
        point["planned_kw"] == pytest.approx(point["executed_kw"])
        for point in view["storage"]["execution"]
    )
    assert all(
        "PLANNED_GRID_CORRECTION" not in point["reason_codes"]
        for point in view["storage"]["execution"]
    )


def test_day_ahead_workflow_runs_on_europe_dst_start_day(
    client: TestClient,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 3, 15), 15)
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "plan_date": "2026-03-29",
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
