from __future__ import annotations


def test_intraday_run_endpoint_returns_fallback_when_no_plan_exists(client) -> None:
    response = client.post(
        "/api/v1/workflows/intraday:run",
        json={"park_id": "park_demo_001"},
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["request_source"] == "DAY_AHEAD_FALLBACK"
    assert payload["fallback_reason"] == "DAY_AHEAD_PLAN_MISSING"


def test_intraday_run_list_is_read_only(client) -> None:
    response = client.get(
        "/api/v1/intraday-runs?park_id=park_demo_001&plan_date=2026-01-01"
    )

    assert response.status_code == 200
    assert response.json()["data"]["items"] == []
