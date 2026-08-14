"""统一时钟。

本文件是整个仓库中**唯一**允许读取系统时间的位置。
其他任何业务、算法、任务调度代码必须通过注入的 `Clock` 获取时间，
原因见 docs/02-SYSTEM_ARCHITECTURE.md §4：阶段一全部验收基于仿真时钟，
需要以倍速推进 7—30 个仿真日，真实时间推进会直接拖垮排期。
"""

from __future__ import annotations

import time as _system_time
from collections.abc import Callable
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from energy_core.timegrid import INTERVAL_MINUTES, PARK_TIMEZONE, floor_to_interval, require_aware


class ClockMode(StrEnum):
    REAL = "REAL"
    FIXED = "FIXED"
    SIMULATION = "SIMULATION"


class ClockState(BaseModel):
    """暴露给 API 与前端顶栏的时钟状态。"""

    mode: ClockMode
    now: datetime
    speed: float = Field(default=1.0, ge=0.0, description="仿真倍速；0 表示手动步进")
    is_running: bool = True
    interval_minutes: int = INTERVAL_MINUTES


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime:
        """当前时间，始终带默认园区时区。"""
        ...

    def now_interval(self) -> datetime:
        """当前时间所属 15 分钟区间的起始时刻。"""
        ...

    def sleep_until(self, target: datetime) -> None: ...

    def state(self) -> ClockState: ...


class RealClock:
    """真实时钟。用于生产与联调。"""

    mode = ClockMode.REAL

    def now(self) -> datetime:
        return datetime.now(tz=PARK_TIMEZONE)

    def now_interval(self) -> datetime:
        return floor_to_interval(self.now())

    def sleep_until(self, target: datetime) -> None:
        require_aware(target, field="target")
        remaining = (target - self.now()).total_seconds()
        if remaining > 0:
            _system_time.sleep(remaining)

    def state(self) -> ClockState:
        return ClockState(mode=self.mode, now=self.now(), speed=1.0, is_running=True)


class FixedClock:
    """固定时钟。用于单元测试，消除时间依赖。"""

    mode = ClockMode.FIXED

    def __init__(self, fixed: datetime) -> None:
        self._now = require_aware(fixed, field="fixed").astimezone(PARK_TIMEZONE)

    def now(self) -> datetime:
        return self._now

    def now_interval(self) -> datetime:
        return floor_to_interval(self._now)

    def set(self, value: datetime) -> None:
        self._now = require_aware(value, field="value").astimezone(PARK_TIMEZONE)

    def advance(self, delta: timedelta) -> None:
        self._now = self._now + delta

    def sleep_until(self, target: datetime) -> None:
        require_aware(target, field="target")
        if target > self._now:
            self._now = target.astimezone(PARK_TIMEZONE)

    def state(self) -> ClockState:
        return ClockState(mode=self.mode, now=self._now, speed=0.0, is_running=False)


class SimulationClock:
    """仿真时钟。

    speed = 0  → 手动步进模式，时间只在调用 advance/step_interval 时前进
    speed > 0  → 倍速模式，仿真时间按 真实经过时间 × speed 自动前进

    倍速推进依赖单调时钟而非墙上时钟，避免系统时间调整导致仿真时间回退。
    """

    mode = ClockMode.SIMULATION

    def __init__(
        self,
        start: datetime,
        speed: float = 0.0,
        *,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        if speed < 0:
            raise ValueError("speed 不能为负")
        self._monotonic = monotonic or _system_time.monotonic
        self._sim_anchor = require_aware(start, field="start").astimezone(PARK_TIMEZONE)
        self._real_anchor = self._monotonic()
        self._speed = speed
        self._running = speed > 0

    def now(self) -> datetime:
        if not self._running or self._speed == 0:
            return self._sim_anchor
        elapsed = self._monotonic() - self._real_anchor
        return self._sim_anchor + timedelta(seconds=elapsed * self._speed)

    def now_interval(self) -> datetime:
        return floor_to_interval(self.now())

    def _reanchor(self) -> None:
        self._sim_anchor = self.now()
        self._real_anchor = self._monotonic()

    def advance(self, delta: timedelta) -> None:
        if delta.total_seconds() < 0:
            raise ValueError("仿真时间不可回退，如需重置请调用 reset()")
        self._reanchor()
        self._sim_anchor = self._sim_anchor + delta

    def step_interval(self, steps: int = 1) -> None:
        """前进 N 个 15 分钟时点。"""
        if steps < 1:
            raise ValueError("steps 必须 ≥ 1")
        self.advance(timedelta(minutes=INTERVAL_MINUTES * steps))

    def set_speed(self, speed: float) -> None:
        if speed < 0:
            raise ValueError("speed 不能为负")
        self._reanchor()
        self._speed = speed
        self._running = speed > 0

    def pause(self) -> None:
        self._reanchor()
        self._running = False

    def resume(self) -> None:
        if self._speed == 0:
            raise ValueError("speed 为 0 时处于手动步进模式，无需 resume")
        self._reanchor()
        self._running = True

    def reset(self, start: datetime) -> None:
        self._sim_anchor = require_aware(start, field="start").astimezone(PARK_TIMEZONE)
        self._real_anchor = self._monotonic()

    def sleep_until(self, target: datetime) -> None:
        """仿真模式下不真实等待，直接把仿真时间跳到目标时刻。"""
        require_aware(target, field="target")
        target = target.astimezone(PARK_TIMEZONE)
        if target > self.now():
            self._sim_anchor = target
            self._real_anchor = self._monotonic()

    def state(self) -> ClockState:
        return ClockState(
            mode=self.mode,
            now=self.now(),
            speed=self._speed,
            is_running=self._running,
        )
