"""时间网格测试。96 点约束是本项目最基础的不变量。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import pairwise

import pytest

from energy_core.timegrid import (
    DELTA_T_HOURS,
    INTERVAL_MINUTES,
    PARK_TIMEZONE,
    POINTS_PER_DAY,
    day_grid,
    fixed_demo_day_grid,
    floor_to_interval,
    interval_index,
    require_aware,
    validate_day_grid,
)

DEMO_DAY = date(2026, 8, 5)


def test_constants_are_consistent() -> None:
    assert INTERVAL_MINUTES * POINTS_PER_DAY == 24 * 60
    assert DELTA_T_HOURS == INTERVAL_MINUTES / 60


def test_day_grid_has_96_points() -> None:
    grid = day_grid(DEMO_DAY)
    assert len(grid) == POINTS_PER_DAY
    assert grid[0] == datetime(2026, 8, 5, 0, 0, tzinfo=PARK_TIMEZONE)
    assert grid[-1] == datetime(2026, 8, 5, 23, 45, tzinfo=PARK_TIMEZONE)


def test_day_grid_is_strictly_increasing() -> None:
    grid = day_grid(DEMO_DAY)
    deltas = {b - a for a, b in pairwise(grid)}
    assert deltas == {timedelta(minutes=INTERVAL_MINUTES)}


@pytest.mark.parametrize(
    ("minute", "expected"),
    [(0, 0), (7, 0), (14, 0), (15, 15), (29, 15), (44, 30), (59, 45)],
)
def test_floor_to_interval(minute: int, expected: int) -> None:
    moment = datetime(2026, 8, 5, 10, minute, 33, tzinfo=PARK_TIMEZONE)
    assert floor_to_interval(moment).minute == expected
    assert floor_to_interval(moment).second == 0


def test_require_aware_rejects_naive() -> None:
    with pytest.raises(ValueError, match="必须带时区"):
        require_aware(datetime(2026, 8, 5))


def test_validate_day_grid_accepts_valid_grid() -> None:
    validate_day_grid(day_grid(DEMO_DAY))


def test_validate_day_grid_accepts_fixed_demo_grid_on_dst_start_day() -> None:
    grid = fixed_demo_day_grid(date(2026, 3, 29))

    validate_day_grid(grid)
    assert len({point.astimezone(point.tzinfo) for point in grid}) == POINTS_PER_DAY


def test_validate_day_grid_rejects_wrong_length() -> None:
    with pytest.raises(ValueError, match="必须为 96 点"):
        validate_day_grid(day_grid(DEMO_DAY)[:95])


def test_validate_day_grid_rejects_duplicate_point() -> None:
    grid = day_grid(DEMO_DAY)
    grid[10] = grid[9]
    with pytest.raises(ValueError, match="第 10 点"):
        validate_day_grid(grid)


def test_validate_day_grid_rejects_misaligned_point() -> None:
    grid = day_grid(DEMO_DAY)
    grid[20] = grid[20] + timedelta(minutes=5)
    with pytest.raises(ValueError, match="第 20 点"):
        validate_day_grid(grid)


def test_interval_index() -> None:
    assert interval_index(datetime(2026, 8, 5, 0, 0, tzinfo=PARK_TIMEZONE), DEMO_DAY) == 0
    assert interval_index(datetime(2026, 8, 5, 19, 0, tzinfo=PARK_TIMEZONE), DEMO_DAY) == 76
    assert interval_index(datetime(2026, 8, 5, 23, 45, tzinfo=PARK_TIMEZONE), DEMO_DAY) == 95


def test_interval_index_rejects_other_day() -> None:
    with pytest.raises(ValueError, match="不属于"):
        interval_index(datetime(2026, 8, 6, 0, 0, tzinfo=PARK_TIMEZONE), DEMO_DAY)
