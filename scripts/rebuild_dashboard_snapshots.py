"""Rebuild materialized dashboard snapshots from persisted source data."""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "apps" / "api" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from bootstrap import run_migrations  # noqa: E402

from energy_api.db.session import dispose_engine, init_engine, session_scope  # noqa: E402
from energy_api.deps import init_clock  # noqa: E402
from energy_api.repositories.park_repository import ParkRepository  # noqa: E402
from energy_api.services.dashboard_snapshot_builder import (  # noqa: E402
    rebuild_dashboard_snapshots,
)
from energy_core.settings import get_settings  # noqa: E402
from energy_core.timegrid import PARK_TIMEZONE  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--park-id", default=None)
    parser.add_argument("--start-date", type=date.fromisoformat, default=None)
    parser.add_argument("--end-date", type=date.fromisoformat, default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = get_settings()
    run_migrations()
    init_engine(settings)
    try:
        clock = init_clock(settings)
        end_date = args.end_date or clock.now().astimezone(PARK_TIMEZONE).date()
        start_date = args.start_date or end_date - timedelta(days=369)
        with session_scope() as session:
            park_ids = [args.park_id] if args.park_id else [
                park.id for park in ParkRepository(session).list_parks()
            ]
            for park_id in park_ids:
                rebuild_dashboard_snapshots(
                    session,
                    park_id=park_id,
                    start_date=start_date,
                    end_date=end_date,
                    as_of=clock.now(),
                )
                print(f"dashboard snapshots rebuilt: park={park_id}, {start_date}..{end_date}")
    finally:
        dispose_engine()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
