"""时序数据仓储。

写入采用 upsert，保证同一 (point_id, ts) 重复接入幂等——
外部系统重推数据是常态，不能因此产生重复点。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from energy_api.db.models import IngestBatchRow, TelemetryRow
from energy_core.timegrid import from_storage, to_storage
from energy_domain import QualityCode, TelemetryPoint

UPSERT_CHUNK_SIZE = 100


def _to_point(row: TelemetryRow) -> TelemetryPoint:
    return TelemetryPoint(
        point_id=row.point_id,
        ts=from_storage(row.ts),
        value=row.value,
        quality=QualityCode(row.quality),
        source=row.source,
        received_at=from_storage(row.received_at),
    )


class TelemetryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_many(self, points: list[TelemetryPoint]) -> int:
        if not points:
            return 0

        accepted = 0
        for start in range(0, len(points), UPSERT_CHUNK_SIZE):
            payload = [
                {
                    "point_id": point.point_id,
                    "ts": to_storage(point.ts),
                    "value": point.value,
                    "quality": point.quality.value,
                    "source": point.source,
                    "received_at": to_storage(point.received_at),
                }
                for point in points[start : start + UPSERT_CHUNK_SIZE]
            ]

            dialect = self._session.get_bind().dialect.name
            insert_stmt = pg_insert if dialect == "postgresql" else sqlite_insert
            stmt = insert_stmt(TelemetryRow).values(payload)
            stmt = stmt.on_conflict_do_update(
                index_elements=[TelemetryRow.point_id, TelemetryRow.ts],
                set_={
                    "value": stmt.excluded.value,
                    "quality": stmt.excluded.quality,
                    "source": stmt.excluded.source,
                    "received_at": stmt.excluded.received_at,
                },
            )
            self._session.execute(stmt)
            accepted += len(payload)
        return accepted

    def query(
        self,
        *,
        point_ids: list[str],
        start: datetime,
        end: datetime,
        limit: int,
    ) -> list[TelemetryPoint]:
        rows = self._session.scalars(
            select(TelemetryRow)
            .where(
                TelemetryRow.point_id.in_(point_ids),
                TelemetryRow.ts >= to_storage(start),
                TelemetryRow.ts < to_storage(end),
            )
            .order_by(TelemetryRow.point_id, TelemetryRow.ts)
            .limit(limit)
        ).all()
        return [_to_point(row) for row in rows]

    def query_completed_prefix(
        self,
        *,
        point_ids: list[str],
        start: datetime,
        cutoff: datetime,
        limit: int = 20_000,
    ) -> list[TelemetryPoint]:
        """读取严格早于截止时刻的实测前缀，防止日内预测窥视未来。"""
        return self.query(point_ids=point_ids, start=start, end=cutoff, limit=limit)

    def count(self, point_id: str) -> int:
        rows = self._session.scalars(
            select(TelemetryRow.ts).where(TelemetryRow.point_id == point_id)
        ).all()
        return len(rows)

    def latest_by_point_ids(
        self,
        point_ids: list[str],
        *,
        as_of: datetime,
    ) -> dict[str, TelemetryPoint]:
        latest: dict[str, TelemetryPoint] = {}
        for point_id in point_ids:
            row = self._session.scalars(
                select(TelemetryRow)
                .where(
                    TelemetryRow.point_id == point_id,
                    TelemetryRow.ts <= to_storage(as_of),
                )
                .order_by(TelemetryRow.ts.desc())
                .limit(1)
            ).first()
            if row is not None:
                latest[point_id] = _to_point(row)
        return latest

    def find_batch(self, idempotency_key: str) -> IngestBatchRow | None:
        return self._session.get(IngestBatchRow, idempotency_key)

    def record_batch(
        self,
        *,
        idempotency_key: str,
        received_at: datetime,
        point_count: int,
        accepted_count: int,
        rejected_count: int,
    ) -> None:
        self._session.add(
            IngestBatchRow(
                idempotency_key=idempotency_key,
                received_at=to_storage(received_at),
                point_count=point_count,
                accepted_count=accepted_count,
                rejected_count=rejected_count,
            )
        )
