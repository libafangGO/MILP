from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract


def _prepare_forecasts(client: TestClient, seed_telemetry) -> tuple[str, str]:
    seed_telemetry(date(2026, 7, 22), 15)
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
    seed_telemetry,
    load_run_id: str | None = None,
    pv_run_id: str | None = None,
) -> dict[str, object]:
    if load_run_id is None or pv_run_id is None:
        load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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
    seed_telemetry,
) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
    before = client.get(
        "/api/v1/telemetry",
        params={
            "point_ids": ["mp_load_total"],
            "start": "2026-08-05T00:00:00+02:00",
            "end": "2026-08-06T00:00:00+02:00",
        },
    ).json()["data"]["total"]

    data = _create_optimization_run(client, seed_telemetry, load_run_id, pv_run_id)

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
    assert data["summary"]["storage_start_cost_yuan"] == pytest.approx(
        data["summary"]["charge_start_cost_yuan"]
        + data["summary"]["discharge_start_cost_yuan"]
    )
    assert data["summary"]["net_benefit_yuan"] == pytest.approx(
        data["summary"]["gross_benefit_yuan"]
        - data["summary"]["degradation_cost_yuan"]
        - data["summary"]["storage_start_cost_yuan"]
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


def test_optimization_snapshot_resolves_device_parameters_at_plan_start(
    client: TestClient,
    seed_telemetry,
) -> None:
    configuration = client.get("/api/v1/parks/park_demo_001/configuration").json()["data"]
    update = client.put(
        "/api/v1/parks/park_demo_001/device-parameters",
        json={
            "effective_from": "2026-08-05T00:00:00+02:00",
            "storage_spec": {**configuration["storage_spec"], "capacity_kwh": 4500.0},
            "grid_connection": {**configuration["grid_connection"], "capacity_kw": 6200.0},
        },
    )
    assert update.status_code == 200

    created = _create_optimization_run(client, seed_telemetry)

    from energy_api.db.session import session_scope
    from energy_api.repositories import OptimizationRepository

    with session_scope() as session:
        stored = OptimizationRepository(session).get_plan(created["plan_id"])
    assert stored.snapshot_payload["storage_spec"]["capacity_kwh"] == 4500.0
    assert stored.snapshot_payload["grid_connection"]["capacity_kw"] == 6200.0


def test_optimization_snapshot_freezes_day_ahead_dispatch_parameters(
    client: TestClient,
    seed_telemetry,
) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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
            "parameter_version": "opt-param-v3",
            "initial_soc_percent": 50.0,
            "terminal_soc_policy": "EQUAL_INITIAL",
            "terminal_soc_tolerance_percent": 1.0,
            "dispatch_reserve_ratio": 0.2,
            "min_charge_kw": 30.0,
            "min_discharge_kw": 40.0,
            "charge_start_cost_yuan_per_start": 3.0,
            "discharge_start_cost_yuan_per_start": 5.0,
        },
    )
    assert response.status_code == 201

    from energy_api.db.session import session_scope
    from energy_api.repositories import OptimizationRepository

    plan_id = response.json()["data"]["plan_id"]
    with session_scope() as session:
        stored = OptimizationRepository(session).get_plan(plan_id)
    parameters = stored.snapshot_payload["parameters"]
    assert parameters["dispatch_reserve_ratio"] == 0.2
    assert parameters["min_charge_kw"] == 30.0
    assert parameters["min_discharge_kw"] == 40.0
    assert parameters["charge_start_cost_yuan_per_start"] == 3.0
    assert parameters["discharge_start_cost_yuan_per_start"] == 5.0


def test_optimization_run_and_plan_list_are_queryable(client: TestClient, seed_telemetry) -> None:
    data = _create_optimization_run(client, seed_telemetry)

    run = client.get(f"/api/v1/optimization/runs/{data['run_id']}").json()["data"]
    plans = client.get(
        "/api/v1/dispatch-plans",
        params={"park_id": "park_demo_001", "plan_date": "2026-08-05"},
    ).json()["data"]

    assert run["run_id"] == data["run_id"]
    assert run["plan_id"] == data["plan_id"]
    assert plans["total"] == 1
    assert plans["items"][0]["plan_id"] == data["plan_id"]


def test_publish_plan_changes_status_without_changing_points(
    client: TestClient,
    seed_telemetry,
) -> None:
    created = _create_optimization_run(client, seed_telemetry)
    plan_before = client.get(f"/api/v1/dispatch-plans/{created['plan_id']}").json()["data"]

    response = client.post(f"/api/v1/dispatch-plans/{created['plan_id']}:publish")

    assert response.status_code == 200
    assert response.json()["data"]["plan_status"] == "PUBLISHED_SIMULATION"
    plan_after = client.get(f"/api/v1/dispatch-plans/{created['plan_id']}").json()["data"]
    assert plan_after["points"] == plan_before["points"]


def test_recalculate_creates_new_version_and_keeps_original(
    client: TestClient,
    seed_telemetry,
) -> None:
    created = _create_optimization_run(client, seed_telemetry)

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


def test_optimization_accepts_demand_capacity_strategy(client: TestClient, seed_telemetry) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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


def test_optimization_accepts_economic_optimal_strategy(client: TestClient, seed_telemetry) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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


def test_optimization_accepts_demand_response_strategy(client: TestClient, seed_telemetry) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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
            "dr_baseline_source": "EXTERNAL",
            "dr_baseline_grid_import_kw": [3200.0] * 96,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert sum(point["dr_kw"] for point in data["points"]) > 0


def test_optimization_accepts_comprehensive_value_strategy(
    client: TestClient,
    seed_telemetry,
) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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
            "dr_baseline_source": "EXTERNAL",
            "dr_baseline_grid_import_kw": [3200.0] * 96,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert len(data["points"]) == 96
    assert sum(point["dr_kw"] for point in data["points"]) > 0


def test_optimization_returns_json_error_for_infeasible_capacity_constraint(
    client: TestClient,
    seed_telemetry,
) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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
            "grid_import_cap_kw": 1.0,
        },
    )

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["error"]["code"] == "INFEASIBLE"


def test_optimization_rejects_demand_capacity_profile_without_enabled_control(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+02:00",
            "forecast_run_ids": {"load": "unused", "pv": "unused"},
            "tariff_plan_id": "tariff_eu_de_lu_demo_2026",
            "objective_profile": "DEMAND_CAPACITY_CONTROL",
            "initial_soc_percent": 50.0,
        },
    )

    assert response.status_code == 422
    assert "至少设置购电峰值上限或需量价格" in response.text


def test_optimization_rejects_dr_target_above_available_window(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+02:00",
            "forecast_run_ids": {"load": "unused", "pv": "unused"},
            "tariff_plan_id": "tariff_eu_de_lu_demo_2026",
            "objective_profile": "DEMAND_RESPONSE",
            "initial_soc_percent": 50.0,
            "dr_start_time": "18:00",
            "dr_end_time": "19:00",
            "dr_max_kw": 180.0,
            "dr_energy_kwh": 181.0,
            "dr_execution_cost_yuan_per_kwh": 0.65,
        },
    )

    assert response.status_code == 422
    assert "Value error" in response.text


def test_demand_response_requires_independent_baseline(
    client: TestClient,
    seed_telemetry,
) -> None:
    """防止 DR 把含 DR 动作的本次最终计划当作基线而重复扣减。"""
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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
            "dr_baseline_source": "REFERENCE_PLAN",
        },
    )

    assert response.status_code == 422
    assert "reference_plan_id" in response.text


def test_optimization_snapshot_persists_resolved_external_dr_baseline(
    client: TestClient,
    seed_telemetry,
) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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
            "dr_baseline_source": "EXTERNAL",
            "dr_baseline_grid_import_kw": [3200.0] * 96,
        },
    )
    assert response.status_code == 201

    from energy_api.db.session import session_scope
    from energy_api.repositories import OptimizationRepository

    with session_scope() as session:
        stored = OptimizationRepository(session).get_plan(response.json()["data"]["plan_id"])
    commitments = stored.snapshot_payload["execution_commitments"]
    assert commitments["terminal_soc_target_percent"] == 50.0
    assert commitments["terminal_soc_tolerance_percent"] == 5.0
    assert commitments["demand_response"]["baseline_source"] == "EXTERNAL"
    assert commitments["demand_response"]["baseline_grid_import_kw"][72] == 3200.0


def test_optimization_rejects_comprehensive_profile_without_both_controls(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+02:00",
            "forecast_run_ids": {"load": "unused", "pv": "unused"},
            "tariff_plan_id": "tariff_eu_de_lu_demo_2026",
            "objective_profile": "COMPREHENSIVE_VALUE",
            "initial_soc_percent": 50.0,
            "grid_import_cap_kw": 1200.0,
            "dr_start_time": "18:00",
            "dr_end_time": "21:00",
            "dr_max_kw": 180.0,
            "dr_energy_kwh": 360.0,
            "dr_execution_cost_yuan_per_kwh": 0.65,
        },
    )

    assert response.status_code == 422
    assert "Value error" in response.text


def test_optimization_applies_storage_operating_configuration_to_snapshot(
    client: TestClient,
    seed_telemetry,
) -> None:
    load_run_id, pv_run_id = _prepare_forecasts(client, seed_telemetry)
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
            "terminal_soc_policy": "EQUAL_INITIAL",
            "storage_capacity_kwh": 3500.0,
            "storage_soc_min_percent": 49.0,
            "storage_soc_max_percent": 51.0,
            "storage_eta_charge": 0.92,
            "storage_eta_discharge": 0.93,
        },
    )

    assert response.status_code == 201
    points = response.json()["data"]["points"]
    assert min(point["planned_soc_percent"] for point in points) >= 49.0 - 1e-6
    assert max(point["planned_soc_percent"] for point in points) <= 51.0 + 1e-6
