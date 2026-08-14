"""Run Stage-1 deterministic acceptance scenarios and write a JSON report."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from energy_api.db.models import Base
from energy_api.db.session import dispose_engine, get_engine, session_scope
from energy_api.main import create_app
from energy_api.seed import seed_default_park
from energy_core.settings import get_settings

DEFAULT_SCENARIOS: tuple[tuple[str, int], ...] = (
    ("scn_S01", 7),
    ("scn_S02", 1),
    ("scn_S03", 1),
    ("scn_S04", 1),
    ("scn_S05", 1),
    ("scn_S06", 1),
)


class DailyAcceptanceResult(BaseModel):
    day: str
    plan_id: str
    plan_status: str
    point_count: int
    execution_point_count: int
    net_benefit_yuan: float
    errors: list[str] = Field(default_factory=list)
    passed: bool = True


class ScenarioAcceptanceResult(BaseModel):
    scenario_id: str
    run_days: int
    days: list[DailyAcceptanceResult]
    errors: list[str] = Field(default_factory=list)
    passed: bool = True


class AcceptanceReport(BaseModel):
    scenarios: list[ScenarioAcceptanceResult]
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


def evaluate_scenario(scenario: ScenarioAcceptanceResult) -> ScenarioAcceptanceResult:
    days: list[DailyAcceptanceResult] = []
    errors: list[str] = []
    for day in scenario.days:
        day_errors = evaluate_daily_result(day)
        days.append(day.model_copy(update={"errors": day_errors, "passed": not day_errors}))
        errors.extend(f"{day.day}: {error}" for error in day_errors)
    return scenario.model_copy(update={"days": days, "errors": errors, "passed": not errors})


def evaluate_report(report: AcceptanceReport) -> AcceptanceReport:
    scenarios = [evaluate_scenario(scenario) for scenario in report.scenarios]
    return report.model_copy(
        update={
            "scenarios": scenarios,
            "passed": all(scenario.passed for scenario in scenarios),
        }
    )


def run_acceptance(
    *,
    database_url: str,
    start_date: date,
    park_id: str,
) -> AcceptanceReport:
    os.environ["ENERGY_DATABASE_URL"] = database_url
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        Base.metadata.create_all(get_engine())
        with session_scope() as session:
            seed_default_park(session)

        scenarios = [
            _run_scenario(
                client,
                park_id=park_id,
                scenario_id=scenario_id,
                start_date=start_date,
                days=days,
            )
            for scenario_id, days in DEFAULT_SCENARIOS
        ]
    dispose_engine()
    get_settings.cache_clear()
    return evaluate_report(AcceptanceReport(scenarios=scenarios))


def _run_scenario(
    client: TestClient,
    *,
    park_id: str,
    scenario_id: str,
    start_date: date,
    days: int,
) -> ScenarioAcceptanceResult:
    response = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={
            "park_id": park_id,
            "scenario_id": scenario_id,
            "plan_date": start_date.isoformat(),
            "run_days": days,
        },
    )
    response.raise_for_status()
    data = response.json()["data"]
    return ScenarioAcceptanceResult(
        scenario_id=scenario_id,
        run_days=days,
        days=[
            DailyAcceptanceResult(
                day=item["plan_date"],
                plan_id=item["plan_id"],
                plan_status=item["plan_status"],
                point_count=item["point_count"],
                execution_point_count=item["execution_point_count"],
                net_benefit_yuan=item["net_benefit_yuan"],
            )
            for item in data["days"]
        ],
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Stage-1 acceptance scenarios.")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--start-date", default="2026-08-05")
    parser.add_argument("--park-id", default="park_demo_001")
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
