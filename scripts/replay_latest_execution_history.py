"""Replay the latest daily plans using the current P_plan-following controller."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "apps" / "api" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from bootstrap import run_migrations  # noqa: E402

from energy_api.db.session import dispose_engine, init_engine, session_scope  # noqa: E402
from energy_api.services.historical_execution_replay import (  # noqa: E402
    replay_latest_execution_history,
)
from energy_core.settings import get_settings  # noqa: E402

PARK_ID = "park_demo_001"
DEFAULT_START_DATE = date(2026, 1, 1)
DEFAULT_END_DATE = date(2026, 12, 31)


def main() -> int:
    start_date = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_START_DATE
    end_date = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_END_DATE
    settings = get_settings()
    run_migrations()
    init_engine(settings)
    try:
        with session_scope() as session:
            summary = replay_latest_execution_history(
                session,
                park_id=PARK_ID,
                start_date=start_date,
                end_date=end_date,
            )
    finally:
        dispose_engine()
    print(
        "执行重放完成："
        f"range={start_date.isoformat()}~{end_date.isoformat()}, "
        f"plans={summary.plan_count}, points={summary.execution_point_count}, "
        f"replayed_days={summary.replayed_day_count}, "
        f"plan_following_days={summary.plan_following_day_count}, "
        f"corrected_points={summary.corrected_point_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
