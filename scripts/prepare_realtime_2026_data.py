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

from bootstrap import run_migrations  # noqa: E402

from energy_api.db.session import dispose_engine, init_engine, session_scope  # noqa: E402
from energy_api.deps import init_clock  # noqa: E402
from energy_api.repositories import TelemetryRepository  # noqa: E402
from energy_api.seed import seed_default_park  # noqa: E402
from energy_api.services.dashboard_snapshot_builder import (  # noqa: E402
    rebuild_dashboard_snapshots,
)
from energy_core.settings import get_settings  # noqa: E402
from energy_domain import Scenario  # noqa: E402
from energy_simulator import (  # noqa: E402
    SimulatedTelemetryBatch,
    default_scenario,
    generate_scenario_telemetry,
)

YEAR = 2026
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
        clock = init_clock(settings)
        with session_scope() as session:
            seed_default_park(session)
            batch = build_year_points(default_scenario())
            accepted = TelemetryRepository(session).upsert_many(batch.points)
            rebuild_dashboard_snapshots(
                session,
                park_id="park_demo_001",
                start_date=START_DATE,
                end_date=START_DATE.replace(month=12, day=31),
                as_of=clock.now(),
            )
    finally:
        dispose_engine()

    print(
        f"2026 全年遥测已准备：scenario={default_scenario().id}, "
        f"days={DAYS_IN_YEAR}, generated={len(batch.points)}, accepted={accepted}, "
        f"fingerprint={batch.fingerprint}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
