"""按历史时钟边界回放日内滚动编排。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from energy_api.services.intraday_orchestrator import run_intraday_tick
from energy_core.clock import FixedClock
from energy_core.timegrid import POINTS_PER_DAY, fixed_demo_day_grid

TickRunner = Callable[..., Any]


@dataclass(frozen=True)
class HistoricalPlanReplayResult:
    plan_id: str
    plan_date: date
    interval_count: int


def replay_historical_plan(
    *,
    session: Session,
    park_id: str,
    plan_id: str,
    plan_date: date,
    tick_runner: TickRunner = run_intraday_tick,
) -> HistoricalPlanReplayResult:
    """按固定演示日网格顺序回放一个冻结日前计划。"""
    boundaries = fixed_demo_day_grid(plan_date)
    for boundary in boundaries:
        tick_runner(
            session=session,
            clock=FixedClock(boundary),
            park_id=park_id,
            base_plan_id=plan_id,
            historical_replay=True,
        )
    return HistoricalPlanReplayResult(
        plan_id=plan_id,
        plan_date=plan_date,
        interval_count=POINTS_PER_DAY,
    )
