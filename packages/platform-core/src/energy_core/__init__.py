"""平台公共内核。

对外只暴露稳定契约：时钟、时间网格常量、配置、日志、错误。
"""

from energy_core.clock import (
    Clock,
    ClockMode,
    ClockState,
    FixedClock,
    RealClock,
    SimulationClock,
)
from energy_core.errors import (
    DataQualityError,
    DomainError,
    InfeasibleError,
    PlatformError,
)
from energy_core.timegrid import (
    DELTA_T_HOURS,
    INTERVAL_MINUTES,
    PARK_TIMEZONE,
    POINTS_PER_DAY,
    day_grid,
    floor_to_interval,
    validate_day_grid,
)

__all__ = [
    "DELTA_T_HOURS",
    "INTERVAL_MINUTES",
    "PARK_TIMEZONE",
    "POINTS_PER_DAY",
    "Clock",
    "ClockMode",
    "ClockState",
    "DataQualityError",
    "DomainError",
    "FixedClock",
    "InfeasibleError",
    "PlatformError",
    "RealClock",
    "SimulationClock",
    "day_grid",
    "floor_to_interval",
    "validate_day_grid",
]
