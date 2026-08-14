"""健康检查。公开接口，不鉴权。"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from energy_api.deps import ClockDep, RequestIdDep, SettingsDep
from energy_api.response import Envelope, ok

router = APIRouter(tags=["platform"])


class HealthData(BaseModel):
    status: str
    environment: str
    clock_mode: str
    sim_time: str


@router.get("/health", response_model=Envelope[HealthData])
def health(
    request_id: RequestIdDep,
    settings: SettingsDep,
    clock: ClockDep,
) -> Envelope[HealthData]:
    state = clock.state()
    return ok(
        request_id,
        HealthData(
            status="ok",
            environment=settings.environment,
            clock_mode=state.mode.value,
            sim_time=state.now.isoformat(),
        ),
    )
