from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def test_daily_review_returns_execution_points_and_benefit(client: TestClient) -> None:
    workflow = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "scenario_id": "scn_S01", "plan_date": "2026-08-05"},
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
    assert data["execution_points"][0]["planned_kw"] == pytest.approx(
        data["execution_points"][0]["actual_kw"]
    )
    assert data["execution_points"][0]["planned_soc_percent"] == pytest.approx(
        data["execution_points"][0]["actual_soc_percent"]
    )
    assert data["execution_points"][0]["status"] == "ON_TRACK"
    assert data["benefit"]["net_benefit_yuan"] == pytest.approx(workflow["net_benefit_yuan"])
