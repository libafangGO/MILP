from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def test_daily_review_returns_execution_points_and_benefit(
    client: TestClient,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 7, 22), 15)
    workflow = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": "2026-08-05"},
    ).json()["data"]

    response = client.get(
        "/api/v1/reviews/daily",
        params={"park_id": "park_demo_001", "day": "2026-08-05"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["plan_id"] == workflow["plan_id"]
    assert data["plan_status"] == "PUBLISHED_SIMULATION"
    assert len(data["execution_points"]) == 96
    assert all(
        point["planned_kw"] == pytest.approx(point["actual_kw"])
        for point in data["execution_points"]
    )
    assert all(
        10.0 <= point["actual_soc_percent"] <= 90.0
        for point in data["execution_points"]
    )
    assert {point["status"] for point in data["execution_points"]} <= {
        "ON_TRACK",
        "DEVIATED",
    }
    assert all(point["status"] == "ON_TRACK" for point in data["execution_points"])
    assert data["benefit"]["net_benefit_yuan"] == pytest.approx(workflow["net_benefit_yuan"])
