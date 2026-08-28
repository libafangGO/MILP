"""日内滚动优化的手动触发与只读查询接口。"""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories import IntradayOptimizationRepository
from energy_api.response import Envelope, ok
from energy_api.services.intraday_orchestrator import run_intraday_tick
from energy_domain import IntradayRequestSource

router = APIRouter(tags=["intraday"])


class IntradayRunRequest(BaseModel):
    park_id: str
    base_plan_id: str | None = None


class IntradayTickResponse(BaseModel):
    request_source: IntradayRequestSource
    requested_storage_kw: float
    base_plan_id: str | None
    issue_time: datetime
    intraday_run_id: str | None
    fallback_reason: str | None


class IntradayRunListResponse(BaseModel):
    items: list[dict[str, object]]


@router.post("/workflows/intraday:run", response_model=Envelope[IntradayTickResponse])
@router.post("/workflows/intraday/run", response_model=Envelope[IntradayTickResponse])
def run_intraday(
    payload: IntradayRunRequest,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[IntradayTickResponse]:
    result = run_intraday_tick(
        session=session,
        clock=clock,
        park_id=payload.park_id,
        base_plan_id=payload.base_plan_id,
    )
    return ok(request_id, IntradayTickResponse(**result.__dict__))


@router.get("/intraday-runs", response_model=Envelope[IntradayRunListResponse])
def list_intraday_runs(
    request_id: RequestIdDep,
    session: SessionDep,
    park_id: str = Query(),
    plan_date: date = Query(),
    base_plan_id: str | None = Query(default=None),
) -> Envelope[IntradayRunListResponse]:
    runs = IntradayOptimizationRepository(session).list_runs(
        park_id=park_id,
        plan_date=plan_date,
        base_plan_id=base_plan_id,
    )
    return ok(
        request_id,
        IntradayRunListResponse(
            items=[
                {
                    "run": stored.run.model_dump(mode="json"),
                    "point_count": len(stored.proposal.points) if stored.proposal else 0,
                }
                for stored in runs
            ]
        ),
    )


@router.get("/intraday-runs/{run_id}", response_model=Envelope[dict[str, object]])
def get_intraday_run(
    run_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[dict[str, object]]:
    stored = IntradayOptimizationRepository(session).get_run(run_id)
    return ok(
        request_id,
        {
            "run": stored.run.model_dump(mode="json"),
            "proposal": stored.proposal.model_dump(mode="json") if stored.proposal else None,
        },
    )
