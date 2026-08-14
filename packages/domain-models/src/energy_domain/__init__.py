"""领域模型：docs/03-DOMAIN_AND_API_CONTRACTS.md 的唯一真相源。

修改本包中的字段名、单位、符号、枚举值前，必须先走 docs/03 §7 的契约变更流程。
"""

from energy_domain.benefit import BenefitResult, ExecutionPoint
from energy_domain.enums import (
    AssetStatus,
    AssetType,
    Confidence,
    ExecutionStatus,
    ForecastTarget,
    MetricCode,
    ObjectiveProfile,
    ParkStatus,
    PlanStatus,
    QualityCode,
    ReasonCode,
    RunStatus,
    SolveStatus,
    TariffLabel,
    TerminalSocPolicy,
)
from energy_domain.forecast import ForecastMetrics, ForecastPoint, ForecastRun
from energy_domain.optimization import (
    DispatchPlan,
    DispatchPoint,
    OptimizationParameters,
    OptimizationRun,
    Snapshot,
    SnapshotContent,
)
from energy_domain.park import (
    Asset,
    GridConnection,
    MeterPoint,
    Park,
    PvSpec,
    StorageSpec,
)
from energy_domain.scenario import Scenario, ScenarioParameters
from energy_domain.telemetry import TariffPeriod, TariffPlan, TelemetryPoint

__all__ = [
    "Asset",
    "AssetStatus",
    "AssetType",
    "BenefitResult",
    "Confidence",
    "DispatchPlan",
    "DispatchPoint",
    "ExecutionPoint",
    "ExecutionStatus",
    "ForecastMetrics",
    "ForecastPoint",
    "ForecastRun",
    "ForecastTarget",
    "GridConnection",
    "MeterPoint",
    "MetricCode",
    "ObjectiveProfile",
    "OptimizationParameters",
    "OptimizationRun",
    "Park",
    "ParkStatus",
    "PlanStatus",
    "PvSpec",
    "QualityCode",
    "ReasonCode",
    "RunStatus",
    "Scenario",
    "ScenarioParameters",
    "Snapshot",
    "SnapshotContent",
    "SolveStatus",
    "StorageSpec",
    "TariffLabel",
    "TariffPeriod",
    "TariffPlan",
    "TelemetryPoint",
    "TerminalSocPolicy",
]
