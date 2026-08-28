"""Run Stage-1 deterministic acceptance and write a JSON report."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from energy_api.db.models import Base
from energy_api.db.session import dispose_engine, get_engine, session_scope
from energy_api.deps import get_clock
from energy_api.main import create_app
from energy_api.repositories import TelemetryRepository
from energy_api.seed import seed_default_park
from energy_api.services.dashboard_snapshot_builder import rebuild_dashboard_snapshots
from energy_core.settings import get_settings
from energy_simulator import default_scenario, generate_scenario_telemetry

DEFAULT_RUN_DAYS = 7
HISTORY_DAYS = 15


class DailyAcceptanceResult(BaseModel):
    day: str
    plan_id: str
    plan_status: str
    point_count: int
    execution_point_count: int
    net_benefit_yuan: float
    errors: list[str] = Field(default_factory=list)
    passed: bool = True


class AcceptanceReport(BaseModel):
    run_days: int
    days: list[DailyAcceptanceResult]
    passed: bool = True


def evaluate_daily_result(day: DailyAcceptanceResult) -> list[str]:
    errors: list[str] = []
    if day.plan_status != "PUBLISHED_SIMULATION":
        errors.append(f"plan_status 必须为 PUBLISHED_SIMULATION，实际 {day.plan_status}")
    if day.point_count != 96:
        errors.append(f"point_count 必须为 96，实际 {day.point_count}")
    if day.execution_point_count != 96:
        errors.append(
            f"execution_point_count 必须为 96，实际 {day.execution_point_count}"
        )
    if day.net_benefit_yuan <= 0:
        errors.append(f"net_benefit_yuan 必须为正，实际 {day.net_benefit_yuan}")
    return errors


def evaluate_report(report: AcceptanceReport) -> AcceptanceReport:
    days = [
        day.model_copy(update={"errors": errors, "passed": not errors})
        for day in report.days
        for errors in [evaluate_daily_result(day)]
    ]
    return report.model_copy(update={"days": days, "passed": all(day.passed for day in days)})


def _seed_telemetry(session: Session, park_id: str, start_date: date, run_days: int) -> None:
    """预置覆盖历史回看与全部计划日的遥测。"""
    batch = generate_scenario_telemetry(
        default_scenario(),
        start_date - timedelta(days=HISTORY_DAYS),
        days=HISTORY_DAYS + run_days,
    )
    TelemetryRepository(session).upsert_many(batch.points)
    rebuild_dashboard_snapshots(
        session,
        park_id=park_id,
        start_date=start_date - timedelta(days=HISTORY_DAYS),
        end_date=start_date + timedelta(days=run_days - 1),
        as_of=get_clock().now(),
    )


def _run_workflow(
    client: TestClient,
    *,
    park_id: str,
    start_date: date,
    run_days: int,
) -> list[DailyAcceptanceResult]:
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": park_id,
            "plan_date": start_date.isoformat(),
            "run_days": run_days,
        },
    )
    response.raise_for_status()
    data = response.json()["data"]
    return [
        DailyAcceptanceResult(
            day=item["plan_date"],
            plan_id=item["plan_id"],
            plan_status=item["plan_status"],
            point_count=item["point_count"],
            execution_point_count=item["execution_point_count"],
            net_benefit_yuan=item["net_benefit_yuan"],
        )
        for item in data["days"]
    ]


def run_acceptance(
    *,
    database_url: str,
    start_date: date,
    park_id: str,
    run_days: int,
) -> AcceptanceReport:
    os.environ["ENERGY_DATABASE_URL"] = database_url
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        Base.metadata.create_all(get_engine())
        with session_scope() as session:
            seed_default_park(session)
            _seed_telemetry(session, park_id, start_date, run_days)
        days = _run_workflow(
            client,
            park_id=park_id,
            start_date=start_date,
            run_days=run_days,
        )
    dispose_engine()
    get_settings.cache_clear()
    return evaluate_report(AcceptanceReport(run_days=run_days, days=days))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Stage-1 acceptance.")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--start-date", default="2026-08-05")
    parser.add_argument("--park-id", default="park_demo_001")
    parser.add_argument("--run-days", type=int, default=DEFAULT_RUN_DAYS)
    parser.add_argument("--output", default=".tmp/stage1_acceptance.json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmpdir:
        database_url = args.database_url or f"sqlite:///{Path(tmpdir) / 'acceptance.db'}"
        report = run_acceptance(
            database_url=database_url,
            start_date=date.fromisoformat(args.start_date),
            park_id=args.park_id,
            run_days=args.run_days,
        )
    output.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"报告已写入：{output}")
    print("验收通过" if report.passed else "验收失败")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
