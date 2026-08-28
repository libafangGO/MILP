"""Materialized dashboard statistics persistence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from energy_api.db.models import DashboardBenefitSnapshotRow, EnergyStatisticsSnapshotRow
from energy_core.timegrid import from_storage, to_storage
from energy_domain import ObjectiveProfile


@dataclass(frozen=True)
class StoredDashboardBenefit:
    plan_id: str
    plan_version: int
    period_start: date
    objective_profile: ObjectiveProfile
    gross_benefit_yuan: float
    degradation_cost_yuan: float
    net_benefit_yuan: float
    calculated_at: datetime


@dataclass(frozen=True)
class StoredEnergyStatistics:
    park_id: str
    period: str
    period_start: datetime
    period_end: datetime
    as_of: datetime
    source: str
    load_kwh: float
    pv_generation_kwh: float
    grid_import_kwh: float
    grid_export_kwh: float
    storage_charge_kwh: float
    storage_discharge_kwh: float


class DashboardStatisticsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_benefit(
        self,
        *,
        park_id: str,
        period_start: date,
        plan_id: str,
        plan_version: int,
        objective_profile: ObjectiveProfile,
        gross_benefit_yuan: float,
        degradation_cost_yuan: float,
        net_benefit_yuan: float,
        calculated_at: datetime,
    ) -> None:
        row = self._session.scalar(
            select(DashboardBenefitSnapshotRow).where(
                DashboardBenefitSnapshotRow.park_id == park_id,
                DashboardBenefitSnapshotRow.period_start == period_start,
            )
        )
        if row is not None and row.plan_version > plan_version:
            return
        if row is None:
            row = DashboardBenefitSnapshotRow(
                id=f"dashboard_benefit_{park_id}_{period_start.isoformat()}",
                park_id=park_id,
                period_start=period_start,
                plan_id=plan_id,
                plan_version=plan_version,
                objective_profile=objective_profile.value,
                gross_benefit_yuan=gross_benefit_yuan,
                degradation_cost_yuan=degradation_cost_yuan,
                net_benefit_yuan=net_benefit_yuan,
                calculated_at=to_storage(calculated_at),
            )
            self._session.add(row)
            return
        row.plan_id = plan_id
        row.plan_version = plan_version
        row.objective_profile = objective_profile.value
        row.gross_benefit_yuan = gross_benefit_yuan
        row.degradation_cost_yuan = degradation_cost_yuan
        row.net_benefit_yuan = net_benefit_yuan
        row.calculated_at = to_storage(calculated_at)

    def list_benefits(
        self,
        *,
        park_id: str,
        start_date: date,
        end_date: date,
    ) -> list[StoredDashboardBenefit]:
        rows = self._session.scalars(
            select(DashboardBenefitSnapshotRow)
            .where(
                DashboardBenefitSnapshotRow.park_id == park_id,
                DashboardBenefitSnapshotRow.period_start >= start_date,
                DashboardBenefitSnapshotRow.period_start <= end_date,
            )
            .order_by(DashboardBenefitSnapshotRow.period_start)
        ).all()
        return [
            StoredDashboardBenefit(
                plan_id=row.plan_id,
                plan_version=row.plan_version,
                period_start=row.period_start,
                objective_profile=ObjectiveProfile(row.objective_profile),
                gross_benefit_yuan=row.gross_benefit_yuan,
                degradation_cost_yuan=row.degradation_cost_yuan,
                net_benefit_yuan=row.net_benefit_yuan,
                calculated_at=from_storage(row.calculated_at),
            )
            for row in rows
        ]

    def upsert_energy(
        self,
        *,
        park_id: str,
        period: str,
        period_start: datetime,
        period_end: datetime,
        as_of: datetime,
        source: str,
        energy: dict[str, float],
    ) -> None:
        period_start_storage = to_storage(period_start)
        row = self._session.scalar(
            select(EnergyStatisticsSnapshotRow).where(
                EnergyStatisticsSnapshotRow.park_id == park_id,
                EnergyStatisticsSnapshotRow.period == period,
                EnergyStatisticsSnapshotRow.period_start == period_start_storage,
            )
        )
        values = {
            "period_end": to_storage(period_end),
            "as_of": to_storage(as_of),
            "source": source,
            **energy,
        }
        if row is None:
            row = EnergyStatisticsSnapshotRow(
                id=f"energy_statistics_{park_id}_{period}_{period_start.isoformat()}",
                park_id=park_id,
                period=period,
                period_start=period_start_storage,
                **values,
            )
            self._session.add(row)
            return
        for key, value in values.items():
            setattr(row, key, value)

    def get_energy(
        self,
        *,
        park_id: str,
        period: str,
        period_start: datetime,
    ) -> StoredEnergyStatistics | None:
        row = self._session.scalar(
            select(EnergyStatisticsSnapshotRow).where(
                EnergyStatisticsSnapshotRow.park_id == park_id,
                EnergyStatisticsSnapshotRow.period == period,
                EnergyStatisticsSnapshotRow.period_start == to_storage(period_start),
            )
        )
        if row is None:
            return None
        return StoredEnergyStatistics(
            park_id=row.park_id,
            period=row.period,
            period_start=from_storage(row.period_start),
            period_end=from_storage(row.period_end),
            as_of=from_storage(row.as_of),
            source=row.source,
            load_kwh=row.load_kwh,
            pv_generation_kwh=row.pv_generation_kwh,
            grid_import_kwh=row.grid_import_kwh,
            grid_export_kwh=row.grid_export_kwh,
            storage_charge_kwh=row.storage_charge_kwh,
            storage_discharge_kwh=row.storage_discharge_kwh,
        )

    def list_energy(
        self,
        *,
        park_id: str,
        period: str,
        start: datetime,
        end: datetime,
    ) -> list[StoredEnergyStatistics]:
        rows = self._session.scalars(
            select(EnergyStatisticsSnapshotRow)
            .where(
                EnergyStatisticsSnapshotRow.park_id == park_id,
                EnergyStatisticsSnapshotRow.period == period,
                EnergyStatisticsSnapshotRow.period_start >= to_storage(start),
                EnergyStatisticsSnapshotRow.period_start < to_storage(end),
            )
            .order_by(EnergyStatisticsSnapshotRow.period_start)
        ).all()
        return [
            StoredEnergyStatistics(
                park_id=row.park_id,
                period=row.period,
                period_start=from_storage(row.period_start),
                period_end=from_storage(row.period_end),
                as_of=from_storage(row.as_of),
                source=row.source,
                load_kwh=row.load_kwh,
                pv_generation_kwh=row.pv_generation_kwh,
                grid_import_kwh=row.grid_import_kwh,
                grid_export_kwh=row.grid_export_kwh,
                storage_charge_kwh=row.storage_charge_kwh,
                storage_discharge_kwh=row.storage_discharge_kwh,
            )
            for row in rows
        ]
