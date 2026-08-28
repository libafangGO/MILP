"""园区主数据接口。数据来自数据库，种子由 bootstrap 流程写入。"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from energy_api.deps import ClockDep, RequestIdDep, SessionDep
from energy_api.repositories import ParkRepository, TariffRepository
from energy_api.response import Envelope, ok
from energy_domain import (
    Asset,
    DeviceParameterVersion,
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
    device_parameter_version: DeviceParameterVersion


class UpdateDeviceParametersRequest(BaseModel):
    storage_spec: StorageSpec
    grid_connection: GridConnection
    effective_from: datetime | None = None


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

    device_parameters = parks.get_device_parameters(park_id, clock.now())
    return ok(
        request_id,
        ParkConfiguration(
            park=park,
            grid_connection=device_parameters.grid_connection,
            assets=parks.list_assets(park_id),
            storage_spec=device_parameters.storage_spec,
            pv_spec=parks.get_pv_spec(park_id),
            meter_points=parks.list_meter_points(park_id),
            tariff_plan=tariff_plan,
            device_parameter_version=device_parameters,
        ),
    )


@router.put("/{park_id}/device-parameters", response_model=Envelope[DeviceParameterVersion])
def update_device_parameters(
    park_id: str,
    payload: UpdateDeviceParametersRequest,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
) -> Envelope[DeviceParameterVersion]:
    effective_from = payload.effective_from or clock.now()
    version = DeviceParameterVersion(
        id="validation",
        park_id=park_id,
        version=1,
        effective_from=effective_from,
        created_at=clock.now(),
        storage_spec=payload.storage_spec,
        grid_connection=payload.grid_connection,
    )
    created = ParkRepository(session).create_device_parameter_version(
        park_id=park_id,
        effective_from=version.effective_from,
        created_at=version.created_at,
        storage_spec=version.storage_spec,
        grid_connection=version.grid_connection,
    )
    return ok(request_id, created)
