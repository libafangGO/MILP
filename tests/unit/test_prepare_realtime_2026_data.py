from __future__ import annotations

from collections import Counter
from datetime import date
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from energy_api.seed.default_park import DEFAULT_SCENARIOS
from prepare_realtime_2026_data import DEFAULT_SCENARIO_ID, YEAR, build_year_points


def test_build_year_points_maps_baeda_data_to_full_2026() -> None:
    scenario = next(item for item in DEFAULT_SCENARIOS if item.id == DEFAULT_SCENARIO_ID)

    batch = build_year_points(scenario)

    assert batch.start == date(YEAR, 1, 1)
    assert batch.days == 365
    assert len(batch.points) == 365 * 96 * 9
    assert min(point.ts for point in batch.points).isoformat().startswith("2026-01-01T00:00:00")
    assert max(point.ts for point in batch.points).isoformat().startswith("2026-12-31T23:45:00")
    assert Counter(point.point_id for point in batch.points)["mp_load_total"] == 365 * 96
    assert {point.source for point in batch.points} == {"CITYLEARN:baeda_3dem:scn_S01"}
