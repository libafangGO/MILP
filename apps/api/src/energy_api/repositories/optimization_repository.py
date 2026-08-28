"""优化运行、调度计划与收益仓储。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from energy_api.db.models import (
    BenefitResultRow,
    DispatchPlanRow,
    DispatchPointRow,
    OptimizationRunRow,
    SnapshotRow,
)
from energy_api.repositories.dashboard_statistics_repository import DashboardStatisticsRepository
from energy_core.errors import DomainError, NotFoundError, ValidationError
from energy_core.timegrid import from_storage, to_storage
from energy_domain import (
    BenefitResult,
    DispatchPlan,
    DispatchPoint,
    ObjectiveProfile,
    OptimizationRun,
    PlanStatus,
    ReasonCode,
    SolveStatus,
)
from energy_optimizer import OptimizationResult


@dataclass(frozen=True)
class StoredOptimization:
    run: OptimizationRun
    plan: DispatchPlan
    benefit: BenefitResult
    snapshot_payload: dict[str, Any]


@dataclass(frozen=True)
class StoredBenefitTrend:
    plan_id: str
    plan_version: int
    period_start: date
    objective_profile: ObjectiveProfile
    gross_benefit_yuan: float
    degradation_cost_yuan: float
    net_benefit_yuan: float


@dataclass(frozen=True)
class LatestPlanRef:
    plan_date: date
    plan_id: str


def _to_run(row: OptimizationRunRow) -> OptimizationRun:
    return OptimizationRun(
        id=row.id,
        snapshot_id=row.snapshot_id,
        park_id=row.park_id,
        objective_profile=ObjectiveProfile(row.objective_profile),
        solver=row.solver,
        solver_version=row.solver_version,
        status=SolveStatus(row.status),
        gap=row.gap,
        solve_seconds=row.solve_seconds,
        code_version=row.code_version,
        created_at=from_storage(row.created_at),
        infeasibility_diagnosis=row.infeasibility_diagnosis,
    )


def _to_point(row: DispatchPointRow) -> DispatchPoint:
    return DispatchPoint(
        plan_id=row.plan_id,
        asset_id=row.asset_id,
        ts=from_storage(row.ts),
        charge_kw=row.charge_kw,
        discharge_kw=row.discharge_kw,
        planned_soc_percent=row.planned_soc_percent,
        grid_import_kw=row.grid_import_kw,
        grid_export_kw=row.grid_export_kw,
        pv_curtail_kw=row.pv_curtail_kw,
        dr_kw=row.dr_kw,
        reason_codes=[ReasonCode(code) for code in row.reason_codes],
        marginal_benefit_yuan=row.marginal_benefit_yuan,
    )


def _to_plan(row: DispatchPlanRow) -> DispatchPlan:
    return DispatchPlan(
        id=row.id,
        run_id=row.run_id,
        park_id=row.park_id,
        plan_date=row.plan_date,
        version=row.version,
        status=PlanStatus(row.status),
        points=[_to_point(point) for point in row.points],
        published_at=from_storage(row.published_at) if row.published_at else None,
    )


def _to_benefit(row: BenefitResultRow) -> BenefitResult:
    return BenefitResult(
        id=row.id,
        park_id=row.park_id,
        period_start=row.period_start,
        baseline_cost_yuan=row.baseline_cost_yuan,
        optimized_cost_yuan=row.optimized_cost_yuan,
        energy_cost_yuan=row.energy_cost_yuan,
        export_revenue_yuan=row.export_revenue_yuan,
        dr_execution_cost_yuan=row.dr_execution_cost_yuan,
        degradation_cost_yuan=row.degradation_cost_yuan,
        charge_start_count=row.charge_start_count,
        discharge_start_count=row.discharge_start_count,
        charge_start_cost_yuan=row.charge_start_cost_yuan,
        discharge_start_cost_yuan=row.discharge_start_cost_yuan,
        storage_start_cost_yuan=row.storage_start_cost_yuan,
        gross_benefit_yuan=row.gross_benefit_yuan,
        net_benefit_yuan=row.net_benefit_yuan,
        throughput_kwh=row.throughput_kwh,
        equivalent_cycles=row.equivalent_cycles,
        calculation_note=row.calculation_note,
    )


class OptimizationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_success(
        self,
        *,
        result: OptimizationResult,
        snapshot_id: str,
        snapshot_checksum: str,
        snapshot_payload: dict[str, Any],
        sim_time: datetime,
        version: int,
        is_dr_reference: bool = False,
    ) -> StoredOptimization:
        identity = snapshot_id.removeprefix("snap_")
        run_id = f"opt_{identity}"
        plan_id = f"plan_{identity}_v{version}"
        benefit_id = f"benefit_{plan_id}"
        snapshot_row = SnapshotRow(
            id=snapshot_id,
            park_id=result.run.park_id,
            created_at=to_storage(result.run.created_at),
            sim_time=to_storage(sim_time),
            checksum=snapshot_checksum,
            payload=snapshot_payload,
        )
        run_row = OptimizationRunRow(
            id=run_id,
            snapshot_id=snapshot_id,
            park_id=result.run.park_id,
            objective_profile=result.run.objective_profile.value,
            solver=result.run.solver,
            solver_version=result.run.solver_version,
            status=result.run.status.value,
            gap=result.run.gap,
            solve_seconds=result.run.solve_seconds,
            code_version=result.run.code_version,
            created_at=to_storage(result.run.created_at),
            infeasibility_diagnosis=result.run.infeasibility_diagnosis,
        )
        plan = result.plan.model_copy(
            update={
                "id": plan_id,
                "run_id": run_id,
                "version": version,
            },
            deep=True,
        )
        plan_row = DispatchPlanRow(
            id=plan.id,
            run_id=run_id,
            park_id=plan.park_id,
            plan_date=plan.plan_date,
            version=version,
            status=plan.status.value,
            published_at=to_storage(plan.published_at) if plan.published_at else None,
            is_dr_reference=is_dr_reference,
            points=[
                DispatchPointRow(
                    plan_id=plan.id,
                    asset_id=point.asset_id,
                    ts=to_storage(point.ts),
                    charge_kw=point.charge_kw,
                    discharge_kw=point.discharge_kw,
                    planned_soc_percent=point.planned_soc_percent,
                    grid_import_kw=point.grid_import_kw,
                    grid_export_kw=point.grid_export_kw,
                    pv_curtail_kw=point.pv_curtail_kw,
                    dr_kw=point.dr_kw,
                    reason_codes=[code.value for code in point.reason_codes],
                    marginal_benefit_yuan=point.marginal_benefit_yuan,
                )
                for point in plan.points
            ],
            benefit=BenefitResultRow(
                id=benefit_id,
                plan_id=plan.id,
                park_id=result.benefit.park_id,
                period_start=result.benefit.period_start,
                baseline_cost_yuan=result.benefit.baseline_cost_yuan,
                optimized_cost_yuan=result.benefit.optimized_cost_yuan,
                energy_cost_yuan=result.benefit.energy_cost_yuan,
                export_revenue_yuan=result.benefit.export_revenue_yuan,
                dr_execution_cost_yuan=result.benefit.dr_execution_cost_yuan,
                degradation_cost_yuan=result.benefit.degradation_cost_yuan,
                charge_start_count=result.benefit.charge_start_count,
                discharge_start_count=result.benefit.discharge_start_count,
                charge_start_cost_yuan=result.benefit.charge_start_cost_yuan,
                discharge_start_cost_yuan=result.benefit.discharge_start_cost_yuan,
                storage_start_cost_yuan=result.benefit.storage_start_cost_yuan,
                gross_benefit_yuan=result.benefit.gross_benefit_yuan,
                net_benefit_yuan=result.benefit.net_benefit_yuan,
                throughput_kwh=result.benefit.throughput_kwh,
                equivalent_cycles=result.benefit.equivalent_cycles,
                calculation_note=result.benefit.calculation_note,
            ),
        )
        self._session.add(snapshot_row)
        self._session.add(run_row)
        self._session.add(plan_row)
        self._session.flush()
        DashboardStatisticsRepository(self._session).upsert_benefit(
            park_id=result.benefit.park_id,
            period_start=result.benefit.period_start,
            plan_id=plan.id,
            plan_version=version,
            objective_profile=result.run.objective_profile,
            gross_benefit_yuan=result.benefit.gross_benefit_yuan,
            degradation_cost_yuan=result.benefit.degradation_cost_yuan,
            net_benefit_yuan=result.benefit.net_benefit_yuan,
            calculated_at=sim_time,
        )
        return self.get_plan(plan.id)

    def get_run(self, run_id: str) -> OptimizationRun:
        row = self._session.get(OptimizationRunRow, run_id)
        if row is None:
            raise NotFoundError(f"优化任务不存在：{run_id}", run_id=run_id)
        return _to_run(row)

    def get_plan(self, plan_id: str) -> StoredOptimization:
        row = self._session.get(DispatchPlanRow, plan_id)
        if row is None:
            raise NotFoundError(f"调度计划不存在：{plan_id}", plan_id=plan_id)
        if row.benefit is None:
            raise NotFoundError(f"调度计划 {plan_id} 未生成收益结果", plan_id=plan_id)
        return StoredOptimization(
            run=_to_run(row.run),
            plan=_to_plan(row),
            benefit=_to_benefit(row.benefit),
            snapshot_payload=dict(row.run.snapshot.payload),
        )

    def get_plan_for_day(
        self,
        *,
        plan_id: str,
        park_id: str,
        plan_date: date,
    ) -> StoredOptimization:
        stored = self.get_plan(plan_id)
        if stored.plan.park_id != park_id or stored.plan.plan_date != plan_date:
            raise ValidationError(
                "调度计划与请求的园区或日期不一致",
                plan_id=plan_id,
                park_id=park_id,
                plan_date=plan_date.isoformat(),
            )
        return stored

    def list_plans(
        self,
        *,
        park_id: str,
        plan_date: date | None = None,
    ) -> list[StoredOptimization]:
        stmt = select(DispatchPlanRow).where(DispatchPlanRow.park_id == park_id)
        if plan_date is not None:
            stmt = stmt.where(DispatchPlanRow.plan_date == plan_date)
        rows = self._session.scalars(
            stmt.order_by(DispatchPlanRow.plan_date.desc(), DispatchPlanRow.version.desc())
        ).all()
        return [self.get_plan(row.id) for row in rows]

    def latest_plan(self, park_id: str, plan_date: date | None = None) -> StoredOptimization:
        stmt = select(DispatchPlanRow.id).where(DispatchPlanRow.park_id == park_id)
        if plan_date is not None:
            stmt = stmt.where(DispatchPlanRow.plan_date == plan_date)
        plan_id = self._session.scalar(
            stmt.order_by(
                DispatchPlanRow.plan_date.desc(), DispatchPlanRow.version.desc()
            ).limit(1)
        )
        if plan_id is None:
            raise NotFoundError("尚未生成调度计划", park_id=park_id)
        return self.get_plan(plan_id)

    def latest_plans_by_profile(
        self,
        *,
        park_id: str,
        profiles: list[ObjectiveProfile],
        plan_date: date | None = None,
    ) -> dict[ObjectiveProfile, StoredOptimization]:
        requested = set(profiles)
        if not requested:
            return {}
        stored_by_profile: dict[ObjectiveProfile, StoredOptimization] = {}
        source_profiles = {
            profile.value
            for profile in requested
            if profile is not ObjectiveProfile.ECONOMIC_OPTIMAL
        }
        if ObjectiveProfile.ECONOMIC_OPTIMAL in requested:
            source_profiles.add(ObjectiveProfile.ECONOMIC_OPTIMAL.value)
            source_profiles.add(ObjectiveProfile.STAGE_1_ARBITRAGE.value)
        stmt = (
            select(DispatchPlanRow.id, OptimizationRunRow.objective_profile)
            .join(OptimizationRunRow, DispatchPlanRow.run_id == OptimizationRunRow.id)
            .where(
                DispatchPlanRow.park_id == park_id,
                OptimizationRunRow.objective_profile.in_(source_profiles),
            )
        )
        if plan_date is not None:
            stmt = stmt.where(DispatchPlanRow.plan_date == plan_date)
        rows = self._session.execute(
            stmt.order_by(DispatchPlanRow.plan_date.desc(), DispatchPlanRow.version.desc())
        ).all()
        for plan_id, profile_value in rows:
            profile = ObjectiveProfile(profile_value)
            if profile is ObjectiveProfile.STAGE_1_ARBITRAGE:
                profile = ObjectiveProfile.ECONOMIC_OPTIMAL
            if profile in requested and profile not in stored_by_profile:
                stored_by_profile[profile] = self.get_plan(plan_id)
                if len(stored_by_profile) == len(requested):
                    break
        return stored_by_profile

    def latest_plans_by_day(
        self,
        *,
        park_id: str,
        start_date: date,
        end_date: date,
    ) -> list[StoredOptimization]:
        rows = self._session.scalars(
            select(DispatchPlanRow)
            .where(
                DispatchPlanRow.park_id == park_id,
                DispatchPlanRow.plan_date >= start_date,
                DispatchPlanRow.plan_date <= end_date,
            )
            .order_by(DispatchPlanRow.plan_date.asc(), DispatchPlanRow.version.desc())
        ).all()
        latest: dict[date, StoredOptimization] = {}
        for row in rows:
            if row.plan_date not in latest:
                latest[row.plan_date] = self.get_plan(row.id)
        return [latest[plan_date] for plan_date in sorted(latest)]

    def latest_benefits_by_day(
        self,
        *,
        park_id: str,
        start_date: date,
        end_date: date,
    ) -> list[StoredBenefitTrend]:
        rows = self._session.execute(
            select(
                DispatchPlanRow.id,
                DispatchPlanRow.plan_date,
                DispatchPlanRow.version,
                OptimizationRunRow.objective_profile,
                BenefitResultRow.period_start,
                BenefitResultRow.gross_benefit_yuan,
                BenefitResultRow.degradation_cost_yuan,
                BenefitResultRow.net_benefit_yuan,
            )
            .join(OptimizationRunRow, DispatchPlanRow.run_id == OptimizationRunRow.id)
            .join(BenefitResultRow, BenefitResultRow.plan_id == DispatchPlanRow.id)
            .where(
                DispatchPlanRow.park_id == park_id,
                DispatchPlanRow.plan_date >= start_date,
                DispatchPlanRow.plan_date <= end_date,
            )
            .order_by(DispatchPlanRow.plan_date.asc(), DispatchPlanRow.version.desc())
        ).all()
        latest: dict[date, StoredBenefitTrend] = {}
        for row in rows:
            if row.plan_date in latest:
                continue
            latest[row.plan_date] = StoredBenefitTrend(
                plan_id=row.id,
                plan_version=row.version,
                period_start=row.period_start,
                objective_profile=ObjectiveProfile(row.objective_profile),
                gross_benefit_yuan=row.gross_benefit_yuan,
                degradation_cost_yuan=row.degradation_cost_yuan,
                net_benefit_yuan=row.net_benefit_yuan,
            )
        return [latest[plan_date] for plan_date in sorted(latest)]

    def latest_plan_refs_by_day(
        self,
        *,
        park_id: str,
        start_date: date,
        end_date: date,
    ) -> list[LatestPlanRef]:
        rows = self._session.execute(
            select(DispatchPlanRow.id, DispatchPlanRow.plan_date, DispatchPlanRow.version)
            .where(
                DispatchPlanRow.park_id == park_id,
                DispatchPlanRow.plan_date >= start_date,
                DispatchPlanRow.plan_date <= end_date,
            )
            .order_by(DispatchPlanRow.plan_date.asc(), DispatchPlanRow.version.desc())
        ).all()
        latest: dict[date, LatestPlanRef] = {}
        for row in rows:
            if row.plan_date not in latest:
                latest[row.plan_date] = LatestPlanRef(
                    plan_date=row.plan_date,
                    plan_id=row.id,
                )
        return [latest[plan_date] for plan_date in sorted(latest)]

    def next_version(self, *, park_id: str, plan_date: date) -> int:
        current = self._session.scalar(
            select(func.max(DispatchPlanRow.version)).where(
                DispatchPlanRow.park_id == park_id,
                DispatchPlanRow.plan_date == plan_date,
            )
        )
        return int(current or 0) + 1

    def get_dr_reference_plan(
        self,
        *,
        plan_id: str,
        park_id: str,
        plan_date: date,
    ) -> StoredOptimization:
        stored = self.get_plan(plan_id)
        row = self._session.get(DispatchPlanRow, plan_id)
        if (
            row is None
            or not row.is_dr_reference
            or stored.plan.park_id != park_id
            or stored.plan.plan_date != plan_date
        ):
            raise DomainError("DR 参考计划必须为同园区、同日期且已显式标记的计划", plan_id=plan_id)
        if len(stored.plan.points) != 96:
            raise DomainError("DR 参考计划必须包含完整 96 点", plan_id=plan_id)
        commitments = stored.snapshot_payload.get("execution_commitments", {})
        if commitments.get("demand_response") is not None:
            raise DomainError("DR 参考计划不得包含需求响应承诺", plan_id=plan_id)
        return stored

    def publish_plan(self, plan_id: str, *, published_at: datetime) -> StoredOptimization:
        row = self._session.get(DispatchPlanRow, plan_id)
        if row is None:
            raise NotFoundError(f"调度计划不存在：{plan_id}", plan_id=plan_id)
        status = PlanStatus(row.status)
        if status == PlanStatus.FAILED:
            raise DomainError(f"失败计划不可发布：{plan_id}", plan_id=plan_id)
        if status == PlanStatus.VALIDATED:
            row.status = PlanStatus.PUBLISHED_SIMULATION.value
            row.published_at = to_storage(published_at)
            self._session.flush()
        return self.get_plan(plan_id)
