"""European simulator provider entrypoint.

The backend now uses the European CityLearn + ENTSO-E style provider as the
only simulator source. It still emits the internal telemetry contract expected
by forecasting, optimization, and dashboard APIs.
"""

from energy_domain import Scenario, ScenarioParameters
from energy_simulator.dynamic_tariff import (
    DynamicTariffCurve,
    DynamicTariffPoint,
    dynamic_price_series,
    dynamic_tariff_curve,
)
from energy_simulator.europe_provider import SimulatedTelemetryBatch, generate_scenario_telemetry

__version__ = "0.1.0"

DEFAULT_SCENARIO_ID = "sim_default"
DEFAULT_SCENARIO_SEED = 3101


def default_scenario() -> Scenario:
    """默认演示场景（代码级固定 seed，不再是数据库内置种子）。"""
    return Scenario(
        id=DEFAULT_SCENARIO_ID,
        name="默认演示场景",
        is_builtin=False,
        seed=DEFAULT_SCENARIO_SEED,
        parameters=ScenarioParameters(weather_type="PARTLY_CLOUDY"),
    )


__all__ = [
    "DEFAULT_SCENARIO_ID",
    "DEFAULT_SCENARIO_SEED",
    "DynamicTariffCurve",
    "DynamicTariffPoint",
    "SimulatedTelemetryBatch",
    "default_scenario",
    "dynamic_price_series",
    "dynamic_tariff_curve",
    "generate_scenario_telemetry",
]
