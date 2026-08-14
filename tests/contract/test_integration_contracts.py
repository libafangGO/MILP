"""预留接入接口的契约测试。

这两组接口是使用方后续接入真实分时电价与真实园区数据的唯一入口
（docs/07 ADR-008），其行为必须被测试锁死，不得随实现漂移。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.contract

REAL_TARIFF = {
    "id": "tariff_real_2026",
    "park_id": "park_demo_001",
    "name": "某园区实际执行电价 2026",
    "export_price_yuan_per_kwh": 0.41,
    "effective_from": "2026-09-01",
    "periods": [
        {
            "label": "VALLEY",
            "start_time": "22:00:00",
            "end_time": "08:00:00",
            "price_yuan_per_kwh": 0.29,
        },
        {
            "label": "FLAT",
            "start_time": "08:00:00",
            "end_time": "10:00:00",
            "price_yuan_per_kwh": 0.71,
        },
        {
            "label": "PEAK",
            "start_time": "10:00:00",
            "end_time": "15:00:00",
            "price_yuan_per_kwh": 1.12,
        },
        {
            "label": "FLAT",
            "start_time": "15:00:00",
            "end_time": "18:00:00",
            "price_yuan_per_kwh": 0.71,
        },
        {
            "label": "SHARP",
            "start_time": "18:00:00",
            "end_time": "21:00:00",
            "price_yuan_per_kwh": 1.48,
        },
        {
            "label": "FLAT",
            "start_time": "21:00:00",
            "end_time": "22:00:00",
            "price_yuan_per_kwh": 0.71,
        },
    ],
}


class TestTariffIngestion:
    def test_demo_plan_is_flagged(self, client: TestClient) -> None:
        data = client.get("/api/v1/tariffs/current", params={"park_id": "park_demo_001"}).json()[
            "data"
        ]
        assert data["is_demo"] is True
        assert data["source"] == "SEED"

    def test_create_real_plan(self, client: TestClient) -> None:
        response = client.post("/api/v1/tariffs", json=REAL_TARIFF)
        assert response.status_code == 201

        data = response.json()["data"]
        assert data["id"] == "tariff_real_2026"
        assert data["is_demo"] is False, "经接口写入的电价不得被标记为演示数据"
        assert data["source"] == "API"
        assert len(data["periods"]) == 6

    def test_new_plan_supersedes_without_deleting(self, client: TestClient) -> None:
        client.post("/api/v1/tariffs", json=REAL_TARIFF)

        plans = client.get("/api/v1/tariffs", params={"park_id": "park_demo_001"}).json()["data"]
        assert plans["total"] == 2, "旧方案必须保留，历史计划仍需按当时方案复算"

        demo = next(p for p in plans["items"] if p["id"] == "tariff_eu_de_lu_demo_2026")
        assert demo["effective_to"] == "2026-09-01", "旧方案应在新方案生效日截止"

    def test_effective_plan_depends_on_date(self, client: TestClient) -> None:
        client.post("/api/v1/tariffs", json=REAL_TARIFF)

        before = client.get(
            "/api/v1/tariffs/current",
            params={"park_id": "park_demo_001", "on_date": "2026-08-15"},
        ).json()["data"]
        assert before["id"] == "tariff_eu_de_lu_demo_2026"

        after = client.get(
            "/api/v1/tariffs/current",
            params={"park_id": "park_demo_001", "on_date": "2026-09-15"},
        ).json()["data"]
        assert after["id"] == "tariff_real_2026"

    def test_duplicate_plan_id_rejected(self, client: TestClient) -> None:
        client.post("/api/v1/tariffs", json=REAL_TARIFF)
        response = client.post("/api/v1/tariffs", json=REAL_TARIFF)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "DOMAIN_ERROR"

    def test_incomplete_day_coverage_rejected(self, client: TestClient) -> None:
        payload = dict(REAL_TARIFF)
        payload["id"] = "tariff_broken"
        payload["periods"] = [
            {
                "label": "FLAT",
                "start_time": "08:00:00",
                "end_time": "18:00:00",
                "price_yuan_per_kwh": 0.7,
            }
        ]
        response = client.post("/api/v1/tariffs", json=payload)
        assert response.status_code == 422
        assert "未覆盖" in response.json()["error"]["message"]


class TestTelemetryIngestion:
    def _payload(self, **overrides: object) -> dict[str, object]:
        base: dict[str, object] = {
            "source": "EMS",
            "points": [
                {
                    "external_code": "EMS.PARK.LOAD.TOTAL",
                    "ts": "2026-08-05T00:00:00+02:00",
                    "value": 1200.5,
                },
                {
                    "external_code": "EMS.PARK.LOAD.TOTAL",
                    "ts": "2026-08-05T00:15:00+02:00",
                    "value": 1180.0,
                },
            ],
        }
        return base | overrides

    def test_ingest_by_external_code(self, client: TestClient) -> None:
        response = client.post("/api/v1/telemetry:batch-ingest", json=self._payload())
        assert response.status_code == 200

        data = response.json()["data"]
        assert data["accepted"] == 2
        assert data["rejected"] == 0

    def test_ingest_by_internal_point_id(self, client: TestClient) -> None:
        payload = self._payload(
            points=[
                {
                    "point_id": "mp_storage_soc",
                    "ts": "2026-08-05T00:00:00+02:00",
                    "value": 50.0,
                }
            ]
        )
        data = client.post("/api/v1/telemetry:batch-ingest", json=payload).json()["data"]
        assert data["accepted"] == 1

    def test_unknown_point_is_rejected_not_created(self, client: TestClient) -> None:
        payload = self._payload(
            points=[
                {
                    "external_code": "UNKNOWN.TAG",
                    "ts": "2026-08-05T00:00:00+02:00",
                    "value": 1.0,
                }
            ]
        )
        data = client.post("/api/v1/telemetry:batch-ingest", json=payload).json()["data"]
        assert data["accepted"] == 0
        assert data["rejected"] == 1
        assert "未建立测点映射" in data["rejections"][0]["reason"]

    def test_partial_batch_accepts_valid_points(self, client: TestClient) -> None:
        payload = self._payload(
            points=[
                {
                    "external_code": "EMS.PARK.LOAD.TOTAL",
                    "ts": "2026-08-05T00:00:00+02:00",
                    "value": 1200.0,
                },
                {"external_code": "UNKNOWN.TAG", "ts": "2026-08-05T00:15:00+02:00", "value": 1.0},
            ]
        )
        data = client.post("/api/v1/telemetry:batch-ingest", json=payload).json()["data"]
        assert data["accepted"] == 1
        assert data["rejected"] == 1

    def test_naive_timestamp_rejected(self, client: TestClient) -> None:
        payload = self._payload(
            points=[
                {
                    "external_code": "EMS.PARK.LOAD.TOTAL",
                    "ts": "2026-08-05T00:00:00",
                    "value": 1.0,
                }
            ]
        )
        data = client.post("/api/v1/telemetry:batch-ingest", json=payload).json()["data"]
        assert data["rejected"] == 1
        assert "必须带时区" in data["rejections"][0]["reason"]

    def test_repeated_ingest_is_idempotent(self, client: TestClient) -> None:
        """外部系统重推数据是常态，不能因此产生重复点。"""
        client.post("/api/v1/telemetry:batch-ingest", json=self._payload())
        client.post("/api/v1/telemetry:batch-ingest", json=self._payload())

        result = client.get(
            "/api/v1/telemetry",
            params={
                "point_ids": ["mp_load_total"],
                "start": "2026-08-05T00:00:00+02:00",
                "end": "2026-08-06T00:00:00+02:00",
            },
        ).json()["data"]
        assert result["total"] == 2, "同一 (point_id, ts) 重复写入应 upsert 而非新增"

    def test_idempotency_key_short_circuits(self, client: TestClient) -> None:
        headers = {"Idempotency-Key": "batch-001"}
        first = client.post(
            "/api/v1/telemetry:batch-ingest", json=self._payload(), headers=headers
        ).json()["data"]
        second = client.post(
            "/api/v1/telemetry:batch-ingest", json=self._payload(), headers=headers
        ).json()["data"]

        assert first["is_replay"] is False
        assert second["is_replay"] is True
        assert second["accepted"] == first["accepted"]

    def test_upsert_updates_value(self, client: TestClient) -> None:
        client.post("/api/v1/telemetry:batch-ingest", json=self._payload())
        client.post(
            "/api/v1/telemetry:batch-ingest",
            json=self._payload(
                points=[
                    {
                        "external_code": "EMS.PARK.LOAD.TOTAL",
                        "ts": "2026-08-05T00:00:00+02:00",
                        "value": 999.0,
                        "quality": "MANUAL",
                    }
                ]
            ),
        )

        items = client.get(
            "/api/v1/telemetry",
            params={
                "point_ids": ["mp_load_total"],
                "start": "2026-08-05T00:00:00+02:00",
                "end": "2026-08-05T00:15:00+02:00",
            },
        ).json()["data"]["items"]

        assert items[0]["value"] == 999.0
        assert items[0]["quality"] == "MANUAL"

    def test_query_rejects_inverted_range(self, client: TestClient) -> None:
        response = client.get(
            "/api/v1/telemetry",
            params={
                "point_ids": ["mp_load_total"],
                "start": "2026-08-06T00:00:00+02:00",
                "end": "2026-08-05T00:00:00+02:00",
            },
        )
        assert response.status_code == 422

    def test_query_rejects_excessive_span(self, client: TestClient) -> None:
        response = client.get(
            "/api/v1/telemetry",
            params={
                "point_ids": ["mp_load_total"],
                "start": "2020-01-01T00:00:00+01:00",
                "end": "2026-01-01T00:00:00+01:00",
            },
        )
        assert response.status_code == 422
        assert "超过上限" in response.json()["error"]["message"]

    def test_received_at_uses_simulation_clock(self, client: TestClient) -> None:
        """接入数据的 received_at 必须来自仿真时钟，否则回放时无法对齐。"""
        client.post("/api/v1/telemetry:batch-ingest", json=self._payload())

        items = client.get(
            "/api/v1/telemetry",
            params={
                "point_ids": ["mp_load_total"],
                "start": "2026-08-05T00:00:00+02:00",
                "end": "2026-08-06T00:00:00+02:00",
            },
        ).json()["data"]["items"]

        assert items[0]["received_at"].startswith("2026-08-05T00:00:00")


