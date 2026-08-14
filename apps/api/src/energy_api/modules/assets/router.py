"""Asset listing and availability APIs."""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from energy_api.deps import RequestIdDep, SessionDep
from energy_api.repositories.park_repository import ParkRepository
from energy_api.response import Envelope, ok
from energy_domain import Asset, AssetStatus, AssetType, StorageSpec

router = APIRouter(tags=["assets"])


class AssetItem(BaseModel):
    id: str
    park_id: str
    type: AssetType
    name: str
    rated_power_kw: float
    status: AssetStatus
    storage_spec: StorageSpec | None = None


class AssetListResponse(BaseModel):
    items: list[AssetItem]
    total: int


class UpdateAssetAvailabilityRequest(BaseModel):
    status: AssetStatus
    max_charge_kw: float = Field(ge=0)
    max_discharge_kw: float = Field(ge=0)


@router.get("/assets", response_model=Envelope[AssetListResponse])
def list_assets(
    request_id: RequestIdDep,
    session: SessionDep,
    park_id: str = Query(description="园区 ID"),
) -> Envelope[AssetListResponse]:
    repo = ParkRepository(session)
    storage_spec = repo.get_storage_spec(park_id)
    items = [_asset_item(asset, storage_spec) for asset in repo.list_assets(park_id)]
    return ok(request_id, AssetListResponse(items=items, total=len(items)))


@router.put("/assets/{asset_id}/availability", response_model=Envelope[AssetItem])
def update_asset_availability(
    asset_id: str,
    payload: UpdateAssetAvailabilityRequest,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[AssetItem]:
    asset, storage_spec = ParkRepository(session).update_storage_availability(
        asset_id=asset_id,
        status=payload.status,
        max_charge_kw=payload.max_charge_kw,
        max_discharge_kw=payload.max_discharge_kw,
    )
    return ok(request_id, _asset_item(asset, storage_spec))


def _asset_item(asset: Asset, storage_spec: StorageSpec) -> AssetItem:
    return AssetItem(
        id=asset.id,
        park_id=asset.park_id,
        type=asset.type,
        name=asset.name,
        rated_power_kw=asset.rated_power_kw,
        status=asset.status,
        storage_spec=storage_spec if asset.type == AssetType.STORAGE else None,
    )
