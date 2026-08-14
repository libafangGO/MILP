"""默认演示数据写入。

演示电价一律标记 is_demo=True；真实电价由使用方经 /tariffs 接口写入。
种子写入是幂等的，重复执行不会产生重复数据。
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from energy_api.db.models import (
    AssetRow,
    GridConnectionRow,
    MeterPointRow,
    ParkRow,
    PvSpecRow,
    ScenarioRow,
    StorageSpecRow,
    TariffPeriodRow,
    TariffPlanRow,
)
from energy_api.seed.default_park import (
    DEFAULT_ASSETS,
    DEFAULT_GRID,
    DEFAULT_METER_POINTS,
    DEFAULT_PARK,
    DEFAULT_PV_SPEC,
    DEFAULT_SCENARIOS,
    DEFAULT_STORAGE_SPEC,
    DEFAULT_TARIFF,
)
from energy_core.logging import get_logger
from energy_core.timegrid import to_storage

logger = get_logger(__name__)


def seed_default_park(session: Session) -> bool:
    """写入默认园区。已存在时直接返回 False。

    分阶段 flush 是必要的：SQLAlchemy 的插入排序依赖 relationship 而非纯外键列，
    这些表之间只有外键没有 relationship，不显式分段会触发外键约束失败。
    """
    if session.get(ParkRow, DEFAULT_PARK.id) is not None:
        changed = _seed_missing_meter_points(session)
        changed = _seed_missing_scenarios(session) or changed
        if changed:
            session.flush()
        return changed

    session.add(
        ParkRow(
            id=DEFAULT_PARK.id,
            code=DEFAULT_PARK.code,
            name=DEFAULT_PARK.name,
            timezone=DEFAULT_PARK.timezone,
            status=DEFAULT_PARK.status.value,
        )
    )
    session.flush()

    session.add(
        GridConnectionRow(
            id=DEFAULT_GRID.id,
            park_id=DEFAULT_GRID.park_id,
            capacity_kw=DEFAULT_GRID.capacity_kw,
            export_limit_kw=DEFAULT_GRID.export_limit_kw,
        )
    )
    for asset in DEFAULT_ASSETS:
        session.add(
            AssetRow(
                id=asset.id,
                park_id=asset.park_id,
                type=asset.type.value,
                name=asset.name,
                rated_power_kw=asset.rated_power_kw,
                status=asset.status.value,
                effective_from=to_storage(asset.effective_from),
                effective_to=to_storage(asset.effective_to) if asset.effective_to else None,
            )
        )
    session.flush()

    session.add(
        StorageSpecRow(
            asset_id=DEFAULT_STORAGE_SPEC.asset_id,
            capacity_kwh=DEFAULT_STORAGE_SPEC.capacity_kwh,
            soc_min_percent=DEFAULT_STORAGE_SPEC.soc_min_percent,
            soc_max_percent=DEFAULT_STORAGE_SPEC.soc_max_percent,
            eta_charge=DEFAULT_STORAGE_SPEC.eta_charge,
            eta_discharge=DEFAULT_STORAGE_SPEC.eta_discharge,
            max_charge_kw=DEFAULT_STORAGE_SPEC.max_charge_kw,
            max_discharge_kw=DEFAULT_STORAGE_SPEC.max_discharge_kw,
            degradation_cost_per_kwh=DEFAULT_STORAGE_SPEC.degradation_cost_per_kwh,
        )
    )
    session.add(
        PvSpecRow(
            asset_id=DEFAULT_PV_SPEC.asset_id,
            installed_kwp=DEFAULT_PV_SPEC.installed_kwp,
            inverter_limit_kw=DEFAULT_PV_SPEC.inverter_limit_kw,
        )
    )
    _seed_missing_meter_points(session)

    session.add(
        TariffPlanRow(
            id=DEFAULT_TARIFF.id,
            park_id=DEFAULT_TARIFF.park_id,
            name=DEFAULT_TARIFF.name,
            export_price_yuan_per_kwh=DEFAULT_TARIFF.export_price_yuan_per_kwh,
            is_demo=DEFAULT_TARIFF.is_demo,
            effective_from=DEFAULT_TARIFF.effective_from,
            effective_to=DEFAULT_TARIFF.effective_to,
            source=DEFAULT_TARIFF.source,
            periods=[
                TariffPeriodRow(
                    plan_id=DEFAULT_TARIFF.id,
                    label=period.label.value,
                    start_time=period.start_time,
                    end_time=period.end_time,
                    price_yuan_per_kwh=period.price_yuan_per_kwh,
                    season=period.season,
                )
                for period in DEFAULT_TARIFF.periods
            ],
        )
    )
    _seed_missing_scenarios(session)
    session.flush()
    logger.info("seed.default_park_created", park_id=DEFAULT_PARK.id)
    return True


def _seed_missing_meter_points(session: Session) -> bool:
    changed = False
    for point in DEFAULT_METER_POINTS:
        if session.get(MeterPointRow, point.id) is not None:
            continue
        session.add(
            MeterPointRow(
                id=point.id,
                asset_id=point.asset_id,
                code=point.code,
                metric=point.metric.value,
                unit=point.unit,
                external_code=point.external_code,
            )
        )
        changed = True
    return changed


def _seed_missing_scenarios(session: Session) -> bool:
    changed = False
    for scenario in DEFAULT_SCENARIOS:
        if session.get(ScenarioRow, scenario.id) is not None:
            continue
        session.add(
            ScenarioRow(
                id=scenario.id,
                name=scenario.name,
                description=scenario.description,
                is_builtin=scenario.is_builtin,
                seed=scenario.seed,
                parameters=scenario.parameters.model_dump(mode="json"),
                version=scenario.version,
                created_from=scenario.created_from,
            )
        )
        changed = True
    return changed
