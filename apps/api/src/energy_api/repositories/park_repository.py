"""园区主数据仓储。

ORM 行与领域模型的转换集中在此，其他模块只接触领域模型。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from energy_api.db.models import (
    AssetRow,
    GridConnectionRow,
    MeterPointRow,
    ParkRow,
    PvSpecRow,
    StorageSpecRow,
)
from energy_core.errors import NotFoundError
from energy_core.timegrid import from_storage
from energy_domain import (
    Asset,
    AssetStatus,
    AssetType,
    GridConnection,
    MeterPoint,
    MetricCode,
    Park,
    ParkStatus,
    PvSpec,
    StorageSpec,
)


def _to_park(row: ParkRow) -> Park:
    return Park(
        id=row.id,
        code=row.code,
        name=row.name,
        timezone=row.timezone,
        status=ParkStatus(row.status),
    )


def _to_asset(row: AssetRow) -> Asset:
    return Asset(
        id=row.id,
        park_id=row.park_id,
        type=AssetType(row.type),
        name=row.name,
        rated_power_kw=row.rated_power_kw,
        status=AssetStatus(row.status),
        effective_from=from_storage(row.effective_from),
        effective_to=from_storage(row.effective_to) if row.effective_to else None,
    )


def _to_meter_point(row: MeterPointRow) -> MeterPoint:
    return MeterPoint(
        id=row.id,
        asset_id=row.asset_id,
        code=row.code,
        metric=MetricCode(row.metric),
        unit=row.unit,
        external_code=row.external_code,
    )


class ParkRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_park(self, park_id: str) -> Park:
        row = self._session.get(ParkRow, park_id)
        if row is None:
            raise NotFoundError(f"园区 {park_id} 不存在", park_id=park_id)
        return _to_park(row)

    def list_parks(self) -> list[Park]:
        rows = self._session.scalars(select(ParkRow).order_by(ParkRow.id)).all()
        return [_to_park(row) for row in rows]

    def get_grid_connection(self, park_id: str) -> GridConnection:
        row = self._session.scalars(
            select(GridConnectionRow).where(GridConnectionRow.park_id == park_id)
        ).first()
        if row is None:
            raise NotFoundError(f"园区 {park_id} 未配置并网点", park_id=park_id)
        return GridConnection(
            id=row.id,
            park_id=row.park_id,
            capacity_kw=row.capacity_kw,
            export_limit_kw=row.export_limit_kw,
        )

    def list_assets(self, park_id: str) -> list[Asset]:
        rows = self._session.scalars(
            select(AssetRow).where(AssetRow.park_id == park_id).order_by(AssetRow.id)
        ).all()
        return [_to_asset(row) for row in rows]

    def get_asset(self, asset_id: str) -> Asset:
        row = self._session.get(AssetRow, asset_id)
        if row is None:
            raise NotFoundError(f"资产 {asset_id} 不存在", asset_id=asset_id)
        return _to_asset(row)

    def get_storage_spec(self, park_id: str) -> StorageSpec:
        row = self._session.scalars(
            select(StorageSpecRow)
            .join(AssetRow, AssetRow.id == StorageSpecRow.asset_id)
            .where(AssetRow.park_id == park_id)
        ).first()
        if row is None:
            raise NotFoundError(f"园区 {park_id} 未配置储能", park_id=park_id)
        return StorageSpec(
            asset_id=row.asset_id,
            capacity_kwh=row.capacity_kwh,
            soc_min_percent=row.soc_min_percent,
            soc_max_percent=row.soc_max_percent,
            eta_charge=row.eta_charge,
            eta_discharge=row.eta_discharge,
            max_charge_kw=row.max_charge_kw,
            max_discharge_kw=row.max_discharge_kw,
            degradation_cost_per_kwh=row.degradation_cost_per_kwh,
        )

    def update_storage_availability(
        self,
        *,
        asset_id: str,
        status: AssetStatus,
        max_charge_kw: float,
        max_discharge_kw: float,
    ) -> tuple[Asset, StorageSpec]:
        asset_row = self._session.get(AssetRow, asset_id)
        if asset_row is None:
            raise NotFoundError(f"资产 {asset_id} 不存在", asset_id=asset_id)
        if AssetType(asset_row.type) != AssetType.STORAGE:
            raise NotFoundError(f"资产 {asset_id} 不是储能资产", asset_id=asset_id)
        spec_row = self._session.get(StorageSpecRow, asset_id)
        if spec_row is None:
            raise NotFoundError(f"储能资产 {asset_id} 未配置规格", asset_id=asset_id)
        asset_row.status = status.value
        spec_row.max_charge_kw = max_charge_kw
        spec_row.max_discharge_kw = max_discharge_kw
        self._session.flush()
        return _to_asset(asset_row), StorageSpec(
            asset_id=spec_row.asset_id,
            capacity_kwh=spec_row.capacity_kwh,
            soc_min_percent=spec_row.soc_min_percent,
            soc_max_percent=spec_row.soc_max_percent,
            eta_charge=spec_row.eta_charge,
            eta_discharge=spec_row.eta_discharge,
            max_charge_kw=spec_row.max_charge_kw,
            max_discharge_kw=spec_row.max_discharge_kw,
            degradation_cost_per_kwh=spec_row.degradation_cost_per_kwh,
        )

    def get_pv_spec(self, park_id: str) -> PvSpec:
        row = self._session.scalars(
            select(PvSpecRow)
            .join(AssetRow, AssetRow.id == PvSpecRow.asset_id)
            .where(AssetRow.park_id == park_id)
        ).first()
        if row is None:
            raise NotFoundError(f"园区 {park_id} 未配置光伏", park_id=park_id)
        return PvSpec(
            asset_id=row.asset_id,
            installed_kwp=row.installed_kwp,
            inverter_limit_kw=row.inverter_limit_kw,
        )

    def list_meter_points(self, park_id: str) -> list[MeterPoint]:
        rows = self._session.scalars(
            select(MeterPointRow)
            .join(AssetRow, AssetRow.id == MeterPointRow.asset_id)
            .where(AssetRow.park_id == park_id)
            .order_by(MeterPointRow.id)
        ).all()
        return [_to_meter_point(row) for row in rows]

    def resolve_point_id(self, *, point_id: str | None, external_code: str | None) -> str:
        """把外部编码解析为内部 point_id。

        真实数据接入时外部系统只知道自己的编码，映射必须在适配层完成，
        不允许未知测点直接写入时序表。
        """
        if point_id is not None:
            if self._session.get(MeterPointRow, point_id) is None:
                raise NotFoundError(f"测点 {point_id} 未登记", point_id=point_id)
            return point_id

        if external_code is None:
            raise NotFoundError("必须提供 point_id 或 external_code")

        row = self._session.scalars(
            select(MeterPointRow).where(MeterPointRow.external_code == external_code)
        ).first()
        if row is None:
            raise NotFoundError(
                f"外部编码 {external_code} 未建立测点映射", external_code=external_code
            )
        return row.id
