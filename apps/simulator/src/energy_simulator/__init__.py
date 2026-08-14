"""European simulator provider entrypoint.

The backend now uses the European CityLearn + ENTSO-E style provider as the
only simulator source. It still emits the internal telemetry contract expected
by forecasting, optimization, and dashboard APIs.
"""

from energy_simulator.dynamic_tariff import (
    DynamicTariffCurve,
    DynamicTariffPoint,
    dynamic_price_series,
    dynamic_tariff_curve,
)
from energy_simulator.europe_provider import SimulatedTelemetryBatch, generate_scenario_telemetry

__version__ = "0.1.0"

__all__ = [
    "DynamicTariffCurve",
    "DynamicTariffPoint",
    "SimulatedTelemetryBatch",
    "dynamic_price_series",
    "dynamic_tariff_curve",
    "generate_scenario_telemetry",
]
