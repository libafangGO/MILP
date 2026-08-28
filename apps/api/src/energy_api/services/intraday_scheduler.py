"""基于注入 Clock 的日内滚动编排协调器。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from energy_api.db.session import session_scope
from energy_api.services.intraday_orchestrator import run_intraday_tick
from energy_core.clock import Clock, ClockState
from energy_core.logging import get_logger

logger = get_logger(__name__)

TickRunner = Callable[..., Any]
SessionScopeFactory = Callable[[], AbstractContextManager[Session]]


class IntradayTickCoordinator:
    """按顺序处理当前和之后跨越的 15 分钟边界。"""

    def __init__(
        self,
        *,
        clock: Clock,
        park_id: str,
        session_scope_factory: SessionScopeFactory = session_scope,
        tick_runner: TickRunner = run_intraday_tick,
    ) -> None:
        self._clock = clock
        self._park_id = park_id
        self._session_scope_factory = session_scope_factory
        self._tick_runner = tick_runner
        self._last_processed_boundary: datetime | None = None

    def run_due_boundaries(self) -> None:
        """使用时钟边界产生一次幂等滚动运行，绝不读取墙上时间。"""
        current_boundary = self._clock.now_interval()
        if (
            self._last_processed_boundary is None
            or current_boundary < self._last_processed_boundary
        ):
            boundaries = [current_boundary]
        else:
            boundary = self._last_processed_boundary + timedelta(minutes=15)
            boundaries = []
            while boundary <= current_boundary:
                boundaries.append(boundary)
                boundary += timedelta(minutes=15)

        for boundary in boundaries:
            with self._session_scope_factory() as session:
                self._tick_runner(
                    session=session,
                    clock=_BoundaryClock(self._clock, boundary),
                    park_id=self._park_id,
                )
        self._last_processed_boundary = current_boundary

    async def run_forever(self, *, poll_seconds: float) -> None:
        while True:
            try:
                self.run_due_boundaries()
            except Exception:
                logger.exception("intraday.scheduler_tick_failed")
            await asyncio.sleep(poll_seconds)


class _BoundaryClock:
    """在不改变底层时钟的情况下将一次运行固定到指定区间。"""

    def __init__(self, clock: Clock, boundary: datetime) -> None:
        self._clock = clock
        self._boundary = boundary

    def now(self) -> datetime:
        return self._boundary

    def now_interval(self) -> datetime:
        return self._boundary

    def sleep_until(self, target: datetime) -> None:
        self._clock.sleep_until(target)

    def state(self) -> ClockState:
        return self._clock.state()
