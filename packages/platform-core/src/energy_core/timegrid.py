"""时间网格常量与工具。

阶段一欧洲默认区域使用 Europe/Berlin：
15 分钟粒度，避开夏令时切换日时一天为 96 点，时间戳代表区间**起始**时刻。
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PARK_TIMEZONE = ZoneInfo("Europe/Berlin")
DEMO_FIXED_TIMEZONE = timezone(timedelta(hours=1), name="Europe/Berlin-Stage1Fixed")

INTERVAL_MINUTES = 15
POINTS_PER_DAY = 96
DELTA_T_HOURS = 0.25

_INTERVAL = timedelta(minutes=INTERVAL_MINUTES)


def require_aware(value: datetime, *, field: str = "datetime") -> datetime:
    """拒绝无时区时间。naive datetime 是本项目最常见的错位来源。"""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} 必须带时区，收到 naive datetime: {value!r}")
    return value


def to_storage(value: datetime) -> datetime:
    """转为落库用的 UTC 时间（docs/03 §1：存储 UTC，接口带偏移）。"""
    return require_aware(value, field="value").astimezone(UTC)


def from_storage(value: datetime) -> datetime:
    """把库中读出的时间转回园区时区。

    SQLite 不持久化时区，读回来是 naive；按存储约定一律视为 UTC，
    这样 SQLite 与 PostgreSQL 的行为保持一致。
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(PARK_TIMEZONE)


def floor_to_interval(value: datetime) -> datetime:
    """向下取整到所属的 15 分钟区间起始时刻。"""
    require_aware(value, field="value")
    local = value.astimezone(PARK_TIMEZONE)
    minute = (local.minute // INTERVAL_MINUTES) * INTERVAL_MINUTES
    return local.replace(minute=minute, second=0, microsecond=0)


def day_start(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=PARK_TIMEZONE)


def fixed_demo_day_start(day: date) -> datetime:
    """阶段一全年演示用固定偏移日界线。

    Europe/Berlin 在 2026 年存在夏令时切换，真实自然日会出现 92/100 个
    15 分钟点。阶段一红线要求每天恒为 96 点，因此全年预置遥测使用固定
    UTC+01:00 偏移，避免落库时 UTC 时间戳重复或缺口。
    """

    return datetime(day.year, day.month, day.day, tzinfo=DEMO_FIXED_TIMEZONE)


def fixed_demo_day_grid(day: date) -> list[datetime]:
    start = fixed_demo_day_start(day)
    return [start + _INTERVAL * i for i in range(POINTS_PER_DAY)]


def day_grid(day: date) -> list[datetime]:
    """返回某一自然日的 96 个时点。"""
    start = day_start(day)
    return [start + _INTERVAL * i for i in range(POINTS_PER_DAY)]


def validate_day_grid(points: list[datetime]) -> None:
    """校验一组时间戳构成合法的日网格：96 点、连续、无重复、同一天。

    计划时点缺失或错位在下游几乎无法排查，因此在入口处硬校验。
    """
    if len(points) != POINTS_PER_DAY:
        raise ValueError(f"日网格必须为 {POINTS_PER_DAY} 点，收到 {len(points)} 点")

    for index, point in enumerate(points):
        require_aware(point, field=f"points[{index}]")

    fixed_expected = fixed_demo_day_grid(points[0].astimezone(DEMO_FIXED_TIMEZONE).date())
    if points == fixed_expected:
        return

    local = [p.astimezone(PARK_TIMEZONE) for p in points]
    expected = day_grid(local[0].date())
    if local != expected:
        for index, (actual, want) in enumerate(zip(local, expected, strict=True)):
            if actual != want:
                raise ValueError(
                    f"日网格第 {index} 点应为 {want.isoformat()}，实际 {actual.isoformat()}"
                )


def interval_index(value: datetime, day: date) -> int:
    """时间戳在当日网格中的序号（0—95）。"""
    start = day_start(day)
    delta = floor_to_interval(value) - start
    index = int(delta.total_seconds() // (INTERVAL_MINUTES * 60))
    if not 0 <= index < POINTS_PER_DAY:
        raise ValueError(f"{value.isoformat()} 不属于 {day.isoformat()} 的网格")
    return index
