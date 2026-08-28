"""仅使用已完成实测前缀的日内短期预测基线。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from energy_core.timegrid import require_aware, validate_day_grid
from energy_domain import Confidence, ForecastMetrics, ForecastPoint, TelemetryPoint
from energy_forecasting.baseline import BaselineForecast


@dataclass(frozen=True)
class IntradayForecastParameters:
    load_lookback_points: int = 8
    load_ewma_alpha: float = 0.35
    load_decay_points: float = 16.0
    pv_lookback_points: int = 4
    pv_ewma_alpha: float = 0.50
    pv_decay_points: float = 8.0
    pv_reference_floor_kw: float = 20.0
    pv_ratio_min: float = 0.5
    pv_ratio_max: float = 1.5
    parameter_version: str = "intraday-forecast-v1"


@dataclass(frozen=True)
class IntradayForecastBundle:
    load: BaselineForecast
    pv: BaselineForecast


def forecast_intraday_remaining_day(
    *,
    base_timestamps: list[datetime],
    base_load_kw: list[float],
    base_pv_kw: list[float],
    completed_load: list[TelemetryPoint],
    completed_pv: list[TelemetryPoint],
    data_cutoff_time: datetime,
    parameters: IntradayForecastParameters,
    load_run_id: str = "intraday_load",
    pv_run_id: str = "intraday_pv",
) -> IntradayForecastBundle:
    """从日前预测和截止时刻前的残差生成剩余日 P50 曲线。"""
    validate_day_grid(base_timestamps)
    require_aware(data_cutoff_time, field="data_cutoff_time")
    if len(base_load_kw) != len(base_timestamps) or len(base_pv_kw) != len(base_timestamps):
        raise ValueError("日前预测长度必须与 96 点时间网格一致")
    if any(value < 0.0 for value in base_load_kw) or any(value < 0.0 for value in base_pv_kw):
        raise ValueError("日前负荷与光伏预测不得为负")
    try:
        cutoff_index = base_timestamps.index(data_cutoff_time)
    except ValueError as exc:
        raise ValueError("data_cutoff_time 必须是日前时间网格中的区间起点") from exc
    _require_completed_before_cutoff(completed_load, data_cutoff_time)
    _require_completed_before_cutoff(completed_pv, data_cutoff_time)

    timestamp_index = {timestamp: index for index, timestamp in enumerate(base_timestamps)}
    load_residual = _load_residual(
        completed_load,
        base_load_kw,
        timestamp_index,
        parameters,
    )
    pv_ratio = _pv_ratio(
        completed_pv,
        base_pv_kw,
        timestamp_index,
        parameters,
    )
    horizon = base_timestamps[cutoff_index:]
    load_points: list[ForecastPoint] = []
    pv_points: list[ForecastPoint] = []
    for offset, timestamp in enumerate(horizon):
        index = cutoff_index + offset
        load_value = max(
            base_load_kw[index]
            + load_residual * math.exp(-offset / parameters.load_decay_points),
            0.0,
        )
        base_pv = base_pv_kw[index]
        pv_value = (
            0.0
            if base_pv == 0.0
            else max(
                base_pv
                * (1.0 + (pv_ratio - 1.0) * math.exp(-offset / parameters.pv_decay_points)),
                0.0,
            )
        )
        load_points.append(
            ForecastPoint(
                run_id=load_run_id,
                ts=timestamp,
                p50=round(load_value, 6),
                confidence=Confidence.MEDIUM,
                confidence_score=0.65,
            )
        )
        pv_points.append(
            ForecastPoint(
                run_id=pv_run_id,
                ts=timestamp,
                p50=round(pv_value, 6),
                confidence=Confidence.MEDIUM,
                confidence_score=0.65,
            )
        )
    return IntradayForecastBundle(
        load=BaselineForecast(
            points=load_points,
            metrics=ForecastMetrics(sample_count=len(completed_load)),
        ),
        pv=BaselineForecast(
            points=pv_points,
            metrics=ForecastMetrics(sample_count=len(completed_pv)),
        ),
    )


def _require_completed_before_cutoff(points: list[TelemetryPoint], cutoff: datetime) -> None:
    for point in points:
        if point.ts >= cutoff:
            raise ValueError("completed telemetry must be earlier than data_cutoff_time")


def _load_residual(
    points: list[TelemetryPoint],
    base_load_kw: list[float],
    timestamp_index: dict[datetime, int],
    parameters: IntradayForecastParameters,
) -> float:
    residuals = [
        point.value - base_load_kw[timestamp_index[point.ts]]
        for point in sorted(points, key=lambda item: item.ts)
        if point.ts in timestamp_index
    ][-parameters.load_lookback_points :]
    return _ewma(residuals, parameters.load_ewma_alpha) if residuals else 0.0


def _pv_ratio(
    points: list[TelemetryPoint],
    base_pv_kw: list[float],
    timestamp_index: dict[datetime, int],
    parameters: IntradayForecastParameters,
) -> float:
    ratios = [
        point.value / base_pv_kw[timestamp_index[point.ts]]
        for point in sorted(points, key=lambda item: item.ts)
        if point.ts in timestamp_index
        and base_pv_kw[timestamp_index[point.ts]] >= parameters.pv_reference_floor_kw
    ][-parameters.pv_lookback_points :]
    if not ratios:
        return 1.0
    ratio = _ewma(ratios, parameters.pv_ewma_alpha)
    return min(max(ratio, parameters.pv_ratio_min), parameters.pv_ratio_max)


def _ewma(values: list[float], alpha: float) -> float:
    value = values[0]
    for next_value in values[1:]:
        value = alpha * next_value + (1.0 - alpha) * value
    return value
