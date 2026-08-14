"""园区主数据接口。数据来自数据库，种子由 bootstrap 流程写入。"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories import ParkRepository, TariffRepository
from energy_api.response import Envelope, ok
from energy_domain import (
    Asset,
    GridConnection,
    MeterPoint,
    Park,
    PvSpec,
    StorageSpec,
    TariffPlan,
)

router = APIRouter(prefix="/parks", tags=["park"])


class ParkConfiguration(BaseModel):
    park: Park
    grid_connection: GridConnection
    assets: list[Asset]
    storage_spec: StorageSpec
    pv_spec: PvSpec
    meter_points: list[MeterPoint]
    tariff_plan: TariffPlan


class ParkList(BaseModel):
    items: list[Park]
    total: int


@router.get("", response_model=Envelope[ParkList])
def list_parks(request_id: RequestIdDep, session: SessionDep) -> Envelope[ParkList]:
    parks = ParkRepository(session).list_parks()
    return ok(request_id, ParkList(items=parks, total=len(parks)))


@router.get("/{park_id}/configuration", response_model=Envelope[ParkConfiguration])
def read_configuration(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[ParkConfiguration]:
    parks = ParkRepository(session)
    park = parks.get_park(park_id)
    tariff_plan = TariffRepository(session).get_effective_plan(park_id, clock.now().date())

    return ok(
        request_id,
        ParkConfiguration(
            park=park,
            grid_connection=parks.get_grid_connection(park_id),
            assets=parks.list_assets(park_id),
            storage_spec=parks.get_storage_spec(park_id),
            pv_spec=parks.get_pv_spec(park_id),
            meter_points=parks.list_meter_points(park_id),
            tariff_plan=tariff_plan,
        ),
    )
