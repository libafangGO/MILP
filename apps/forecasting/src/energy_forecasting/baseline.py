"""Stage-one baseline forecasting functions."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from energy_domain import Confidence, ForecastMetrics, ForecastPoint, TelemetryPoint


@dataclass(frozen=True)
class BaselineForecast:
    points: list[ForecastPoint]
    metrics: ForecastMetrics


def forecast_load_same_time_average(
    run_id: str,
    history: list[TelemetryPoint],
    horizon_start: datetime,
    horizon_end: datetime,
    *,
    actuals: list[TelemetryPoint] | None = None,
) -> BaselineForecast:
    """负荷朴素基线：按同类时刻（小时:分钟）对历史负荷取均值。"""
    return _same_time_average(
        run_id, history, horizon_start, horizon_end, "mp_load_total", actuals=actuals
    )


def forecast_pv_same_time_average(
    run_id: str,
    history: list[TelemetryPoint],
    horizon_start: datetime,
    horizon_end: datetime,
    *,
    actuals: list[TelemetryPoint] | None = None,
) -> BaselineForecast:
    """光伏朴素基线：按同类时刻对历史光伏出力取均值。

    与负荷基线同构，只消费历史实测，不使用未来气象，
    避免“用当天实测辐照度反推光伏”造成的后见之明。
    """
    return _same_time_average(
        run_id, history, horizon_start, horizon_end, "mp_pv_power", actuals=actuals
    )


def _same_time_average(
    run_id: str,
    history: list[TelemetryPoint],
    horizon_start: datetime,
    horizon_end: datetime,
    point_id: str,
    *,
    actuals: list[TelemetryPoint] | None,
) -> BaselineForecast:
    horizon = _horizon_points(horizon_start, horizon_end)
    by_slot: dict[tuple[int, int], list[float]] = {}
    for point in history:
        if point.point_id != point_id:
            continue
        by_slot.setdefault((point.ts.hour, point.ts.minute), []).append(point.value)

    points: list[ForecastPoint] = []
    for ts in horizon:
        samples = by_slot.get((ts.hour, ts.minute), [])
        if not samples:
            raise ValueError(
                f"缺少 {point_id} 同类时刻历史样本：{ts.hour:02d}:{ts.minute:02d}"
            )
        points.append(
            ForecastPoint(
                run_id=run_id,
                ts=ts,
                p50=round(sum(samples) / len(samples), 6),
                confidence=Confidence.MEDIUM,
                confidence_score=0.65,
            )
        )
    return BaselineForecast(points=points, metrics=_metrics(points, actuals, len(history)))


def _horizon_points(horizon_start: datetime, horizon_end: datetime) -> list[datetime]:
    if horizon_end <= horizon_start:
        raise ValueError("horizon_end must be after horizon_start")
    points: list[datetime] = []
    cursor = horizon_start
    while cursor < horizon_end:
        points.append(cursor)
        cursor += timedelta(minutes=15)
    if len(points) != 96:
        raise ValueError(f"阶段一预测必须为 96 点，收到 {len(points)} 点")
    return points


def _metrics(
    forecast_points: list[ForecastPoint],
    actuals: list[TelemetryPoint] | None,
    sample_count: int,
) -> ForecastMetrics:
    if actuals is None:
        return ForecastMetrics(sample_count=sample_count)

    actual_by_ts = {point.ts: point.value for point in actuals}
    errors: list[float] = []
    actual_sum = 0.0
    for point in forecast_points:
        actual = actual_by_ts.get(point.ts)
        if actual is None:
            continue
        errors.append(point.p50 - actual)
        actual_sum += abs(actual)

    if not errors:
        return ForecastMetrics(sample_count=sample_count)

    abs_errors = [abs(error) for error in errors]
    mae = sum(abs_errors) / len(abs_errors)
    rmse = math.sqrt(sum(error * error for error in errors) / len(errors))
    wape = sum(abs_errors) / actual_sum if actual_sum > 0 else None
    return ForecastMetrics(
        mae=round(mae, 6),
        rmse=round(rmse, 6),
        wape=round(wape, 6) if wape is not None else None,
        sample_count=sample_count,
    )
