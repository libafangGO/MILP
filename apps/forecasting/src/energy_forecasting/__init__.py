"""预测服务。

实现见工作包 S1-05。先做朴素基线（同类日 / 辐照度物理换算），
增强模型不优于基线时不得标记为生产版本（docs/00 G-08）。
"""

from energy_forecasting.baseline import (
    BaselineForecast,
    forecast_load_same_time_average,
    forecast_pv_physical,
)

__version__ = "0.1.0"

__all__ = ["BaselineForecast", "forecast_load_same_time_average", "forecast_pv_physical"]
