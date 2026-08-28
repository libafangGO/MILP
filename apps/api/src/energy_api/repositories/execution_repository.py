"""Execution point persistence for simulation review."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from energy_api.db.models import ExecutionPointRow, IntradayExecutionDecisionRow
from energy_core.timegrid import DELTA_T_HOURS, from_storage, to_storage
from energy_domain import (
    DispatchPlan,
    ExecutionEvidence,
    ExecutionEvidenceSource,
    StorageSpec,
)


@dataclass(frozen=True)
class ExecutionPointRecord:
    plan_id: str
    asset_id: str
    ts: datetime
    planned_kw: float
    actual_kw: float
    planned_soc_percent: float
    actual_soc_percent: float
    status: str
    reason_codes: list[str] = field(default_factory=list)
    commitment_deviation_kw: float = 0.0
    terminal_soc_deviation_percent: float = 0.0
    evidence_source: ExecutionEvidenceSource = ExecutionEvidenceSource.LEGACY_UNKNOWN
    evidence: ExecutionEvidence | None = None
    execution_mode: str | None = None


@dataclass(frozen=True)
class ExecutionUpsertResult:
    point_count: int
    final_soc_percent: float


@dataclass(frozen=True)
class IntradayExecutionDecisionRecord:
    base_plan_id: str
    ts: datetime
    intraday_run_id: str | None
    request_source: str
    day_ahead_storage_kw: float
    requested_storage_kw: float
    controller_command_kw: float
    request_execution_deviation_kw: float
    forecast_load_kw: float
    forecast_pv_kw: float
    start_soc_percent: float
    fallback_reason: str | None = None


def _to_record(row: ExecutionPointRow) -> ExecutionPointRecord:
    return ExecutionPointRecord(
        plan_id=row.plan_id,
        asset_id=row.asset_id,
        ts=from_storage(row.ts),
        planned_kw=row.planned_kw,
        actual_kw=row.actual_kw,
        planned_soc_percent=row.planned_soc_percent,
        actual_soc_percent=row.actual_soc_percent,
        status=row.status,
        reason_codes=list(row.reason_codes),
        commitment_deviation_kw=row.commitment_deviation_kw,
        terminal_soc_deviation_percent=row.terminal_soc_deviation_percent,
        evidence_source=ExecutionEvidenceSource(row.evidence_source),
        evidence=(
            ExecutionEvidence.model_validate(row.evidence_payload)
            if row.evidence_payload is not None
            else None
        ),
        execution_mode=row.execution_mode,
    )


def evolve_storage_soc(
    storage_spec: StorageSpec,
    initial_soc_percent: float,
    charge_kw_series: list[float],
    discharge_kw_series: list[float],
) -> list[float]:
    """Evolve SOC with the same energy equation used by the optimizer."""
    min_energy_kwh = storage_spec.energy_at(storage_spec.soc_min_percent)
    max_energy_kwh = storage_spec.energy_at(storage_spec.soc_max_percent)
    energy_kwh = storage_spec.energy_at(initial_soc_percent)

    soc_series: list[float] = []
    for charge_kw, discharge_kw in zip(charge_kw_series, discharge_kw_series, strict=True):
        energy_kwh += (
            storage_spec.eta_charge * charge_kw * DELTA_T_HOURS
            - discharge_kw * DELTA_T_HOURS / storage_spec.eta_discharge
        )
        energy_kwh = min(max(energy_kwh, min_energy_kwh), max_energy_kwh)
        soc_series.append(round(storage_spec.soc_at(energy_kwh), 6))
    return soc_series


class ExecutionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_from_plan(
        self,
        plan: DispatchPlan,
        *,
        storage_spec: StorageSpec,
        initial_soc_percent: float,
    ) -> ExecutionUpsertResult:
        """Persist execution points for the current minimal plan-following mode.

        This keeps the old stage-one behavior while the real load/PV execution
        replay is designed: actual_kw follows planned_kw, and actual SOC is
        independently evolved from charge/discharge physics.
        """
        soc_series = evolve_storage_soc(
            storage_spec,
            initial_soc_percent,
            [point.charge_kw for point in plan.points],
            [point.discharge_kw for point in plan.points],
        )

        records = [
            ExecutionPointRecord(
                plan_id=plan.id,
                asset_id=point.asset_id,
                ts=point.ts,
                planned_kw=point.storage_power_kw,
                actual_kw=point.storage_power_kw,
                planned_soc_percent=point.planned_soc_percent,
                actual_soc_percent=actual_soc,
                status="ON_TRACK",
                reason_codes=["PLAN_FOLLOWED"],
                evidence_source=ExecutionEvidenceSource.PLAN_FOLLOW_COMPATIBILITY,
            )
            for point, actual_soc in zip(plan.points, soc_series, strict=True)
        ]
        return self.upsert_records(records)

    def upsert_records(
        self,
        records: list[ExecutionPointRecord],
    ) -> ExecutionUpsertResult:
        payload: list[dict[str, object]] = [
            {
                "plan_id": record.plan_id,
                "asset_id": record.asset_id,
                "ts": to_storage(record.ts),
                "planned_kw": record.planned_kw,
                "actual_kw": record.actual_kw,
                "planned_soc_percent": record.planned_soc_percent,
                "actual_soc_percent": record.actual_soc_percent,
                "status": record.status,
                "reason_codes": record.reason_codes or [],
                "commitment_deviation_kw": record.commitment_deviation_kw,
                "terminal_soc_deviation_percent": record.terminal_soc_deviation_percent,
                "evidence_source": record.evidence_source.value,
                "evidence_payload": (
                    record.evidence.model_dump(mode="json") if record.evidence is not None else None
                ),
                "execution_mode": record.execution_mode,
            }
            for record in records
        ]
        if not payload:
            return ExecutionUpsertResult(point_count=0, final_soc_percent=0.0)

        dialect = self._session.get_bind().dialect.name
        insert_stmt = pg_insert if dialect == "postgresql" else sqlite_insert
        stmt = insert_stmt(ExecutionPointRow).values(payload)
        stmt = stmt.on_conflict_do_update(
            index_elements=[ExecutionPointRow.plan_id, ExecutionPointRow.ts],
            set_={
                "asset_id": stmt.excluded.asset_id,
                "planned_kw": stmt.excluded.planned_kw,
                "actual_kw": stmt.excluded.actual_kw,
                "planned_soc_percent": stmt.excluded.planned_soc_percent,
                "actual_soc_percent": stmt.excluded.actual_soc_percent,
                "status": stmt.excluded.status,
                "reason_codes": stmt.excluded.reason_codes,
                "commitment_deviation_kw": stmt.excluded.commitment_deviation_kw,
                "terminal_soc_deviation_percent": stmt.excluded.terminal_soc_deviation_percent,
                "evidence_source": stmt.excluded.evidence_source,
                "evidence_payload": stmt.excluded.evidence_payload,
                "execution_mode": stmt.excluded.execution_mode,
            },
        )
        self._session.execute(stmt)
        return ExecutionUpsertResult(
            point_count=len(payload),
            final_soc_percent=records[-1].actual_soc_percent,
        )

    def create_intraday_decision(
        self,
        record: IntradayExecutionDecisionRecord,
    ) -> IntradayExecutionDecisionRecord:
        existing = self._session.get(
            IntradayExecutionDecisionRow,
            (record.base_plan_id, to_storage(record.ts)),
        )
        if existing is not None:
            return IntradayExecutionDecisionRecord(
                base_plan_id=existing.base_plan_id,
                ts=from_storage(existing.ts),
                intraday_run_id=existing.intraday_run_id,
                request_source=existing.request_source,
                day_ahead_storage_kw=existing.day_ahead_storage_kw,
                requested_storage_kw=existing.requested_storage_kw,
                controller_command_kw=existing.controller_command_kw,
                request_execution_deviation_kw=existing.request_execution_deviation_kw,
                forecast_load_kw=existing.forecast_load_kw,
                forecast_pv_kw=existing.forecast_pv_kw,
                start_soc_percent=existing.start_soc_percent,
                fallback_reason=existing.fallback_reason,
            )
        self._session.add(
            IntradayExecutionDecisionRow(
                base_plan_id=record.base_plan_id,
                ts=to_storage(record.ts),
                intraday_run_id=record.intraday_run_id,
                request_source=record.request_source,
                day_ahead_storage_kw=record.day_ahead_storage_kw,
                requested_storage_kw=record.requested_storage_kw,
                controller_command_kw=record.controller_command_kw,
                request_execution_deviation_kw=record.request_execution_deviation_kw,
                forecast_load_kw=record.forecast_load_kw,
                forecast_pv_kw=record.forecast_pv_kw,
                start_soc_percent=record.start_soc_percent,
                fallback_reason=record.fallback_reason,
            )
        )
        self._session.flush()
        return record

    def list_by_plan(self, plan_id: str) -> list[ExecutionPointRecord]:
        rows = self._session.scalars(
            select(ExecutionPointRow)
            .where(ExecutionPointRow.plan_id == plan_id)
            .order_by(ExecutionPointRow.ts)
        ).all()
        return [_to_record(row) for row in rows]

    def list_by_plans(self, plan_ids: list[str]) -> list[ExecutionPointRecord]:
        if not plan_ids:
            return []
        rows = self._session.scalars(
            select(ExecutionPointRow)
            .where(ExecutionPointRow.plan_id.in_(plan_ids))
            .order_by(ExecutionPointRow.ts)
        ).all()
        return [_to_record(row) for row in rows]
