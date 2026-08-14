"""枚举定义。

枚举值一经冻结不得改义。新增值必须先更新 docs/03 并走契约变更流程。
"""

from __future__ import annotations

from enum import StrEnum


class ParkStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class AssetType(StrEnum):
    STORAGE = "STORAGE"
    PV = "PV"
    LOAD = "LOAD"


class AssetStatus(StrEnum):
    NORMAL = "NORMAL"
    DERATED = "DERATED"
    FAULT = "FAULT"
    OFFLINE = "OFFLINE"


class QualityCode(StrEnum):
    GOOD = "GOOD"
    ESTIMATED = "ESTIMATED"
    MISSING = "MISSING"
    OUTLIER = "OUTLIER"
    STALE = "STALE"
    MANUAL = "MANUAL"

    @property
    def is_algorithm_acceptable(self) -> bool:
        return self in {QualityCode.GOOD, QualityCode.ESTIMATED, QualityCode.MANUAL}


class TariffLabel(StrEnum):
    SHARP = "SHARP"
    PEAK = "PEAK"
    FLAT = "FLAT"
    VALLEY = "VALLEY"


class MetricCode(StrEnum):
    """时序指标字典。新增指标必须先在 docs/03 §3 登记。"""

    PARK_LOAD_TOTAL = "park.load.total"
    PV_POWER_ACTIVE = "pv.power.active"
    GRID_POWER_IMPORT = "grid.power.import"
    GRID_POWER_EXPORT = "grid.power.export"
    STORAGE_POWER = "storage.power"
    STORAGE_SOC = "storage.soc"
    STORAGE_SOH = "storage.soh"
    WEATHER_IRRADIANCE = "weather.irradiance"
    WEATHER_TEMPERATURE = "weather.temperature"
    WEATHER_CLOUD_COVER = "weather.cloud_cover"
    TARIFF_ENERGY_PRICE = "tariff.energy_price"


class ForecastTarget(StrEnum):
    LOAD = "LOAD"
    PV = "PV"
    PRICE = "PRICE"


class RunStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class SolveStatus(StrEnum):
    OPTIMAL = "OPTIMAL"
    FEASIBLE = "FEASIBLE"
    TIME_LIMIT = "TIME_LIMIT"
    INFEASIBLE = "INFEASIBLE"
    FAILED = "FAILED"


class PlanStatus(StrEnum):
    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    PUBLISHED_SIMULATION = "PUBLISHED_SIMULATION"
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ExecutionStatus(StrEnum):
    ON_TRACK = "ON_TRACK"
    DEVIATED = "DEVIATED"
    NOT_EXECUTED = "NOT_EXECUTED"


class Confidence(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class ReasonCode(StrEnum):
    """阶段一使用的调度原因码子集。编码不得复用改义。"""

    LOW_PRICE_CHARGE = "LOW_PRICE_CHARGE"
    HIGH_PRICE_DISCHARGE = "HIGH_PRICE_DISCHARGE"
    PV_SURPLUS_ABSORB = "PV_SURPLUS_ABSORB"
    EXPORT_LIMIT = "EXPORT_LIMIT"
    CAPACITY_LIMIT = "CAPACITY_LIMIT"
    SOC_BOUND = "SOC_BOUND"
    TERMINAL_SOC = "TERMINAL_SOC"
    FAULT_DERATE = "FAULT_DERATE"
    DEMAND_CAPACITY_CONTROL = "DEMAND_CAPACITY_CONTROL"
    DEMAND_RESPONSE = "DEMAND_RESPONSE"
    PV_CURTAILMENT = "PV_CURTAILMENT"
    NO_ACTION_LOW_SPREAD = "NO_ACTION_LOW_SPREAD"


class TerminalSocPolicy(StrEnum):
    EQUAL_INITIAL = "EQUAL_INITIAL"
    RANGE = "RANGE"


class ObjectiveProfile(StrEnum):
    STAGE_1_ARBITRAGE = "STAGE_1_ARBITRAGE"
    ECONOMIC_OPTIMAL = "ECONOMIC_OPTIMAL"
    DEMAND_CAPACITY_CONTROL = "DEMAND_CAPACITY_CONTROL"
    DEMAND_RESPONSE = "DEMAND_RESPONSE"
    COMPREHENSIVE_VALUE = "COMPREHENSIVE_VALUE"
