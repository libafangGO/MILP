from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def test_device_parameter_update_creates_new_current_version(client: TestClient) -> None:
    configuration = client.get("/api/v1/parks/park_demo_001/configuration").json()["data"]
    storage_spec = {**configuration["storage_spec"], "capacity_kwh": 4500.0}
    grid_connection = {**configuration["grid_connection"], "capacity_kw": 6200.0}

    response = client.put(
        "/api/v1/parks/park_demo_001/device-parameters",
        json={"storage_spec": storage_spec, "grid_connection": grid_connection},
    )

    assert response.status_code == 200
    assert response.json()["data"]["version"] == 1
    assert response.json()["data"]["storage_spec"]["capacity_kwh"] == 4500.0
    current = client.get("/api/v1/parks/park_demo_001/configuration").json()["data"]
    assert current["storage_spec"]["capacity_kwh"] == 4500.0
