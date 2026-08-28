from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract


@pytest.fixture
def entsoe_price_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cache_path = tmp_path / "de_lu_day_ahead.csv"
    rows = ["source_ts,price_eur_per_mwh\n"]
    for index in range(96):
        hour = index // 4
        minute = (index % 4) * 15
        price = 40.0 + index * 0.25
        rows.append(f"2025-10-11T{hour:02d}:{minute:02d}:00+02:00,{price:.2f}\n")
    for index in range(96):
        hour = index // 4
        minute = (index % 4) * 15
        price = 100.0 + index * 0.5
        rows.append(f"2025-10-12T{hour:02d}:{minute:02d}:00+02:00,{price:.2f}\n")
    cache_path.write_text("".join(rows), encoding="utf-8")
    monkeypatch.setenv("ENERGY_ENTSOE_PRICE_CACHE", str(cache_path))
    return cache_path


def test_dynamic_tariff_returns_96_shifted_entsoe_price_points(
    client,
    entsoe_price_cache: Path,
) -> None:
    response = client.get(
        "/api/v1/tariffs/dynamic",
        params={"park_id": "park_demo_001", "day": "2026-01-01"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["park_id"] == "park_demo_001"
    assert data["day"] == "2026-01-01"
    assert data["source"].startswith("ENTSOE:DE_LU:2025-10-11..2026-07-31")
    assert data["unit"] == "CNY/kWh"
    assert data["conversion"] == "ENTSO-E EUR/MWh ÷ 1000 × 7.80 = CNY/kWh"
    assert len(data["points"]) == 96
    assert [point["price_yuan_per_kwh"] for point in data["points"][:4]] == [
        pytest.approx(0.312975),
        pytest.approx(0.313950),
        pytest.approx(0.315900),
        pytest.approx(0.317850),
    ]
    assert data["points"][0]["ts"] == "2026-01-01T00:00:00+01:00"


def test_dynamic_tariff_shifts_next_source_day_to_2026_january_second(
    client,
    entsoe_price_cache: Path,
) -> None:
    response = client.get(
        "/api/v1/tariffs/dynamic",
        params={"park_id": "park_demo_001", "day": "2026-01-02"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["points"]) == 96
    assert data["points"][0]["price_yuan_per_kwh"] == pytest.approx(0.781950)
    assert data["points"][95]["price_yuan_per_kwh"] == pytest.approx(1.148550)


def test_dynamic_tariff_resamples_dst_source_day_to_96_points(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    client,
) -> None:
    cache_path = tmp_path / "de_lu_dst_day.csv"
    rows = ["source_ts,price_eur_per_mwh\n"]
    for index in range(92):
        hour = index // 4
        minute = (index % 4) * 15
        rows.append(f"2026-03-29T{hour:02d}:{minute:02d}:00+01:00,{index + 1:.2f}\n")
    cache_path.write_text("".join(rows), encoding="utf-8")
    monkeypatch.setenv("ENERGY_ENTSOE_PRICE_CACHE", str(cache_path))

    response = client.get(
        "/api/v1/tariffs/dynamic",
        params={"park_id": "park_demo_001", "day": "2026-06-19"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["points"]) == 96
    assert data["points"][0]["price_yuan_per_kwh"] == pytest.approx(0.011536)
    assert data["points"][95]["price_yuan_per_kwh"] == pytest.approx(0.713864)


def test_day_ahead_workflow_snapshot_uses_dynamic_tariff_prices(
    client,
    entsoe_price_cache: Path,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2025, 12, 18), 15)
    created = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": "2026-01-01"},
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
    assert prices[:4] == pytest.approx([0.312975, 0.313950, 0.315900, 0.317850])
    assert prices[72:76] == pytest.approx([0.452400, 0.454350, 0.456300, 0.458250])
