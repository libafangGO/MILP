from __future__ import annotations

import pytest
from pydantic import ValidationError

from energy_domain import (
    DemandResponseCommitment,
    DrBaselineSource,
    ExecutionCommitments,
    OptimizationParameters,
)


def test_execution_commitments_reject_reference_baseline_without_plan_id() -> None:
    """防止参考计划型 DR 基线在没有可追溯计划时进入快照。"""
    with pytest.raises(ValidationError, match="reference_plan_id"):
        DemandResponseCommitment(
            start_time="18:00",
            end_time="19:00",
            baseline_grid_import_kw=[3000.0] * 96,
            required_reduction_kw=500.0,
            baseline_source=DrBaselineSource.REFERENCE_PLAN,
        )


def test_demand_response_commitment_rejects_non_96_point_external_baseline() -> None:
    """防止不完整的外部 DR 基线破坏 96 点计划口径。"""
    with pytest.raises(ValidationError, match="96"):
        DemandResponseCommitment(
            start_time="18:00",
            end_time="19:00",
            baseline_grid_import_kw=[3000.0] * 95,
            required_reduction_kw=500.0,
            baseline_source=DrBaselineSource.EXTERNAL,
        )


def test_optimization_parameters_default_terminal_soc_tolerance_is_five_percent() -> None:
    """防止日末 SOC 容差意外回退到历史的 ±1 个百分点。"""
    assert OptimizationParameters().terminal_soc_tolerance_percent == 5.0


def test_execution_commitments_default_to_five_percent_terminal_tolerance() -> None:
    assert ExecutionCommitments().terminal_soc_tolerance_percent == 5.0


def test_day_ahead_storage_parameters_default_to_legacy_start_costs() -> None:
    params = OptimizationParameters()

    assert params.dispatch_reserve_ratio == 0.0
    assert params.min_charge_kw == 0.0
    assert params.min_discharge_kw == 0.0
    assert params.effective_charge_start_cost_yuan_per_start == 25.0
    assert params.effective_discharge_start_cost_yuan_per_start == 25.0


def test_directional_start_cost_overrides_legacy_cost_independently() -> None:
    params = OptimizationParameters(
        storage_switch_cost_yuan_per_transition=25.0,
        charge_start_cost_yuan_per_start=3.0,
    )

    assert params.effective_charge_start_cost_yuan_per_start == 3.0
    assert params.effective_discharge_start_cost_yuan_per_start == 25.0


@pytest.mark.parametrize(
    "field,value",
    [
        ("dispatch_reserve_ratio", -0.01),
        ("dispatch_reserve_ratio", 1.01),
        ("min_charge_kw", -1.0),
        ("min_discharge_kw", -1.0),
        ("charge_start_cost_yuan_per_start", -1.0),
        ("discharge_start_cost_yuan_per_start", -1.0),
    ],
)
def test_day_ahead_storage_parameters_reject_invalid_values(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        OptimizationParameters(**{field: value})
