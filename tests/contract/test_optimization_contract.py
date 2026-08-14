from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def _prepare_forecasts(client: TestClient) -> tuple[str, str]:
    client.post(
        "/api/v1/scenarios/scn_S01:run",
        json={"start_date": "2026-07-22", "days": 15},
    )
    load = client.post(
        "/api/v1/forecasts/runs",
        json={
            "park_id": "park_demo_001",
            "target": "LOAD",
            "horizon_start": "2026-08-05T00:00:00+02:00",
        },
    ).json()["data"]["run"]
    pv = client.post(
        "/api/v1/forecasts/runs",
        json={
            "park_id": "park_demo_001",
            "target": "PV",
            "horizon_start": "2026-08-05T00:00:00+02:00",
        },
    ).json()["data"]["run"]
    return load["id"], pv["id"]


def _create_optimization_run(
    client: TestClient,
    load_run_id: str | None = None,
    pv_run_id: str | None = None,
) -> dict[str, object]:
    if load_run_id is None or pv_run_id is None:
        load_run_id, pv_run_id = _prepare_forecasts(client)
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+02:00",
            "interval_minutes": 15,
            "forecast_run_ids": {"load": load_run_id, "pv": pv_run_id},
            "tariff_plan_id": "tariff_eu_de_lu_demo_2026",
            "objective_profile": "STAGE_1_ARBITRAGE",
            "parameter_version": "opt-param-v1",
            "initial_soc_percent": 50.0,
            "terminal_soc_policy": "EQUAL_INITIAL",
            "terminal_soc_tolerance_percent": 1.0,
        },
    )
    assert response.status_code == 201
    return response.json()["data"]  # type: ignore[no-any-return]


def test_create_optimization_run_returns_persisted_96_point_plan(
    client: TestClient,
) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client)
    before = client.get(
        "/api/v1/telemetry",
        params={
            "point_ids": ["mp_load_total"],
            "start": "2026-08-05T00:00:00+02:00",
            "end": "2026-08-06T00:00:00+02:00",
        },
    ).json()["data"]["total"]

    data = _create_optimization_run(client, load_run_id, pv_run_id)

    assert data["objective_profile"] == "STAGE_1_ARBITRAGE"
    assert data["status"] == "OPTIMAL"
    assert data["solver"] == "HiGHS"
    assert len(data["points"]) == 96
    assert data["points"][0]["storage_power_kw"] == pytest.approx(
        data["points"][0]["discharge_kw"] - data["points"][0]["charge_kw"]
    )
    assert data["summary"]["gross_benefit_yuan"] == pytest.approx(
        data["summary"]["baseline_cost_yuan"] - data["summary"]["optimized_cost_yuan"]
    )

    fetched = client.get(f"/api/v1/dispatch-plans/{data['plan_id']}").json()["data"]
    assert fetched["plan_id"] == data["plan_id"]
    assert fetched["run_id"] == data["run_id"]
    assert len(fetched["points"]) == 96

    after = client.get(
        "/api/v1/telemetry",
        params={
            "point_ids": ["mp_load_total"],
            "start": "2026-08-05T00:00:00+02:00",
            "end": "2026-08-06T00:00:00+02:00",
        },
    ).json()["data"]["total"]
    assert after == before


def test_optimization_run_and_plan_list_are_queryable(client: TestClient) -> None:
    data = _create_optimization_run(client)

    run = client.get(f"/api/v1/optimization/runs/{data['run_id']}").json()["data"]
    plans = client.get(
        "/api/v1/dispatch-plans",
        params={"park_id": "park_demo_001", "plan_date": "2026-08-05"},
    ).json()["data"]

    assert run["run_id"] == data["run_id"]
    assert run["plan_id"] == data["plan_id"]
    assert plans["total"] == 1
    assert plans["items"][0]["plan_id"] == data["plan_id"]


def test_publish_plan_changes_status_without_changing_points(client: TestClient) -> None:
    created = _create_optimization_run(client)
    plan_before = client.get(f"/api/v1/dispatch-plans/{created['plan_id']}").json()["data"]

    response = client.post(f"/api/v1/dispatch-plans/{created['plan_id']}:publish")

    assert response.status_code == 200
    assert response.json()["data"]["plan_status"] == "PUBLISHED_SIMULATION"
    plan_after = client.get(f"/api/v1/dispatch-plans/{created['plan_id']}").json()["data"]
    assert plan_after["points"] == plan_before["points"]


def test_recalculate_creates_new_version_and_keeps_original(client: TestClient) -> None:
    created = _create_optimization_run(client)

    response = client.post(
        f"/api/v1/dispatch-plans/{created['plan_id']}:recalculate",
        json={"terminal_soc_tolerance_percent": 1.0},
    )

    assert response.status_code == 201
    recalculated = response.json()["data"]
    assert recalculated["plan_id"] != created["plan_id"]
    assert recalculated["version"] == created["version"] + 1
    original = client.get(f"/api/v1/dispatch-plans/{created['plan_id']}").json()["data"]
    assert original["version"] == created["version"]


def test_optimization_accepts_demand_capacity_strategy(client: TestClient) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client)
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+02:00",
            "forecast_run_ids": {"load": load_run_id, "pv": pv_run_id},
            "tariff_plan_id": "tariff_eu_de_lu_demo_2026",
            "objective_profile": "DEMAND_CAPACITY_CONTROL",
            "initial_soc_percent": 50.0,
            "grid_import_cap_kw": 5800.0,
            "demand_price_yuan_per_kw_day": 0.1,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert len(data["points"]) == 96
    assert max(point["grid_import_kw"] for point in data["points"]) <= 5800.0
    assert "pv_curtail_kw" in data["points"][0]
    assert "dr_kw" in data["points"][0]


def test_optimization_accepts_economic_optimal_strategy(client: TestClient) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client)
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+02:00",
            "forecast_run_ids": {"load": load_run_id, "pv": pv_run_id},
            "tariff_plan_id": "tariff_eu_de_lu_demo_2026",
            "objective_profile": "ECONOMIC_OPTIMAL",
            "initial_soc_percent": 50.0,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["objective_profile"] == "ECONOMIC_OPTIMAL"
    assert data["status"] == "OPTIMAL"
    assert len(data["points"]) == 96


def test_optimization_accepts_demand_response_strategy(client: TestClient) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client)
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+02:00",
            "forecast_run_ids": {"load": load_run_id, "pv": pv_run_id},
            "tariff_plan_id": "tariff_eu_de_lu_demo_2026",
            "objective_profile": "DEMAND_RESPONSE",
            "initial_soc_percent": 50.0,
            "dr_start_time": "18:00",
            "dr_end_time": "21:00",
            "dr_max_kw": 180.0,
            "dr_energy_kwh": 360.0,
            "dr_execution_cost_yuan_per_kwh": 0.65,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert sum(point["dr_kw"] for point in data["points"]) > 0


def test_optimization_accepts_comprehensive_value_strategy(client: TestClient) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client)
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+02:00",
            "forecast_run_ids": {"load": load_run_id, "pv": pv_run_id},
            "tariff_plan_id": "tariff_eu_de_lu_demo_2026",
            "objective_profile": "COMPREHENSIVE_VALUE",
            "initial_soc_percent": 50.0,
            "grid_import_cap_kw": 5800.0,
            "demand_price_yuan_per_kw_day": 0.1,
            "dr_start_time": "18:00",
            "dr_end_time": "21:00",
            "dr_max_kw": 180.0,
            "dr_energy_kwh": 360.0,
            "dr_execution_cost_yuan_per_kwh": 0.65,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert len(data["points"]) == 96
    assert sum(point["dr_kw"] for point in data["points"]) > 0

