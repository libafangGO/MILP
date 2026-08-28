"""时序数据接口。

**这是真实园区历史/实时数据的接入点**（docs/07 ADR-008）。
外部系统按自己的编码推送，平台通过 external_code 映射到内部 point_id。

安全与正确性约束：
1. 幂等：同一 Idempotency-Key 重复提交直接返回首次结果
2. 幂等：同一 (point_id, ts) 重复写入执行 upsert，不产生重复点
3. 未登记的测点一律拒绝，不允许凭外部字段凭空建点
4. 单批次点数与查询跨度均有上限，防止一次拉垮数据库
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, Field

from energy_api.deps import ClockDep, RequestIdDep, SessionDep, SettingsDep
from energy_api.repositories import ParkRepository, TelemetryRepository
from energy_api.response import Envelope, ok
from energy_api.services.dashboard_snapshot_builder import refresh_energy_statistics_for_dates
from energy_core.errors import NotFoundError, ValidationError
from energy_core.timegrid import PARK_TIMEZONE, require_aware
from energy_domain import QualityCode, TelemetryPoint

router = APIRouter(tags=["telemetry"])

MAX_BATCH_POINTS = 20_000
MAX_QUERY_POINTS = 50_000


class IngestPoint(BaseModel):
    point_id: str | None = Field(default=None, description="内部测点 ID")
    external_code: str | None = Field(default=None, description="外部系统编码，与 point_id 二选一")
    ts: datetime
    value: float
    quality: QualityCode = QualityCode.GOOD


class IngestRequest(BaseModel):
    source: str = Field(default="EXTERNAL", max_length=32)
    points: list[IngestPoint] = Field(min_length=1)


class IngestRejection(BaseModel):
    index: int
    reason: str


class IngestResult(BaseModel):
    accepted: int
    rejected: int
    rejections: list[IngestRejection]
    is_replay: bool = Field(default=False, description="命中幂等键，本次未重复写入")


class TelemetryQueryResult(BaseModel):
    items: list[TelemetryPoint]
    total: int
    truncated: bool


@router.post("/telemetry:batch-ingest", response_model=Envelope[IngestResult])
def batch_ingest(
    payload: IngestRequest,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Envelope[IngestResult]:
    if len(payload.points) > MAX_BATCH_POINTS:
        raise ValidationError(
            f"单批次最多 {MAX_BATCH_POINTS} 个点，收到 {len(payload.points)} 个",
            received=len(payload.points),
        )

    telemetry_repo = TelemetryRepository(session)

    if idempotency_key:
        existing = telemetry_repo.find_batch(idempotency_key)
        if existing is not None:
            return ok(
                request_id,
                IngestResult(
                    accepted=existing.accepted_count,
                    rejected=existing.rejected_count,
                    rejections=[],
                    is_replay=True,
                ),
            )

    park_repo = ParkRepository(session)
    received_at = clock.now()

    resolved: list[TelemetryPoint] = []
    rejections: list[IngestRejection] = []

    for index, item in enumerate(payload.points):
        try:
            point_id = park_repo.resolve_point_id(
                point_id=item.point_id, external_code=item.external_code
            )
            require_aware(item.ts, field="ts")
        except (NotFoundError, ValueError) as exc:
            message = exc.message if isinstance(exc, NotFoundError) else str(exc)
            rejections.append(IngestRejection(index=index, reason=message))
            continue

        resolved.append(
            TelemetryPoint(
                point_id=point_id,
                ts=item.ts,
                value=item.value,
                quality=item.quality,
                source=payload.source,
                received_at=received_at,
            )
        )

    accepted = telemetry_repo.upsert_many(resolved)

    if accepted:
        affected_dates = {point.ts.astimezone(PARK_TIMEZONE).date() for point in resolved}
        for park_id in park_repo.park_ids_for_point_ids([point.point_id for point in resolved]):
            refresh_energy_statistics_for_dates(
                session,
                park_id=park_id,
                dates=affected_dates,
                as_of=received_at,
            )

    if idempotency_key:
        telemetry_repo.record_batch(
            idempotency_key=idempotency_key,
            received_at=received_at,
            point_count=len(payload.points),
            accepted_count=accepted,
            rejected_count=len(rejections),
        )

    return ok(
        request_id,
        IngestResult(accepted=accepted, rejected=len(rejections), rejections=rejections),
    )


@router.get("/telemetry", response_model=Envelope[TelemetryQueryResult])
def query_telemetry(
    request_id: RequestIdDep,
    session: SessionDep,
    settings: SettingsDep,
    point_ids: list[str] = Query(description="测点 ID，可重复传入"),
    start: datetime = Query(description="起始时间，含"),
    end: datetime = Query(description="结束时间，不含"),
) -> Envelope[TelemetryQueryResult]:
    require_aware(start, field="start")
    require_aware(end, field="end")

    if end <= start:
        raise ValidationError("end 必须晚于 start", start=start.isoformat(), end=end.isoformat())

    span_days = (end - start).total_seconds() / 86400
    if span_days > settings.telemetry_max_span_days:
        raise ValidationError(
            f"查询跨度 {span_days:.1f} 天超过上限 {settings.telemetry_max_span_days} 天",
            max_span_days=settings.telemetry_max_span_days,
        )

    items = TelemetryRepository(session).query(
        point_ids=point_ids, start=start, end=end, limit=MAX_QUERY_POINTS + 1
    )
    truncated = len(items) > MAX_QUERY_POINTS
    if truncated:
        items = items[:MAX_QUERY_POINTS]

    return ok(
        request_id,
        TelemetryQueryResult(items=items, total=len(items), truncated=truncated),
    )
