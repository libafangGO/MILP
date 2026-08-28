from __future__ import annotations

import pytest
from pydantic import ValidationError

from energy_api.modules.dashboard.strategy_explanation import (
    DayAheadExplanationInput,
    ExecutionExplanationInput,
    explain_day_ahead,
    explain_execution,
)
from energy_domain.explanation import ExecutionEvidence, ExecutionEvidenceSource


def _evidence(**updates: float) -> dict[str, float]:
    values: dict[str, float] = {
        "actual_load_kw": 1200.0,
        "actual_pv_kw": 300.0,
        "planned_grid_import_kw": 500.0,
        "planned_grid_export_kw": 0.0,
        "actual_grid_import_kw": 580.0,
        "actual_grid_export_kw": 0.0,
        "requested_storage_kw": 500.0,
        "available_charge_kw": 400.0,
        "available_discharge_kw": 320.0,
        "physical_min_kw": -400.0,
        "physical_max_kw": 400.0,
        "terminal_min_kw": -300.0,
        "terminal_max_kw": 300.0,
        "plan_storage_deviation_kw": -180.0,
        "plan_grid_deviation_kw": 180.0,
        "business_target_deviation_kw": 0.0,
    }
    values.update(updates)
    return values


def test_execution_evidence_accepts_controller_bounds() -> None:
    evidence = ExecutionEvidence(**_evidence())

    assert evidence.actual_load_kw == pytest.approx(1200.0)
    assert evidence.available_discharge_kw == pytest.approx(320.0)
    assert evidence.physical_min_kw <= evidence.physical_max_kw
    assert evidence.terminal_min_kw <= evidence.terminal_max_kw


def test_execution_evidence_rejects_reversed_physical_bounds() -> None:
    with pytest.raises(ValidationError, match="physical_min_kw"):
        ExecutionEvidence(**_evidence(physical_min_kw=200.0, physical_max_kw=-200.0))


def test_execution_evidence_rejects_reversed_terminal_bounds() -> None:
    with pytest.raises(ValidationError, match="terminal_min_kw"):
        ExecutionEvidence(**_evidence(terminal_min_kw=200.0, terminal_max_kw=-200.0))


def test_execution_evidence_rejects_non_finite_measurements() -> None:
    with pytest.raises(ValidationError, match="finite"):
        ExecutionEvidence(**_evidence(actual_load_kw=float("nan")))


def test_execution_evidence_sources_are_append_only_values() -> None:
    assert [source.value for source in ExecutionEvidenceSource] == [
        "ACTUAL_EXECUTION_REPLAY",
        "PLAN_FOLLOW_COMPATIBILITY",
        "LEGACY_UNKNOWN",
    ]


def _day_ahead_input(**updates: object) -> DayAheadExplanationInput:
    values: dict[str, object] = {
        "reason_codes": ["HIGH_PRICE_DISCHARGE"],
        "forecast_load_kw": 1200.0,
        "forecast_pv_kw": 300.0,
        "tariff_price_yuan_per_kwh": 1.264,
        "storage_power_kw": 500.0,
        "planned_soc_start_percent": 60.0,
        "planned_soc_end_percent": 55.0,
        "grid_import_kw": 400.0,
        "grid_export_kw": 0.0,
        "available_charge_kw": 2000.0,
        "available_discharge_kw": 2000.0,
    }
    values.update(updates)
    return DayAheadExplanationInput(**values)


def test_high_price_discharge_description_uses_backend_values() -> None:
    explanation = explain_day_ahead(_day_ahead_input())

    assert explanation.primary_reason.code == "HIGH_PRICE_DISCHARGE"
    assert explanation.primary_reason.description == (
        "当前电价 1.264 元/kWh，计划放电 500 kW，以减少高价购电。"
    )


def test_day_ahead_pv_curtailment_has_numeric_causal_evidence() -> None:
    explanation = explain_day_ahead(
        _day_ahead_input(
            reason_codes=["PV_CURTAILMENT"],
            forecast_load_kw=1200.0,
            forecast_pv_kw=2600.0,
            storage_power_kw=-700.0,
            grid_export_kw=500.0,
            pv_curtail_kw=200.0,
            export_limit_kw=500.0,
        )
    )

    reason = explanation.primary_reason
    assert reason.code == "PV_CURTAILMENT"
    assert reason.title == "光伏弃光"
    assert "预测光伏 2600 kW" in reason.description
    assert "预测负荷 1200 kW" in reason.description
    assert "储能计划吸收 700 kW" in reason.description
    assert "计划上网 500 kW" in reason.description
    assert "计划弃光 200 kW" in reason.description
    assert {item.label for item in reason.evidence} >= {
        "预测光伏",
        "预测负荷",
        "储能计划吸收",
        "计划上网",
        "计划弃光",
    }


@pytest.mark.parametrize(
    "code",
    [
        "LOW_PRICE_CHARGE",
        "HIGH_PRICE_DISCHARGE",
        "PV_SURPLUS_ABSORB",
        "EXPORT_LIMIT",
        "CAPACITY_LIMIT",
        "SOC_BOUND",
        "TERMINAL_SOC",
        "FAULT_DERATE",
        "DEMAND_CAPACITY_CONTROL",
        "DEMAND_RESPONSE",
        "PV_CURTAILMENT",
        "NO_ACTION_LOW_SPREAD",
    ],
)
def test_every_known_day_ahead_reason_has_a_dedicated_template(code: str) -> None:
    explanation = explain_day_ahead(_day_ahead_input(reason_codes=[code]))

    assert explanation.primary_reason.code == code
    assert explanation.primary_reason.title != "已记录的其他约束"
    assert explanation.primary_reason.evidence


def test_execution_explanation_marks_plan_following_as_the_baseline() -> None:
    explanation = explain_execution(
        ExecutionExplanationInput(
            reason_codes=["PLAN_FOLLOWED"],
            planned_kw=500.0,
            executed_kw=500.0,
            actual_load_kw=3351.0,
            actual_pv_kw=1725.0,
            actual_grid_import_kw=1126.0,
            actual_grid_export_kw=0.0,
            requested_storage_kw=500.0,
            physical_min_kw=-2000.0,
            physical_max_kw=2000.0,
            terminal_min_kw=-2000.0,
            terminal_max_kw=2000.0,
            plan_storage_deviation_kw=0.0,
            plan_grid_deviation_kw=0.0,
            actual_soc_start_percent=60.0,
            actual_soc_end_percent=56.0,
            execution_mode="NORMAL",
            status="ON_TRACK",
        )
    )

    assert explanation.baseline_layer.level == 4
    assert explanation.adjustment_trigger_layer is None
    assert explanation.final_limiting_layer is None
    assert explanation.actual_net_load_kw == pytest.approx(1626.0)
    assert "偏差由电网吸收" in explanation.primary_reason.description


def test_execution_explanation_distinguishes_trigger_and_final_limiting_layers() -> None:
    explanation = explain_execution(
        ExecutionExplanationInput(
            reason_codes=["GRID_IMPORT_CAP_CORRECTION"],
            planned_kw=500.0,
            executed_kw=1000.0,
            actual_load_kw=3351.0,
            actual_pv_kw=1725.0,
            actual_grid_import_kw=626.0,
            actual_grid_export_kw=0.0,
            requested_storage_kw=1200.0,
            physical_min_kw=-2000.0,
            physical_max_kw=1000.0,
            terminal_min_kw=-2000.0,
            terminal_max_kw=2000.0,
            plan_storage_deviation_kw=500.0,
            plan_grid_deviation_kw=-500.0,
            actual_soc_start_percent=60.0,
            actual_soc_end_percent=50.0,
            execution_mode="RECOVERY",
            status="ON_TRACK",
            business_target_deviation_kw=200.0,
        )
    )

    assert explanation.adjustment_trigger_layer is not None
    assert explanation.adjustment_trigger_layer.level == 2
    assert explanation.final_limiting_layer is not None
    assert explanation.final_limiting_layer.level == 1
    assert [layer.level for layer in explanation.active_layers] == [1, 2]


def test_physical_constraint_is_primary_over_plan_deviation() -> None:
    explanation = explain_execution(
        ExecutionExplanationInput(
            reason_codes=["DAY_AHEAD_PLAN_DEVIATION", "SOC_BOUND"],
            planned_kw=500.0,
            executed_kw=320.0,
            actual_load_kw=1200.0,
            actual_pv_kw=300.0,
            actual_grid_import_kw=580.0,
            actual_grid_export_kw=0.0,
            requested_storage_kw=500.0,
            physical_min_kw=-400.0,
            physical_max_kw=320.0,
            terminal_min_kw=-300.0,
            terminal_max_kw=400.0,
            plan_storage_deviation_kw=-180.0,
            plan_grid_deviation_kw=80.0,
            actual_soc_start_percent=10.8,
            actual_soc_end_percent=10.0,
            execution_mode="RECOVERY",
            status="ON_TRACK",
        )
    )

    assert explanation.primary_reason.code == "SOC_BOUND"
    assert [item.code for item in explanation.secondary_reasons] == ["DAY_AHEAD_PLAN_DEVIATION"]
