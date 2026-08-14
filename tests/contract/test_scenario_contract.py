from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

pytestmark = pytest.mark.contract


def test_seed_adds_scenarios_when_default_park_already_exists(db_session: Session) -> None:
    from energy_api.db.models import ScenarioRow
    from energy_api.seed import seed_default_park

    seed_default_park(db_session)
    db_session.query(ScenarioRow).delete()
    db_session.flush()

    seed_default_park(db_session)

    assert db_session.query(ScenarioRow).count() == 6


def test_lists_six_builtin_scenarios(client: TestClient) -> None:
    response = client.get("/api/v1/scenarios")

    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert [item["id"] for item in items] == [
        "scn_S01",
        "scn_S02",
        "scn_S03",
        "scn_S04",
        "scn_S05",
        "scn_S06",
    ]
    assert all(item["is_builtin"] for item in items)


def test_can_copy_builtin_scenario_without_mutating_source(client: TestClient) -> None:
    payload = {
        "id": "scn_custom_hot",
        "name": "高温复制场景",
        "created_from": "scn_S02",
        "seed": 8802,
        "parameters": {"temperature_offset_c": 10.0},
    }

    response = client.post("/api/v1/scenarios", json=payload)

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["id"] == "scn_custom_hot"
    assert data["is_builtin"] is False
    assert data["created_from"] == "scn_S02"
    assert data["parameters"]["weather_type"] == "HOT_CLEAR"
    assert data["parameters"]["temperature_offset_c"] == 10.0

    source = client.get("/api/v1/scenarios").json()["data"]["items"][1]
    assert source["id"] == "scn_S02"
    assert source["is_builtin"] is True
    assert source["parameters"]["temperature_offset_c"] == 8.0


def test_running_scenario_persists_one_day_of_telemetry(client: TestClient) -> None:
    response = client.post(
        "/api/v1/scenarios/scn_S01:run",
        json={"start_date": "2026-08-05", "days": 1},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["scenario_id"] == "scn_S01"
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
        "CITYLEARN:baeda_3dem:scn_S01"
    }


def test_running_scenario_without_citylearn_dataset_returns_clear_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("ENERGY_CITYLEARN_DATASET_DIR", str(tmp_path / "missing"))

    response = client.post(
        "/api/v1/scenarios/scn_S01:run",
        json={"start_date": "2026-08-05", "days": 1},
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "CITYLEARN_DATASET_NOT_FOUND"
    assert "prepare_citylearn_dataset.py" in error["message"]


def test_running_same_scenario_twice_upserts_same_points(client: TestClient) -> None:
    payload = {"start_date": "2026-08-05", "days": 1}

    first = client.post("/api/v1/scenarios/scn_S03:run", json=payload).json()["data"]
    second = client.post("/api/v1/scenarios/scn_S03:run", json=payload).json()["data"]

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
    response = client.post(
        "/api/v1/scenarios/scn_S01:run",
        json={"start_date": "2026-07-22", "days": 15},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["generated_points"] == 12960
    assert data["accepted_points"] == 12960
