from __future__ import annotations

from datetime import date, timedelta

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


def _create_optimization_run(client: TestClient) -> dict[str, object]:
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


def test_benefits_summary_returns_latest_plan_benefit(client: TestClient) -> None:
    created = _create_optimization_run(client)

    response = client.get("/api/v1/benefits/summary", params={"park_id": "park_demo_001"})

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["plan_id"] == created["plan_id"]
    assert data["net_benefit_yuan"] == pytest.approx(created["summary"]["net_benefit_yuan"])
    assert data["gross_benefit_yuan"] == pytest.approx(
        data["baseline_cost_yuan"] - data["optimized_cost_yuan"]
    )


def test_overview_and_energy_flow_return_current_state(client: TestClient) -> None:
    created = _create_optimization_run(client)

    overview = client.get("/api/v1/parks/park_demo_001/overview")
    flow = client.get("/api/v1/parks/park_demo_001/energy-flow")

    assert overview.status_code == 200
    overview_data = overview.json()["data"]
    assert overview_data["park_id"] == "park_demo_001"
    assert overview_data["latest_plan_id"] == created["plan_id"]
    assert overview_data["load_kw"] > 0
    assert overview_data["soc_percent"] >= 0
    assert "risk_notes" in overview_data
    assert flow.status_code == 200
    branches = flow.json()["data"]["branches"]
    assert {branch["id"] for branch in branches} >= {
        "pv_to_bus",
        "grid_to_bus",
        "storage_to_bus",
    }


def test_assets_list_and_availability_update(client: TestClient) -> None:
    listed = client.get("/api/v1/assets", params={"park_id": "park_demo_001"})
    assert listed.status_code == 200
    storage = next(asset for asset in listed.json()["data"]["items"] if asset["type"] == "STORAGE")

    updated = client.put(
        f"/api/v1/assets/{storage['id']}/availability",
        json={
            "status": "DERATED",
            "max_charge_kw": 1200.0,
            "max_discharge_kw": 1100.0,
        },
    )

    assert updated.status_code == 200
    data = updated.json()["data"]
    assert data["status"] == "DERATED"
    assert data["storage_spec"]["max_charge_kw"] == 1200.0
    assert data["storage_spec"]["max_discharge_kw"] == 1100.0


def test_display_summary_returns_backend_aggregated_daily_energy(client: TestClient) -> None:
    _create_optimization_run(client)

    response = client.get(
        "/api/v1/parks/park_demo_001/display-summary",
        params={"day": "2026-08-05"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["park_id"] == "park_demo_001"
    assert data["period_start"] == "2026-08-05T00:00:00+02:00"
    assert data["interval_minutes"] == 15
    assert data["energy"]["load_kwh"] > 0
    assert data["energy"]["pv_generation_kwh"] >= 0
    assert data["energy"]["grid_import_kwh"] >= 0
    assert data["energy"]["grid_export_kwh"] >= 0
    assert data["energy"]["storage_charge_kwh"] >= 0
    assert data["energy"]["storage_discharge_kwh"] >= 0
    assert data["weather"]["condition"] in {"晴", "多云", "阴", "雨"}
    assert data["indicators"]["pv_self_use_rate_percent"] >= 0
    assert data["indicators"]["grid_dependence_rate_percent"] >= 0
    assert len(data["series"]) == 96
    assert {"grid_import_kw", "grid_export_kw", "storage_power_kw"} <= set(
        data["series"][0]
    )


def test_display_summary_merges_published_milp_execution_storage_curve(
    client: TestClient,
) -> None:
    _create_optimization_run(client)

    response = client.get(
        "/api/v1/parks/park_demo_001/display-summary",
        params={"day": "2026-08-05"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    storage_values = [point["storage_power_kw"] for point in data["series"]]
    soc_values = [point["soc_percent"] for point in data["series"]]
    assert any(value < -1.0 for value in storage_values)
    assert any(value > 1.0 for value in storage_values)
    assert data["energy"]["storage_charge_kwh"] > 0
    assert data["energy"]["storage_discharge_kwh"] > 0
    assert len(set(round(value, 3) for value in soc_values)) > 1


def test_energy_day_view_contract_returns_96_slots_and_selection_metadata(
    client: TestClient,
) -> None:
    _run_day_ahead(client, date(2026, 8, 19))

    response = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": "2026-08-19", "slot": "05:00"},
    )

    assert response.status_code == 200
    body = response.json()["data"]
    assert body["day_status"] == "TODAY"
    assert body["selected_slot_start"].endswith("05:00:00+02:00")
    assert body["as_of"].endswith("05:15:00+02:00")
    assert body["selection_source"] == "ACTUAL_EXECUTION"
    assert len(body["timeline"]) == 96
    assert body["interval_minutes"] == 15
    assert body["availability"]["available"] is True
    assert body["snapshot"] is not None


def test_energy_day_view_marks_history_today_future_sources(
    client: TestClient,
) -> None:
    today = _current_clock_date(client)
    history_day = today - timedelta(days=1)
    future_day = today + timedelta(days=1)
    for plan_date in (history_day, today, future_day):
        _run_day_ahead(client, plan_date)

    history = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": history_day.isoformat(), "slot": "10:00"},
    )
    current_actual = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": today.isoformat(), "slot": "00:00"},
    )
    current_future = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": today.isoformat(), "slot": "23:45"},
    )
    future = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": future_day.isoformat(), "slot": "00:00"},
    )

    assert history.status_code == 200
    assert current_actual.status_code == 200
    assert current_future.status_code == 200
    assert future.status_code == 200

    history_data = history.json()["data"]
    current_actual_data = current_actual.json()["data"]
    current_future_data = current_future.json()["data"]
    future_data = future.json()["data"]

    assert history_data["day_status"] == "HISTORY"
    assert history_data["selection_source"] == "ACTUAL_EXECUTION"
    assert {point["source"] for point in history_data["timeline"]} == {
        "ACTUAL_EXECUTION"
    }

    assert current_actual_data["day_status"] == "TODAY"
    assert current_actual_data["selection_source"] == "ACTUAL_EXECUTION"
    assert current_actual_data["timeline"][0]["source"] == "ACTUAL_EXECUTION"

    assert current_future_data["day_status"] == "TODAY"
    assert current_future_data["selection_source"] == "FORECAST_PLAN"
    assert current_future_data["timeline"][-1]["source"] == "FORECAST_PLAN"

    assert future_data["day_status"] == "FUTURE"
    assert future_data["selection_source"] == "FORECAST_PLAN"
    assert {point["source"] for point in future_data["timeline"]} == {"FORECAST_PLAN"}


def test_energy_day_view_reports_unavailable_when_future_inputs_are_missing(
    client: TestClient,
) -> None:
    missing_day = _current_clock_date(client) + timedelta(days=2)

    response = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": missing_day.isoformat(), "slot": "00:00"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["day_status"] == "FUTURE"
    assert data["availability"]["available"] is False
    assert "缺少" in data["availability"]["reason"]
    assert data["snapshot"] is None
    assert len(data["timeline"]) == 96


def test_energy_day_view_selected_slot_as_of_is_interval_end(
    client: TestClient,
) -> None:
    plan_date = _current_clock_date(client) + timedelta(days=1)
    _run_day_ahead(client, plan_date)

    response = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": plan_date.isoformat(), "slot": "10:00"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["selected_slot_start"].endswith("10:00:00+02:00")
    assert data["as_of"].endswith("10:15:00+02:00")


def test_benefit_trend_uses_persisted_milp_results(client: TestClient) -> None:
    created = _create_optimization_run(client)

    response = client.get(
        "/api/v1/benefits/trend",
        params={"park_id": "park_demo_001", "days": 30},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["source"] == "SIMULATION_MILP"
    assert data["simulated_month_net_benefit_yuan"] == pytest.approx(
        data["items"][0]["net_benefit_yuan"]
    )
    assert data["days"] == 30
    assert data["items"] == [
        {
            "period_start": "2026-08-05",
            "plan_id": created["plan_id"],
            "objective_profile": "STAGE_1_ARBITRAGE",
            "gross_benefit_yuan": pytest.approx(created["summary"]["gross_benefit_yuan"]),
            "degradation_cost_yuan": pytest.approx(
                created["summary"]["degradation_cost_yuan"]
            ),
            "net_benefit_yuan": pytest.approx(created["summary"]["net_benefit_yuan"]),
        }
    ]


def test_strategy_recommendation_is_deterministic_and_read_only(client: TestClient) -> None:
    created = _create_optimization_run(client)

    response = client.get("/api/v1/parks/park_demo_001/strategy-recommendation")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["recommended_profile"] == "ECONOMIC_OPTIMAL"
    assert data["reason_codes"] == ["ECONOMIC_OPERATION"]
    assert {item["objective_profile"] for item in data["profiles"]} == {
        "ECONOMIC_OPTIMAL",
        "DEMAND_CAPACITY_CONTROL",
        "DEMAND_RESPONSE",
        "COMPREHENSIVE_VALUE",
    }
    economic = next(
        item for item in data["profiles"] if item["objective_profile"] == "ECONOMIC_OPTIMAL"
    )
    assert economic["plan_id"] == created["plan_id"]
    assert all(
        item["plan_id"] is None
        for item in data["profiles"]
        if item["objective_profile"] != "ECONOMIC_OPTIMAL"
    )

    plans = client.get(
        "/api/v1/dispatch-plans", params={"park_id": "park_demo_001"}
    ).json()["data"]
    assert plans["total"] == 1
    assert plans["items"][0]["plan_id"] == created["plan_id"]


def test_strategy_recommendation_can_be_scoped_to_plan_date(client: TestClient) -> None:
    created = _create_optimization_run(client)
    later = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "scenario_id": "scn_S01",
            "plan_date": "2026-08-06",
        },
    )
    assert later.status_code == 201

    response = client.get(
        "/api/v1/parks/park_demo_001/strategy-recommendation",
        params={"day": "2026-08-05"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    economic = next(
        item for item in data["profiles"] if item["objective_profile"] == "ECONOMIC_OPTIMAL"
    )
    assert economic["plan_id"] == created["plan_id"]
    assert economic["plan_date"] == "2026-08-05"


def _run_day_ahead(client: TestClient, plan_date: date) -> None:
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "scenario_id": "scn_S01",
            "plan_date": plan_date.isoformat(),
        },
    )
    assert response.status_code == 201
    assert response.json()["data"]["point_count"] == 96


def _current_clock_date(client: TestClient) -> date:
    response = client.get("/api/v1/simulation/clock")
    assert response.status_code == 200
    return date.fromisoformat(response.json()["data"]["now"][:10])


def _nonnull_count(points: list[dict[str, object]]) -> int:
    return sum(1 for point in points if point["value"] is not None)


def test_strategy_day_view_splits_history_today_and_future_curves(
    client: TestClient,
) -> None:
    today = _current_clock_date(client)
    history_day = today - timedelta(days=1)
    future_day = today + timedelta(days=1)
    for plan_date in (history_day, today, future_day):
        _run_day_ahead(client, plan_date)

    history = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={history_day.isoformat()}"
    )
    current = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={today.isoformat()}"
    )
    future = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={future_day.isoformat()}"
    )

    assert history.status_code == 200
    assert current.status_code == 200
    assert future.status_code == 200
    history_data = history.json()["data"]
    current_data = current.json()["data"]
    future_data = future.json()["data"]

    assert history_data["day_status"] == "HISTORY"
    assert history_data["cutoff_index"] == 96
    assert _nonnull_count(history_data["load"]["actual"]) == 96
    assert _nonnull_count(history_data["pv"]["actual"]) == 96
    assert _nonnull_count(history_data["storage"]["power_actual"]) == 96
    assert _nonnull_count(history_data["storage"]["soc_actual"]) == 96

    assert current_data["day_status"] == "TODAY"
    assert 0 <= current_data["cutoff_index"] <= 96
    assert _nonnull_count(current_data["load"]["actual"]) == current_data["cutoff_index"]
    assert _nonnull_count(current_data["storage"]["power_actual"]) == current_data["cutoff_index"]

    assert future_data["day_status"] == "FUTURE"
    assert future_data["cutoff_index"] == 0
    assert _nonnull_count(future_data["load"]["actual"]) == 0
    assert _nonnull_count(future_data["pv"]["actual"]) == 0
    assert _nonnull_count(future_data["storage"]["power_actual"]) == 0
    assert _nonnull_count(future_data["storage"]["soc_actual"]) == 0

    for payload in (history_data, current_data, future_data):
        assert len(payload["load"]["forecast"]) == 96
        assert len(payload["pv"]["forecast"]) == 96
        assert len(payload["tariff"]["price"]) == 96
        assert len(payload["storage"]["power_plan"]) == 96
        assert len(payload["storage"]["soc_plan"]) == 96

