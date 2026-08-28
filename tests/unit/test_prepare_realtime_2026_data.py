from __future__ import annotations

import sys
from collections import Counter
from datetime import date
from pathlib import Path

from energy_simulator import default_scenario

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from prepare_realtime_2026_data import YEAR, build_year_points  # noqa: E402


def test_build_year_points_maps_baeda_data_to_full_2026() -> None:
    batch = build_year_points(default_scenario())

    assert batch.start == date(YEAR, 1, 1)
    assert batch.days == 365
    assert len(batch.points) == 365 * 96 * 9
    assert min(point.ts for point in batch.points).isoformat().startswith("2026-01-01T00:00:00")
    assert max(point.ts for point in batch.points).isoformat().startswith("2026-12-31T23:45:00")
    assert Counter(point.point_id for point in batch.points)["mp_load_total"] == 365 * 96
    assert {point.source for point in batch.points} == {"CITYLEARN:baeda_3dem:sim_default"}
