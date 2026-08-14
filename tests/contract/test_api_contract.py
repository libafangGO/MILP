"""API 契约测试。

覆盖 M1.1 的基础接口与 S1-03 的主数据接口；
电价与时序接入接口的契约测试见 test_integration_contracts.py。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def test_health_returns_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200

    body = response.json()
    assert set(body) == {"request_id", "data", "error"}
    assert body["error"] is None
    assert body["data"]["status"] == "ok"
    assert body["data"]["clock_mode"] == "REAL"


def test_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-Id": "req_fixed_001"})
    assert response.headers["X-Request-Id"] == "req_fixed_001"
    assert response.json()["request_id"] == "req_fixed_001"


def test_clock_state(client: TestClient) -> None:
    body = client.get("/api/v1/simulation/clock").json()
    data = body["data"]
    assert data["mode"] == "REAL"
    assert data["interval_minutes"] == 15
    assert data["is_running"] is True


def test_real_clock_rejects_simulation_step_control(client: TestClient) -> None:
    before = client.get("/api/v1/simulation/clock").json()["data"]["now"]
    response = client.post(
        "/api/v1/simulation/clock:control",
        json={"action": "STEP", "steps": 4},
    )

    assert response.status_code == 409
    assert client.get("/api/v1/simulation/clock").json()["data"]["now"] >= before


def test_clock_control_rejects_missing_speed(client: TestClient) -> None:
    response = client.post("/api/v1/simulation/clock:control", json={"action": "SET_SPEED"})
    assert response.status_code == 409


def test_park_configuration_matches_defaults(client: TestClient) -> None:
    body = client.get("/api/v1/parks/park_demo_001/configuration").json()
    data = body["data"]

    assert data["park"]["id"] == "park_demo_001"
    assert data["storage_spec"]["capacity_kwh"] == 4000.0
    assert data["storage_spec"]["soc_min_percent"] == 10.0
    assert data["storage_spec"]["soc_max_percent"] == 90.0
    assert data["grid_connection"]["capacity_kw"] == 6000.0
    assert len(data["assets"]) == 3
    assert len(data["meter_points"]) == 9
    assert any(point["metric"] == "weather.cloud_cover" for point in data["meter_points"])
    assert data["tariff_plan"]["is_demo"] is True, "演示电价必须标记，避免被当作结算依据"


def test_park_list(client: TestClient) -> None:
    data = client.get("/api/v1/parks").json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["id"] == "park_demo_001"


def test_unknown_park_returns_404(client: TestClient) -> None:
    response = client.get("/api/v1/parks/park_unknown/configuration")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_openapi_is_available(client: TestClient) -> None:
    schema = client.get("/api/v1/openapi.json").json()
    assert schema["info"]["version"] == "0.1.0"
    assert "/api/v1/simulation/clock" in schema["paths"]
    assert "/api/v1/scenarios" in schema["paths"]
    assert "/api/v1/tariffs" in schema["paths"]
    assert "/api/v1/telemetry:batch-ingest" in schema["paths"]

