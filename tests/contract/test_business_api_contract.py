from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract
DISPLAY_TIMEZONE = ZoneInfo("Europe/Berlin")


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


def _create_optimization_run(client: TestClient, seed_telemetry) -> dict[str, object]:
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


def _create_optimization_run_for_day(
    client: TestClient,
    plan_date: date,
) -> dict[str, object]:
    horizon_start = f"{plan_date.isoformat()}T00:00:00+02:00"
    load = client.post(
        "/api/v1/forecasts/runs",
        json={
            "park_id": "park_demo_001",
            "target": "LOAD",
            "horizon_start": horizon_start,
        },
    ).json()["data"]["run"]
    pv = client.post(
        "/api/v1/forecasts/runs",
        json={
            "park_id": "park_demo_001",
            "target": "PV",
            "horizon_start": horizon_start,
        },
    ).json()["data"]["run"]
    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": horizon_start,
            "interval_minutes": 15,
            "forecast_run_ids": {"load": load["id"], "pv": pv["id"]},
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


def test_benefits_summary_returns_latest_plan_benefit(client: TestClient, seed_telemetry) -> None:
    created = _create_optimization_run(client, seed_telemetry)

    response = client.get("/api/v1/benefits/summary", params={"park_id": "park_demo_001"})

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["plan_id"] == created["plan_id"]
    assert data["net_benefit_yuan"] == pytest.approx(created["summary"]["net_benefit_yuan"])
    assert data["gross_benefit_yuan"] == pytest.approx(
        data["baseline_cost_yuan"] - data["optimized_cost_yuan"]
    )


def test_overview_and_energy_flow_return_current_state(
    client: TestClient,
    seed_telemetry,
) -> None:
    created = _create_optimization_run(client, seed_telemetry)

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


def test_display_summary_returns_backend_aggregated_daily_energy(
    client: TestClient,
    seed_telemetry,
) -> None:
    _create_optimization_run(client, seed_telemetry)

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
    assert {"grid_import_kw", "grid_export_kw", "storage_power_kw"} <= set(data["series"][0])


def test_strategy_day_view_exposes_execution_correction_explanation(
    client: TestClient,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 7, 22), 15)
    workflow = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": "2026-08-05"},
    )
    assert workflow.status_code == 201
    view = client.get(
        "/api/v1/parks/park_demo_001/strategy-day-view",
        params={"day": "2026-08-05"},
    ).json()["data"]
    point = view["storage"]["execution"][0]
    assert {
        "status",
        "reason_codes",
        "commitment_deviation_kw",
        "terminal_soc_deviation_percent",
    } <= point.keys()
    assert {
        "import_actual",
        "import_plan",
        "export_actual",
        "export_plan",
    } <= view["grid"].keys()


def test_strategy_day_view_uses_explicit_plan_id(
    client: TestClient,
    seed_telemetry,
) -> None:
    first = _create_optimization_run(client, seed_telemetry)
    second_response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": "2026-08-05"},
    )
    assert second_response.status_code == 201
    second = second_response.json()["data"]
    assert first["plan_id"] != second["plan_id"]

    response = client.get(
        "/api/v1/parks/park_demo_001/strategy-day-view",
        params={
            "day": "2026-08-05",
            "plan_id": first["plan_id"],
        },
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["plan_id"] == first["plan_id"]
    assert data["plan_id"] != second["plan_id"]


@pytest.mark.parametrize("slot", ["00:01", "06:10", "24:00", "bad-value"])
def test_strategy_point_explanation_rejects_invalid_slot(
    client: TestClient,
    seed_telemetry,
    slot: str,
) -> None:
    plan = _create_optimization_run(client, seed_telemetry)

    response = client.get(
        "/api/v1/parks/park_demo_001/strategy-point-explanation",
        params={
            "day": "2026-08-05",
            "slot": slot,
            "plan_id": plan["plan_id"],
        },
    )

    assert response.status_code == 422


def test_strategy_point_explanation_requires_plan_id(
    client: TestClient,
    seed_telemetry,
) -> None:
    _create_optimization_run(client, seed_telemetry)

    response = client.get(
        "/api/v1/parks/park_demo_001/strategy-point-explanation",
        params={"day": "2026-08-05", "slot": "06:15"},
    )

    assert response.status_code == 422


def test_strategy_point_explanation_replays_historical_plan_from_actual_inputs(
    client: TestClient,
    seed_telemetry,
) -> None:
    plan = _create_optimization_run(client, seed_telemetry)

    response = client.get(
        "/api/v1/parks/park_demo_001/strategy-point-explanation",
        params={
            "day": "2026-08-05",
            "slot": "06:15",
            "plan_id": plan["plan_id"],
        },
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["day_status"] == "HISTORY"
    assert data["selection_state"] == "EXECUTED"
    assert data["execution"]["available"] is True
    assert data["execution"]["source"] == "ACTUAL_EXECUTION_REPLAY"
    assert data["execution"]["actual_load_kw"] is not None
    assert data["execution"]["actual_pv_kw"] is not None
    assert data["day_ahead"]["pv_curtail_kw"] >= 0
    assert data["execution"]["baseline_layer"]["level"] == 4
    assert "requested_storage_kw" in data["execution"]
    assert "active_layers" in data["execution"]


def test_strategy_point_explanation_replays_only_completed_today_intervals(
    client: TestClient,
    seed_telemetry,
) -> None:
    today = _current_clock_date(client)
    seed_telemetry(today - timedelta(days=15), 18)
    plan = _create_optimization_run_for_day(client, today)

    completed = client.get(
        "/api/v1/parks/park_demo_001/strategy-point-explanation",
        params={
            "day": today.isoformat(),
            "slot": "00:00",
            "plan_id": plan["plan_id"],
        },
    )
    future = client.get(
        "/api/v1/parks/park_demo_001/strategy-point-explanation",
        params={
            "day": today.isoformat(),
            "slot": "23:45",
            "plan_id": plan["plan_id"],
        },
    )

    assert completed.status_code == 200
    assert completed.json()["data"]["execution"]["source"] == "ACTUAL_EXECUTION_REPLAY"
    assert future.status_code == 200
    assert future.json()["data"]["selection_state"] == "PENDING"
    assert future.json()["data"]["execution"]["availability_reason"] == "PENDING"


def test_strategy_point_explanation_returns_future_plan_without_execution(
    client: TestClient,
    seed_telemetry,
) -> None:
    today = _current_clock_date(client)
    future_day = today + timedelta(days=1)
    seed_telemetry(today - timedelta(days=15), 18)
    workflow = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": future_day.isoformat()},
    )
    assert workflow.status_code == 201
    plan_id = workflow.json()["data"]["plan_id"]

    response = client.get(
        "/api/v1/parks/park_demo_001/strategy-point-explanation",
        params={
            "day": future_day.isoformat(),
            "slot": "00:00",
            "plan_id": plan_id,
        },
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["plan_id"] == plan_id
    assert data["interval_index"] == 0
    assert data["day_status"] == "FUTURE"
    assert data["selection_state"] == "PENDING"
    assert data["day_ahead"]["available"] is True
    assert data["execution"]["available"] is False
    assert data["execution"]["availability_reason"] == "PENDING"
    assert data["execution"]["actual_load_kw"] is None
    assert data["execution"]["baseline_layer"]["level"] == 4


def test_strategy_point_explanation_rejects_plan_from_another_day(
    client: TestClient,
    seed_telemetry,
) -> None:
    plan = _create_optimization_run(client, seed_telemetry)

    response = client.get(
        "/api/v1/parks/park_demo_001/strategy-point-explanation",
        params={
            "day": "2026-08-06",
            "slot": "06:15",
            "plan_id": plan["plan_id"],
        },
    )

    assert response.status_code == 422


def test_display_summary_merges_published_milp_execution_storage_curve(
    client: TestClient,
    seed_telemetry,
) -> None:
    _create_optimization_run(client, seed_telemetry)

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
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 8, 4), 18)
    today = _current_clock_date(client)
    _run_day_ahead(client, today)

    response = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": today.isoformat(), "slot": "05:00"},
    )

    assert response.status_code == 200
    body = response.json()["data"]
    assert body["day_status"] == "TODAY"
    assert body["selected_slot_start"].endswith("05:00:00+02:00")
    assert body["as_of"].endswith("05:15:00+02:00")
    expected_source = (
        "ACTUAL_EXECUTION"
        if datetime.fromisoformat(body["as_of"]) <= _current_clock_now(client)
        else "FORECAST_PLAN"
    )
    assert body["selection_source"] == expected_source
    assert len(body["timeline"]) == 96
    assert body["interval_minutes"] == 15
    assert body["availability"]["available"] is True
    assert body["snapshot"] is not None


def test_energy_day_view_marks_history_today_future_sources(
    client: TestClient,
    seed_telemetry,
) -> None:
    today = _current_clock_date(client)
    history_day = today - timedelta(days=1)
    future_day = today + timedelta(days=1)
    seed_telemetry(today - timedelta(days=15), 18)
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
    assert {point["source"] for point in history_data["timeline"]} == {"ACTUAL_EXECUTION"}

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
    assert data["timeline"] == []


def test_energy_day_view_selected_slot_as_of_is_interval_end(
    client: TestClient,
    seed_telemetry,
) -> None:
    plan_date = _current_clock_date(client) + timedelta(days=1)
    seed_telemetry(plan_date - timedelta(days=16), 18)
    _run_day_ahead(client, plan_date)

    response = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": plan_date.isoformat(), "slot": "10:00"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["selected_slot_start"].endswith("10:00:00+02:00")
    assert data["as_of"].endswith("10:15:00+02:00")


def test_display_summary_for_today_stops_at_strategy_today_cutoff(
    client: TestClient,
    seed_telemetry,
) -> None:
    clock_now = _current_clock_now(client)
    today = clock_now.date()
    seed_telemetry(today - timedelta(days=15), 18)

    strategy = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={today.isoformat()}"
    )
    response = client.get(
        "/api/v1/parks/park_demo_001/display-summary",
        params={"day": today.isoformat()},
    )

    assert strategy.status_code == 200
    assert response.status_code == 200
    strategy_data = strategy.json()["data"]
    display_data = response.json()["data"]
    assert strategy_data["day_status"] == "TODAY"
    assert display_data["as_of"].startswith(today.isoformat())
    expected_latest_label = _floor_to_quarter_label(clock_now)
    assert _display_time_label(display_data["series"][-1]["ts"]) == expected_latest_label
    actual_strategy_points = [
        point for point in strategy_data["load"]["actual"] if point["value"] is not None
    ]
    assert _display_time_label(actual_strategy_points[-1]["ts"]) == expected_latest_label


def test_energy_statistics_month_aggregates_backend_telemetry(
    client: TestClient,
    seed_telemetry,
) -> None:
    today = _current_clock_date(client)
    seed_telemetry(today - timedelta(days=15), 18)
    from energy_api.db.session import session_scope
    from energy_api.deps import get_clock
    from energy_api.services.dashboard_snapshot_builder import (
        refresh_energy_statistics_for_dates,
    )

    with session_scope() as session:
        refresh_energy_statistics_for_dates(
            session,
            park_id="park_demo_001",
            dates={today - timedelta(days=15) + timedelta(days=index) for index in range(18)},
            as_of=get_clock().now(),
        )

    response = client.get(
        "/api/v1/parks/park_demo_001/energy-statistics",
        params={"period": "month", "anchor": today.isoformat()},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["period"] == "month"
    assert data["period_start"].startswith(today.replace(day=1).isoformat())
    assert data["as_of"].startswith(today.isoformat())
    assert data["source"] == "TELEMETRY_AGGREGATION"
    assert data["energy"]["load_kwh"] > 0
    assert data["energy"]["grid_import_kwh"] > 0


def test_benefit_trend_uses_persisted_milp_results(client: TestClient, seed_telemetry) -> None:
    created = _create_optimization_run(client, seed_telemetry)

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
            "degradation_cost_yuan": pytest.approx(created["summary"]["degradation_cost_yuan"]),
            "net_benefit_yuan": pytest.approx(created["summary"]["net_benefit_yuan"]),
        }
    ]


def test_benefit_trend_accepts_extended_dashboard_history(
    client: TestClient,
    seed_telemetry,
) -> None:
    _create_optimization_run(client, seed_telemetry)

    response = client.get(
        "/api/v1/benefits/trend",
        params={"park_id": "park_demo_001", "days": 370},
    )

    assert response.status_code == 200
    assert response.json()["data"]["days"] == 370


def test_strategy_recommendation_is_deterministic_and_read_only(
    client: TestClient,
    seed_telemetry,
) -> None:
    created = _create_optimization_run(client, seed_telemetry)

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

    plans = client.get("/api/v1/dispatch-plans", params={"park_id": "park_demo_001"}).json()["data"]
    assert plans["total"] == 1
    assert plans["items"][0]["plan_id"] == created["plan_id"]


def test_strategy_recommendation_can_be_scoped_to_plan_date(
    client: TestClient,
    seed_telemetry,
) -> None:
    created = _create_optimization_run(client, seed_telemetry)
    later = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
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
            "plan_date": plan_date.isoformat(),
        },
    )
    assert response.status_code == 201
    assert response.json()["data"]["point_count"] == 96


def _current_clock_date(client: TestClient) -> date:
    return _current_clock_now(client).date()


def _current_clock_now(client: TestClient) -> datetime:
    response = client.get("/api/v1/simulation/clock")
    assert response.status_code == 200
    return datetime.fromisoformat(response.json()["data"]["now"])


def _nonnull_count(points: list[dict[str, object]]) -> int:
    return sum(1 for point in points if point["value"] is not None)


def _aligned_actual_count(cutoff_index: int) -> int:
    return cutoff_index + 1 if cutoff_index >= 96 else cutoff_index


def _floor_to_quarter_label(value: datetime) -> str:
    value = value.astimezone(DISPLAY_TIMEZONE)
    minute = value.minute // 15 * 15
    return f"{value.hour:02d}:{minute:02d}"


def _display_time_label(value: str) -> str:
    local = datetime.fromisoformat(value).astimezone(DISPLAY_TIMEZONE)
    return f"{local.hour:02d}:{local.minute:02d}"


def test_strategy_day_view_splits_history_today_and_future_curves(
    client: TestClient,
    seed_telemetry,
) -> None:
    today = _current_clock_date(client)
    history_day = today - timedelta(days=1)
    future_day = today + timedelta(days=1)
    seed_telemetry(today - timedelta(days=15), 18)
    for plan_date in (history_day, today, future_day):
        _run_day_ahead(client, plan_date)

    history = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={history_day.isoformat()}"
    )
    current = client.get(f"/api/v1/parks/park_demo_001/strategy-day-view?day={today.isoformat()}")
    energy = client.get(f"/api/v1/parks/park_demo_001/energy-day-view?day={today.isoformat()}")
    future = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={future_day.isoformat()}"
    )

    assert history.status_code == 200
    assert current.status_code == 200
    assert energy.status_code == 200
    assert future.status_code == 200
    history_data = history.json()["data"]
    current_data = current.json()["data"]
    energy_data = energy.json()["data"]
    future_data = future.json()["data"]

    assert history_data["day_status"] == "HISTORY"
    assert history_data["cutoff_index"] == 96
    assert _nonnull_count(history_data["load"]["actual"]) == 97
    assert _nonnull_count(history_data["pv"]["actual"]) == 97
    assert _nonnull_count(history_data["storage"]["power_actual"]) == 97
    assert _nonnull_count(history_data["storage"]["soc_actual"]) == 97

    assert current_data["day_status"] == "TODAY"
    assert 0 <= current_data["cutoff_index"] <= 96
    expected_current_interval_count = _aligned_actual_count(current_data["cutoff_index"])
    assert _nonnull_count(current_data["load"]["actual"]) == expected_current_interval_count
    assert (
        _nonnull_count(current_data["storage"]["power_actual"])
        == expected_current_interval_count
    )
    assert _nonnull_count(current_data["storage"]["soc_actual"]) == current_data["cutoff_index"] + 1

    assert future_data["day_status"] == "FUTURE"
    assert future_data["cutoff_index"] == 0
    assert _nonnull_count(future_data["load"]["actual"]) == 0
    assert _nonnull_count(future_data["pv"]["actual"]) == 0
    assert _nonnull_count(future_data["storage"]["power_actual"]) == 0
    assert _nonnull_count(future_data["storage"]["soc_actual"]) == 0

    assert current_data["load"]["forecast"][0]["ts"].endswith("+02:00")
    assert energy_data["timeline"][0]["ts"] == current_data["load"]["forecast"][0]["ts"]

    for payload in (history_data, current_data, future_data):
        assert len(payload["load"]["actual"]) == 97
        assert len(payload["load"]["forecast"]) == 97
        assert len(payload["pv"]["actual"]) == 97
        assert len(payload["pv"]["forecast"]) == 97
        assert len(payload["tariff"]["price"]) == 97
        assert len(payload["storage"]["power_actual"]) == 97
        assert len(payload["storage"]["power_plan"]) == 97
        assert len(payload["storage"]["soc_plan"]) == 97
        assert len(payload["storage"]["soc_actual"]) == 97
        assert len(payload["grid"]["power_actual"]) == 97
        assert len(payload["grid"]["import_actual"]) == 97
        assert len(payload["grid"]["import_plan"]) == 97
        assert len(payload["grid"]["export_actual"]) == 97
        assert len(payload["grid"]["export_plan"]) == 97

    assert (
        history_data["load"]["forecast"][-1]["ts"]
        == history_data["storage"]["soc_plan"][-1]["ts"]
    )
    assert history_data["load"]["forecast"][-1]["value"] == pytest.approx(
        history_data["load"]["forecast"][-2]["value"]
    )
    assert history_data["pv"]["forecast"][-1]["value"] == pytest.approx(
        history_data["pv"]["forecast"][-2]["value"]
    )
    assert history_data["tariff"]["price"][-1]["value"] == pytest.approx(
        history_data["tariff"]["price"][-2]["value"]
    )
    assert history_data["storage"]["power_plan"][-1]["value"] == pytest.approx(
        history_data["storage"]["power_plan"][-2]["value"]
    )


def test_strategy_day_view_soc_curve_is_continuous_across_days(
    client: TestClient,
    seed_telemetry,
) -> None:
    today = _current_clock_date(client)
    history_day = today - timedelta(days=1)
    seed_telemetry(today - timedelta(days=15), 18)
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "plan_date": history_day.isoformat(),
            "run_days": 2,
            "initial_soc_percent": 50.0,
        },
    )
    assert response.status_code == 201

    previous = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={history_day.isoformat()}"
    ).json()["data"]
    current = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={today.isoformat()}"
    ).json()["data"]

    assert previous["storage"]["soc_actual"][-1]["value"] == pytest.approx(
        current["storage"]["soc_actual"][0]["value"]
    )
    assert previous["storage"]["soc_actual"][-1]["ts"] == current["storage"]["soc_actual"][0]["ts"]
    assert previous["storage"]["soc_actual"][-1]["ts"][11:19] == "00:00:00"


def test_separate_day_ahead_runs_continue_from_previous_execution_soc(
    client: TestClient,
    seed_telemetry,
) -> None:
    today = _current_clock_date(client)
    first_day = today - timedelta(days=2)
    second_day = today - timedelta(days=1)
    seed_telemetry(today - timedelta(days=15), 17)

    first_response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": "park_demo_001",
            "plan_date": first_day.isoformat(),
            "initial_soc_percent": 80.0,
        },
    )
    assert first_response.status_code == 201

    previous = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={first_day.isoformat()}"
    ).json()["data"]
    previous_terminal_soc = previous["storage"]["soc_actual"][-1]["value"]

    second_response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": second_day.isoformat()},
    )
    assert second_response.status_code == 201

    current = client.get(
        f"/api/v1/parks/park_demo_001/strategy-day-view?day={second_day.isoformat()}"
    ).json()["data"]
    assert current["storage"]["soc_plan"][0]["value"] == pytest.approx(previous_terminal_soc)
    assert current["storage"]["soc_actual"][0]["value"] == pytest.approx(previous_terminal_soc)
