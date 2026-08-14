"""Prepare 2026 telemetry for the realtime demo.

This script maps the default European CityLearn dataset (`baeda_3dem`) onto the
full 2026 calendar year and upserts standard telemetry points. It does not alter
CityLearn source CSV files; timestamps are assigned when normalized telemetry is
created.

Usage:
    uv run python scripts/prepare_realtime_2026_data.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "apps" / "api" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from bootstrap import run_migrations
from energy_api.db.session import dispose_engine, init_engine, session_scope
from energy_api.repositories import ScenarioRepository, TelemetryRepository
from energy_api.seed import seed_default_park
from energy_core.settings import get_settings
from energy_domain import Scenario
from energy_simulator import SimulatedTelemetryBatch, generate_scenario_telemetry

YEAR = 2026
DEFAULT_SCENARIO_ID = "scn_S01"
START_DATE = date(YEAR, 1, 1)
DAYS_IN_YEAR = 365


def build_year_points(scenario: Scenario) -> SimulatedTelemetryBatch:
    return generate_scenario_telemetry(scenario, START_DATE, days=DAYS_IN_YEAR)


def main() -> int:
    settings = get_settings()
    print(f"数据库：{settings.database_url}")

    run_migrations()
    print("迁移完成")

    init_engine(settings)
    try:
        with session_scope() as session:
            seed_default_park(session)
            scenario = ScenarioRepository(session).get(DEFAULT_SCENARIO_ID)
            batch = build_year_points(scenario)
            accepted = TelemetryRepository(session).upsert_many(batch.points)
    finally:
        dispose_engine()

    print(
        f"2026 全年遥测已准备：scenario={DEFAULT_SCENARIO_ID}, "
        f"days={DAYS_IN_YEAR}, generated={len(batch.points)}, accepted={accepted}, "
        f"fingerprint={batch.fingerprint}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
