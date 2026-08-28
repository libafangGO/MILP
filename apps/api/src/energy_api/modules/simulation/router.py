"""仿真时钟接口。

前端顶栏依赖 GET /simulation/clock 展示当前仿真时刻与倍速；
控制类操作仅限 admin，且会写入审计日志（S1-07 接入审计后补）。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.response import Envelope, ok
from energy_api.services.intraday_orchestrator import run_intraday_tick
from energy_core.clock import ClockState, SimulationClock
from energy_core.settings import get_settings

router = APIRouter(prefix="/simulation", tags=["simulation"])


class ClockAction(StrEnum):
    START = "START"
    PAUSE = "PAUSE"
    SET_SPEED = "SET_SPEED"
    STEP = "STEP"
    ADVANCE = "ADVANCE"
    RESET = "RESET"


class ClockControlRequest(BaseModel):
    action: ClockAction
    speed: float | None = Field(default=None, ge=0)
    steps: int | None = Field(default=None, ge=1, description="STEP 时前进的 15 分钟时点数")
    minutes: int | None = Field(default=None, ge=1, description="ADVANCE 时前进的分钟数")
    start: datetime | None = Field(default=None, description="RESET 的目标仿真时刻")


@router.get("/clock", response_model=Envelope[ClockState])
def read_clock(request_id: RequestIdDep, clock: ClockDep) -> Envelope[ClockState]:
    return ok(request_id, clock.state())


@router.post("/clock:control", response_model=Envelope[ClockState])
def control_clock(
    payload: ClockControlRequest,
    request_id: RequestIdDep,
    clock: ClockDep,
    session: SessionDep,
) -> Envelope[ClockState]:
    if not isinstance(clock, SimulationClock):
        raise HTTPException(
            status_code=409,
            detail=f"当前时钟模式为 {clock.state().mode.value}，不支持控制操作",
        )

    previous_boundary = clock.now_interval()
    match payload.action:
        case ClockAction.START:
            clock.resume()
        case ClockAction.PAUSE:
            clock.pause()
        case ClockAction.SET_SPEED:
            if payload.speed is None:
                raise HTTPException(status_code=422, detail="SET_SPEED 需要 speed 参数")
            clock.set_speed(payload.speed)
        case ClockAction.STEP:
            clock.step_interval(payload.steps or 1)
        case ClockAction.ADVANCE:
            if payload.minutes is None:
                raise HTTPException(status_code=422, detail="ADVANCE 需要 minutes 参数")
            clock.advance(timedelta(minutes=payload.minutes))
        case ClockAction.RESET:
            if payload.start is None:
                raise HTTPException(status_code=422, detail="RESET 需要 start 参数")
            clock.reset(payload.start)

    if payload.action in {ClockAction.STEP, ClockAction.ADVANCE}:
        _run_crossed_intraday_ticks(
            session=session,
            clock=clock,
            previous_boundary=previous_boundary,
        )

    return ok(request_id, clock.state())


def _run_crossed_intraday_ticks(
    *,
    session,
    clock: SimulationClock,
    previous_boundary: datetime,
) -> None:
    current_boundary = clock.now_interval()
    boundary = previous_boundary + timedelta(minutes=15)
    while boundary <= current_boundary:
        clock_at_boundary = _BoundaryClock(clock, boundary)
        run_intraday_tick(
            session=session,
            clock=clock_at_boundary,
            park_id=get_settings().default_park_id,
        )
        boundary += timedelta(minutes=15)


class _BoundaryClock:
    """为同一注入时钟提供指定边界，避免从系统时间推导业务时间。"""

    def __init__(self, clock: SimulationClock, boundary: datetime) -> None:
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
