"""依赖注入。

Clock 与数据库会话在此处集中构造，业务代码只声明 `ClockDep` / `SessionDep`，
不允许自行 new 时钟或读取系统时间。
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from energy_api.db.session import get_session
from energy_core.clock import Clock, ClockMode, FixedClock, RealClock, SimulationClock
from energy_core.settings import Settings, get_settings

_clock: Clock | None = None


def build_clock(settings: Settings) -> Clock:
    start = datetime.fromisoformat(settings.clock_start)
    match settings.clock_mode:
        case ClockMode.REAL:
            return RealClock()
        case ClockMode.FIXED:
            return FixedClock(start)
        case ClockMode.SIMULATION:
            return SimulationClock(start, speed=settings.clock_speed)


def init_clock(settings: Settings) -> Clock:
    global _clock
    _clock = build_clock(settings)
    return _clock


def get_clock() -> Clock:
    if _clock is None:
        raise RuntimeError("Clock 未初始化，应用启动流程异常")
    return _clock


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")


SettingsDep = Annotated[Settings, Depends(get_settings)]
ClockDep = Annotated[Clock, Depends(get_clock)]
RequestIdDep = Annotated[str, Depends(get_request_id)]
SessionDep = Annotated[Session, Depends(get_session)]
