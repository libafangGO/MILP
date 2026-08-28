"""日内滚动快照、运行记录与提案的追加式仓储。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from energy_api.db.models import (
    IntradayDispatchProposalPointRow,
    IntradayOptimizationRunRow,
    IntradayReplayExecutionRow,
    SnapshotRow,
)
from energy_core.errors import NotFoundError, ValidationError
from energy_core.timegrid import from_storage, to_storage
from energy_domain import (
    IntradayDispatchProposal,
    IntradayDispatchProposalPoint,
    IntradayOptimizationRun,
    IntradaySnapshotContent,
    ReasonCode,
    SolveStatus,
)
from energy_optimizer.intraday import IntradayOptimizationResult
from energy_optimizer.intraday_validator import validate_intraday_proposal


@dataclass(frozen=True)
class StoredIntradayOptimization:
    run: IntradayOptimizationRun
    proposal: IntradayDispatchProposal | None
    snapshot_payload: dict[str, object] | None


@dataclass(frozen=True)
class IntradayReplayExecutionRecord:
    intraday_run_id: str
    base_plan_id: str
    ts: datetime
    command_kw: float
    start_soc_percent: float
    end_soc_percent: float
    actual_load_kw: float
    actual_pv_kw: float
    grid_import_kw: float
    grid_export_kw: float
    status: str


def _snapshot_id(snapshot: IntradaySnapshotContent) -> str:
    park_hash = hashlib.sha256(snapshot.grid_connection.park_id.encode("utf-8")).hexdigest()[:8]
    return f"snap_intraday_{park_hash}_{snapshot.issue_time.strftime('%Y%m%dT%H%M')}"


def _checksum(payload: dict[str, object]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _to_run(row: IntradayOptimizationRunRow) -> IntradayOptimizationRun:
    return IntradayOptimizationRun(
        id=row.id,
        park_id=row.park_id,
        plan_date=row.plan_date,
        base_plan_id=row.base_plan_id,
        snapshot_id=row.snapshot_id,
        issue_time=from_storage(row.issue_time),
        data_cutoff_time=from_storage(row.data_cutoff_time),
        status=SolveStatus(row.status),
        solver=row.solver,
        solver_version=row.solver_version,
        gap=row.gap,
        solve_seconds=row.solve_seconds,
        fallback_reason=row.fallback_reason,
        created_at=from_storage(row.created_at),
    )


def _to_point(row: IntradayDispatchProposalPointRow) -> IntradayDispatchProposalPoint:
    return IntradayDispatchProposalPoint(
        run_id=row.run_id,
        asset_id=row.asset_id,
        ts=from_storage(row.ts),
        charge_kw=row.charge_kw,
        discharge_kw=row.discharge_kw,
        planned_soc_percent=row.planned_soc_percent,
        grid_import_kw=row.grid_import_kw,
        grid_export_kw=row.grid_export_kw,
        pv_curtail_kw=row.pv_curtail_kw,
        dr_kw=row.dr_kw,
        day_ahead_deviation_kw=row.day_ahead_deviation_kw,
        reason_codes=[ReasonCode(code) for code in row.reason_codes],
    )


def _to_replay_execution(row: IntradayReplayExecutionRow) -> IntradayReplayExecutionRecord:
    return IntradayReplayExecutionRecord(
        intraday_run_id=row.intraday_run_id,
        base_plan_id=row.base_plan_id,
        ts=from_storage(row.ts),
        command_kw=row.command_kw,
        start_soc_percent=row.start_soc_percent,
        end_soc_percent=row.end_soc_percent,
        actual_load_kw=row.actual_load_kw,
        actual_pv_kw=row.actual_pv_kw,
        grid_import_kw=row.grid_import_kw,
        grid_export_kw=row.grid_export_kw,
        status=row.status,
    )


class IntradayOptimizationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_success(self, result: IntradayOptimizationResult) -> StoredIntradayOptimization:
        snapshot = result.snapshot
        existing = self.get_by_effective_key(snapshot.grid_connection.park_id, snapshot.issue_time)
        if existing is not None:
            return existing
        validate_intraday_proposal(snapshot, result.proposal)
        payload = snapshot.model_dump(mode="json")
        snapshot_id = _snapshot_id(snapshot)
        run = result.run.model_copy(update={"snapshot_id": snapshot_id}, deep=True)
        snapshot_row = SnapshotRow(
            id=snapshot_id,
            park_id=run.park_id,
            created_at=to_storage(run.created_at),
            sim_time=to_storage(snapshot.issue_time),
            checksum=_checksum(payload),
            payload=payload,
        )
        run_row = IntradayOptimizationRunRow(
            id=run.id,
            park_id=run.park_id,
            plan_date=run.plan_date,
            base_plan_id=run.base_plan_id,
            snapshot_id=snapshot_id,
            issue_time=to_storage(run.issue_time),
            data_cutoff_time=to_storage(run.data_cutoff_time),
            status=run.status.value,
            solver=run.solver,
            solver_version=run.solver_version,
            gap=run.gap,
            solve_seconds=run.solve_seconds,
            fallback_reason=None,
            created_at=to_storage(run.created_at),
            points=[
                IntradayDispatchProposalPointRow(
                    run_id=run.id,
                    asset_id=point.asset_id,
                    ts=to_storage(point.ts),
                    charge_kw=point.charge_kw,
                    discharge_kw=point.discharge_kw,
                    planned_soc_percent=point.planned_soc_percent,
                    grid_import_kw=point.grid_import_kw,
                    grid_export_kw=point.grid_export_kw,
                    pv_curtail_kw=point.pv_curtail_kw,
                    dr_kw=point.dr_kw,
                    day_ahead_deviation_kw=point.day_ahead_deviation_kw,
                    reason_codes=[code.value for code in point.reason_codes],
                )
                for point in result.proposal.points
            ],
        )
        try:
            self._session.add(snapshot_row)
            self._session.flush()
            self._session.add(run_row)
            self._session.flush()
        except IntegrityError:
            self._session.rollback()
            existing = self.get_by_effective_key(
                snapshot.grid_connection.park_id,
                snapshot.issue_time,
            )
            if existing is not None:
                return existing
            raise
        return StoredIntradayOptimization(
            run=run,
            proposal=result.proposal.model_copy(update={"run_id": run.id}, deep=True),
            snapshot_payload=payload,
        )

    def create_failure(
        self,
        *,
        park_id: str,
        issue_time: datetime,
        base_plan_id: str | None,
        snapshot: IntradaySnapshotContent | None,
        status: SolveStatus,
        reason: str,
    ) -> StoredIntradayOptimization:
        existing = self.get_by_effective_key(park_id, issue_time)
        if existing is not None:
            return existing
        run_id = f"intraday_{issue_time.strftime('%Y%m%dT%H%M')}"
        snapshot_id: str | None = None
        payload: dict[str, object] | None = None
        if snapshot is not None:
            snapshot_id = _snapshot_id(snapshot)
            payload = snapshot.model_dump(mode="json")
            self._session.add(
                SnapshotRow(
                    id=snapshot_id,
                    park_id=park_id,
                    created_at=to_storage(issue_time),
                    sim_time=to_storage(issue_time),
                    checksum=_checksum(payload),
                    payload=payload,
                )
            )
        run = IntradayOptimizationRun(
            id=run_id,
            park_id=park_id,
            plan_date=issue_time.date(),
            base_plan_id=base_plan_id,
            snapshot_id=snapshot_id,
            issue_time=issue_time,
            data_cutoff_time=issue_time,
            status=status,
            fallback_reason=reason,
            created_at=issue_time,
        )
        self._session.add(
            IntradayOptimizationRunRow(
                id=run.id,
                park_id=park_id,
                plan_date=run.plan_date,
                base_plan_id=base_plan_id,
                snapshot_id=snapshot_id,
                issue_time=to_storage(issue_time),
                data_cutoff_time=to_storage(issue_time),
                status=status.value,
                solver=None,
                solver_version=None,
                gap=None,
                solve_seconds=0.0,
                fallback_reason=reason,
                created_at=to_storage(issue_time),
            )
        )
        self._session.flush()
        return StoredIntradayOptimization(run=run, proposal=None, snapshot_payload=payload)

    def get_run(self, run_id: str) -> StoredIntradayOptimization:
        row = self._session.get(IntradayOptimizationRunRow, run_id)
        if row is None:
            raise NotFoundError("日内滚动运行不存在", run_id=run_id)
        proposal = (
            IntradayDispatchProposal(
                run_id=row.id,
                points=[_to_point(point) for point in row.points],
            )
            if row.points
            else None
        )
        snapshot_row = (
            self._session.get(SnapshotRow, row.snapshot_id)
            if row.snapshot_id is not None
            else None
        )
        payload = dict(snapshot_row.payload) if snapshot_row is not None else None
        return StoredIntradayOptimization(
            run=_to_run(row),
            proposal=proposal,
            snapshot_payload=payload,
        )

    def get_by_effective_key(
        self, park_id: str, issue_time: datetime
    ) -> StoredIntradayOptimization | None:
        row = self._session.scalar(
            select(IntradayOptimizationRunRow).where(
                IntradayOptimizationRunRow.park_id == park_id,
                IntradayOptimizationRunRow.issue_time == to_storage(issue_time),
            )
        )
        return self.get_run(row.id) if row is not None else None

    def list_runs(
        self,
        *,
        park_id: str,
        plan_date: date,
        base_plan_id: str | None = None,
    ) -> list[StoredIntradayOptimization]:
        stmt = select(IntradayOptimizationRunRow.id).where(
            IntradayOptimizationRunRow.park_id == park_id,
            IntradayOptimizationRunRow.plan_date == plan_date,
        )
        if base_plan_id is not None:
            stmt = stmt.where(IntradayOptimizationRunRow.base_plan_id == base_plan_id)
        ids = self._session.scalars(stmt.order_by(IntradayOptimizationRunRow.issue_time)).all()
        return [self.get_run(run_id) for run_id in ids]

    def latest_success_before(
        self, *, base_plan_id: str, issue_time: datetime
    ) -> StoredIntradayOptimization | None:
        row = self._session.scalars(
            select(IntradayOptimizationRunRow)
            .where(
                IntradayOptimizationRunRow.base_plan_id == base_plan_id,
                IntradayOptimizationRunRow.issue_time < to_storage(issue_time),
                IntradayOptimizationRunRow.status.in_(
                    [SolveStatus.OPTIMAL.value, SolveStatus.FEASIBLE.value]
                ),
            )
            .order_by(IntradayOptimizationRunRow.issue_time.desc())
        ).first()
        return self.get_run(row.id) if row is not None else None

    def create_replay_execution(
        self, record: IntradayReplayExecutionRecord
    ) -> IntradayReplayExecutionRecord:
        existing = self._session.get(IntradayReplayExecutionRow, record.intraday_run_id)
        if existing is not None:
            stored = _to_replay_execution(existing)
            if stored != record:
                raise ValidationError(
                    "日内回放执行记录已存在且不允许覆盖",
                    intraday_run_id=record.intraday_run_id,
                )
            return stored
        self._session.add(
            IntradayReplayExecutionRow(
                intraday_run_id=record.intraday_run_id,
                base_plan_id=record.base_plan_id,
                ts=to_storage(record.ts),
                command_kw=record.command_kw,
                start_soc_percent=record.start_soc_percent,
                end_soc_percent=record.end_soc_percent,
                actual_load_kw=record.actual_load_kw,
                actual_pv_kw=record.actual_pv_kw,
                grid_import_kw=record.grid_import_kw,
                grid_export_kw=record.grid_export_kw,
                status=record.status,
            )
        )
        self._session.flush()
        return record

    def list_replay_execution_by_plan(
        self, base_plan_id: str, *, before: datetime | None = None
    ) -> list[IntradayReplayExecutionRecord]:
        stmt = select(IntradayReplayExecutionRow).where(
            IntradayReplayExecutionRow.base_plan_id == base_plan_id
        )
        if before is not None:
            stmt = stmt.where(IntradayReplayExecutionRow.ts < to_storage(before))
        rows = self._session.scalars(stmt.order_by(IntradayReplayExecutionRow.ts)).all()
        return [_to_replay_execution(row) for row in rows]
