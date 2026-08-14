"""Execution point persistence for simulation review."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from energy_api.db.models import ExecutionPointRow
from energy_core.timegrid import from_storage, to_storage
from energy_domain import DispatchPlan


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
    )


class ExecutionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_from_plan(self, plan: DispatchPlan) -> int:
        payload = [
            {
                "plan_id": plan.id,
                "asset_id": point.asset_id,
                "ts": to_storage(point.ts),
                "planned_kw": point.storage_power_kw,
                "actual_kw": point.storage_power_kw,
                "planned_soc_percent": point.planned_soc_percent,
                "actual_soc_percent": point.planned_soc_percent,
                "status": "ON_TRACK",
            }
            for point in plan.points
        ]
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
            },
        )
        self._session.execute(stmt)
        return len(payload)

    def list_by_plan(self, plan_id: str) -> list[ExecutionPointRecord]:
        rows = self._session.scalars(
            select(ExecutionPointRow)
            .where(ExecutionPointRow.plan_id == plan_id)
            .order_by(ExecutionPointRow.ts)
        ).all()
        return [_to_record(row) for row in rows]
