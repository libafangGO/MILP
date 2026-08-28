"""Forecast run repository."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from energy_api.db.models import ForecastPointRow, ForecastRunRow
from energy_core.errors import NotFoundError
from energy_core.timegrid import from_storage, to_storage
from energy_domain import (
    Confidence,
    ForecastMetrics,
    ForecastPoint,
    ForecastPurpose,
    ForecastRun,
    ForecastTarget,
    RunStatus,
)


def _to_run(row: ForecastRunRow) -> ForecastRun:
    return ForecastRun(
        id=row.id,
        park_id=row.park_id,
        target=ForecastTarget(row.target),
        issue_time=from_storage(row.issue_time),
        horizon_start=from_storage(row.horizon_start),
        horizon_end=from_storage(row.horizon_end),
        interval_minutes=row.interval_minutes,
        model_name=row.model_name,
        model_version=row.model_version,
        baseline_model=row.baseline_model,
        purpose=ForecastPurpose(row.purpose),
        data_cutoff_time=(
            from_storage(row.data_cutoff_time)
            if row.data_cutoff_time is not None
            else None
        ),
        base_plan_id=row.base_plan_id,
        status=RunStatus(row.status),
        metrics=ForecastMetrics.model_validate(row.metrics),
        metrics_baseline=ForecastMetrics.model_validate(row.metrics_baseline),
        created_at=from_storage(row.created_at),
    )


def _to_point(row: ForecastPointRow) -> ForecastPoint:
    return ForecastPoint(
        run_id=row.run_id,
        ts=from_storage(row.ts),
        p50=row.p50,
        p10=row.p10,
        p90=row.p90,
        confidence=Confidence(row.confidence),
        confidence_score=row.confidence_score,
    )


class ForecastRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_run(self, run: ForecastRun, points: list[ForecastPoint]) -> ForecastRun:
        row = ForecastRunRow(
            id=run.id,
            park_id=run.park_id,
            target=run.target.value,
            issue_time=to_storage(run.issue_time),
            horizon_start=to_storage(run.horizon_start),
            horizon_end=to_storage(run.horizon_end),
            interval_minutes=run.interval_minutes,
            model_name=run.model_name,
            model_version=run.model_version,
            baseline_model=run.baseline_model,
            purpose=run.purpose.value,
            data_cutoff_time=(
                to_storage(run.data_cutoff_time)
                if run.data_cutoff_time is not None
                else None
            ),
            base_plan_id=run.base_plan_id,
            status=run.status.value,
            metrics=run.metrics.model_dump(mode="json"),
            metrics_baseline=run.metrics_baseline.model_dump(mode="json"),
            created_at=to_storage(run.created_at),
            points=[
                ForecastPointRow(
                    run_id=point.run_id,
                    ts=to_storage(point.ts),
                    p50=point.p50,
                    p10=point.p10,
                    p90=point.p90,
                    confidence=point.confidence.value,
                    confidence_score=point.confidence_score,
                )
                for point in points
            ],
        )
        self._session.add(row)
        self._session.flush()
        return _to_run(row)

    def get_run_with_points(self, run_id: str) -> tuple[ForecastRun, list[ForecastPoint]]:
        row = self._session.get(ForecastRunRow, run_id)
        if row is None:
            raise NotFoundError(f"预测任务不存在：{run_id}", run_id=run_id)
        return _to_run(row), [_to_point(point) for point in row.points]

    def list_runs(
        self,
        park_id: str,
        *,
        purpose: ForecastPurpose | None = None,
    ) -> list[ForecastRun]:
        stmt = select(ForecastRunRow).where(ForecastRunRow.park_id == park_id)
        if purpose is not None:
            stmt = stmt.where(ForecastRunRow.purpose == purpose.value)
        rows = self._session.scalars(stmt.order_by(ForecastRunRow.created_at.desc())).all()
        return [_to_run(row) for row in rows]

    def latest_complete_run_covering(
        self,
        *,
        park_id: str,
        target: ForecastTarget,
        horizon_start: datetime,
        horizon_end: datetime,
    ) -> tuple[ForecastRun, list[ForecastPoint]] | None:
        row = self._session.scalars(
            select(ForecastRunRow)
            .where(
                ForecastRunRow.park_id == park_id,
                ForecastRunRow.target == target.value,
                ForecastRunRow.status == RunStatus.SUCCEEDED.value,
                ForecastRunRow.horizon_start <= to_storage(horizon_start),
                ForecastRunRow.horizon_end >= to_storage(horizon_end),
            )
            .order_by(ForecastRunRow.created_at.desc())
        ).first()
        if row is None:
            return None
        return _to_run(row), [_to_point(point) for point in row.points]
