from __future__ import annotations

import pytest

pytestmark = pytest.mark.contract


def test_dynamic_tariff_returns_96_citylearn_price_points(client) -> None:
    response = client.get(
        "/api/v1/tariffs/dynamic",
        params={"park_id": "park_demo_001", "day": "2026-08-05"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["park_id"] == "park_demo_001"
    assert data["day"] == "2026-08-05"
    assert data["source"].startswith("CITYLEARN:")
    assert len(data["points"]) == 96
    assert [point["price_yuan_per_kwh"] for point in data["points"][:4]] == [
        pytest.approx(0.09),
        pytest.approx(0.09),
        pytest.approx(0.09),
        pytest.approx(0.09),
    ]
    assert data["points"][0]["ts"] == "2026-08-05T00:00:00+01:00"


def test_day_ahead_workflow_snapshot_uses_dynamic_tariff_prices(client) -> None:
    created = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "scenario_id": "scn_S01", "plan_date": "2026-08-05"},
    )
    assert created.status_code == 201
    plan_id = created.json()["data"]["plan_id"]

    from energy_api.db.models import DispatchPlanRow
    from energy_api.db.session import session_scope

    with session_scope() as session:
        plan = session.get(DispatchPlanRow, plan_id)
        assert plan is not None
        prices = plan.run.snapshot.payload["tariff_price_yuan_per_kwh"]

    assert len(prices) == 96
    assert prices[:4] == pytest.approx([0.09, 0.09, 0.09, 0.09])
    assert prices[72:76] == pytest.approx([0.30, 0.30, 0.30, 0.30])
