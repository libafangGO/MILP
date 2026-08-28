"""电价方案接口。

**这是真实分时电价的接入点**（docs/07 ADR-008）。
使用方通过 POST /tariffs 写入自己的电价方案，无需修改任何代码。

规则：
1. 方案只增不改。新增方案会自动把上一版本在新生效日截止
2. 演示电价 is_demo=True，页面必须据此提示"非结算依据"
3. 时段必须覆盖全天 96 个时点，否则拒绝写入
"""

from __future__ import annotations

from datetime import date, time

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories import TariffRepository
from energy_api.response import Envelope, ok
from energy_core.errors import ValidationError
from energy_domain import TariffLabel, TariffPeriod, TariffPlan
from energy_simulator import DynamicTariffPoint, dynamic_tariff_curve

router = APIRouter(prefix="/tariffs", tags=["tariff"])


class TariffPeriodInput(BaseModel):
    label: TariffLabel
    start_time: time
    end_time: time
    price_yuan_per_kwh: float = Field(ge=0)
    season: str | None = None


class TariffPlanInput(BaseModel):
    """外部写入电价方案的请求体。"""

    id: str = Field(min_length=1, max_length=64)
    park_id: str
    name: str
    export_price_yuan_per_kwh: float = Field(ge=0)
    effective_from: date
    effective_to: date | None = None
    periods: list[TariffPeriodInput] = Field(min_length=1)

    def to_domain(self) -> TariffPlan:
        return TariffPlan(
            id=self.id,
            park_id=self.park_id,
            name=self.name,
            export_price_yuan_per_kwh=self.export_price_yuan_per_kwh,
            is_demo=False,
            effective_from=self.effective_from,
            effective_to=self.effective_to,
            source="API",
            periods=[
                TariffPeriod(
                    plan_id=self.id,
                    label=period.label,
                    start_time=period.start_time,
                    end_time=period.end_time,
                    price_yuan_per_kwh=period.price_yuan_per_kwh,
                    season=period.season,
                )
                for period in self.periods
            ],
        )


class TariffPlanList(BaseModel):
    items: list[TariffPlan]
    total: int


class DynamicTariffResponse(BaseModel):
    park_id: str
    day: date
    interval_minutes: int
    source: str
    unit: str
    conversion: str
    points: list[DynamicTariffPoint]


@router.get("", response_model=Envelope[TariffPlanList])
def list_plans(
    request_id: RequestIdDep,
    session: SessionDep,
    park_id: str = Query(description="园区 ID"),
) -> Envelope[TariffPlanList]:
    plans = TariffRepository(session).list_plans(park_id)
    return ok(request_id, TariffPlanList(items=plans, total=len(plans)))


@router.get("/current", response_model=Envelope[TariffPlan])
def get_current_plan(
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    park_id: str = Query(description="园区 ID"),
    on_date: date | None = Query(default=None, description="默认取当前仿真日"),
) -> Envelope[TariffPlan]:
    target = on_date or clock.now().date()
    plan = TariffRepository(session).get_effective_plan(park_id, target)
    return ok(request_id, plan)


@router.get("/dynamic", response_model=Envelope[DynamicTariffResponse])
def get_dynamic_tariff(
    request_id: RequestIdDep,
    park_id: str = Query(description="园区 ID"),
    day: date = Query(description="动态电价日期"),
) -> Envelope[DynamicTariffResponse]:
    curve = dynamic_tariff_curve(park_id, day)
    return ok(request_id, DynamicTariffResponse(**curve.__dict__))


@router.get("/{plan_id}", response_model=Envelope[TariffPlan])
def get_plan(plan_id: str, request_id: RequestIdDep, session: SessionDep) -> Envelope[TariffPlan]:
    return ok(request_id, TariffRepository(session).get_plan(plan_id))


@router.post("", response_model=Envelope[TariffPlan], status_code=201)
def create_plan(
    payload: TariffPlanInput,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[TariffPlan]:
    try:
        plan = payload.to_domain()
    except ValueError as exc:
        raise ValidationError(str(exc), plan_id=payload.id) from exc

    created = TariffRepository(session).create_plan(plan)
    return ok(request_id, created)
