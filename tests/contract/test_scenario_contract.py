from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def _create_scenario(client: TestClient, scenario_id: str = "scn_custom") -> dict:
    response = client.post(
        "/api/v1/scenarios",
        json={
            "id": scenario_id,
            "name": "自定义场景",
            "seed": 7701,
            "parameters": {"weather_type": "PARTLY_CLOUDY"},
        },
    )
    assert response.status_code == 201
    return response.json()["data"]


def test_no_builtin_scenarios_are_seeded(client: TestClient) -> None:
    response = client.get("/api/v1/scenarios")

    assert response.status_code == 200
    assert response.json()["data"]["items"] == []


def test_create_custom_scenario(client: TestClient) -> None:
    data = _create_scenario(client)

    assert data["id"] == "scn_custom"
    assert data["is_builtin"] is False


def test_copy_custom_scenario_merges_source_parameters(client: TestClient) -> None:
    client.post(
        "/api/v1/scenarios",
        json={
            "id": "scn_source_hot",
            "name": "高温源场景",
            "seed": 8101,
            "parameters": {"weather_type": "HOT_CLEAR", "temperature_offset_c": 8.0},
        },
    )

    response = client.post(
        "/api/v1/scenarios",
        json={
            "id": "scn_copied",
            "name": "复制场景",
            "created_from": "scn_source_hot",
            "seed": 8202,
            "parameters": {"temperature_offset_c": 10.0},
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["created_from"] == "scn_source_hot"
    assert data["is_builtin"] is False
    assert data["parameters"]["weather_type"] == "HOT_CLEAR"
    assert data["parameters"]["temperature_offset_c"] == 10.0


def test_running_scenario_persists_one_day_of_telemetry(client: TestClient) -> None:
    _create_scenario(client, "scn_run")

    response = client.post(
        "/api/v1/scenarios/scn_run:run",
        json={"start_date": "2026-08-05", "days": 1},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["scenario_id"] == "scn_run"
    assert data["generated_points"] == 864
    assert data["accepted_points"] == 864
    assert len(data["fingerprint"]) == 64

    query = client.get(
        "/api/v1/telemetry",
        params={
            "point_ids": ["mp_load_total"],
            "start": "2026-08-05T00:00:00+01:00",
            "end": "2026-08-06T00:00:00+01:00",
        },
    )
    result = query.json()["data"]
    assert result["total"] == 96
    assert {item["source"] for item in result["items"]} == {
        "CITYLEARN:baeda_3dem:scn_run"
    }


def test_running_scenario_without_citylearn_dataset_returns_clear_error(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    _create_scenario(client, "scn_err")
    monkeypatch.setenv("ENERGY_CITYLEARN_DATASET_DIR", str(tmp_path / "missing"))

    response = client.post(
        "/api/v1/scenarios/scn_err:run",
        json={"start_date": "2026-08-05", "days": 1},
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "CITYLEARN_DATASET_NOT_FOUND"
    assert "prepare_citylearn_dataset.py" in error["message"]


def test_running_same_scenario_twice_upserts_same_points(client: TestClient) -> None:
    _create_scenario(client, "scn_twice")
    payload = {"start_date": "2026-08-05", "days": 1}

    first = client.post("/api/v1/scenarios/scn_twice:run", json=payload).json()["data"]
    second = client.post("/api/v1/scenarios/scn_twice:run", json=payload).json()["data"]

    assert first["fingerprint"] == second["fingerprint"]
    query = client.get(
        "/api/v1/telemetry",
        params={
            "point_ids": ["mp_pv_power"],
            "start": "2026-08-05T00:00:00+01:00",
            "end": "2026-08-06T00:00:00+01:00",
        },
    )
    assert query.json()["data"]["total"] == 96


def test_running_many_days_chunks_telemetry_upsert(client: TestClient) -> None:
    _create_scenario(client, "scn_many")

    response = client.post(
        "/api/v1/scenarios/scn_many:run",
        json={"start_date": "2026-07-22", "days": 15},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["generated_points"] == 12960
    assert data["accepted_points"] == 12960
