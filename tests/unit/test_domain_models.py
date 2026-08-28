"""领域模型不变量测试。

重点覆盖 docs/06 §3.1 中要求 100% 覆盖的部分：符号约定、充放互斥、收益勾稽。
"""

from __future__ import annotations

from datetime import date, datetime, time

import pytest
from pydantic import ValidationError

from energy_core.timegrid import PARK_TIMEZONE, day_grid
from energy_domain import (
    BenefitResult,
    DispatchPoint,
    ForecastMetrics,
    ForecastRun,
    ForecastTarget,
    QualityCode,
    ReasonCode,
    RunStatus,
    StorageSpec,
    TariffLabel,
    TariffPeriod,
    TariffPlan,
)

DEMO_DAY = date(2026, 8, 5)
NOON = datetime(2026, 8, 5, 12, 0, tzinfo=PARK_TIMEZONE)


def make_storage(**overrides: object) -> StorageSpec:
    defaults: dict[str, object] = {
        "asset_id": "asset_storage_001",
        "capacity_kwh": 4000.0,
        "soc_min_percent": 10.0,
        "soc_max_percent": 90.0,
        "eta_charge": 0.95,
        "eta_discharge": 0.95,
        "max_charge_kw": 2000.0,
        "max_discharge_kw": 2000.0,
        "degradation_cost_per_kwh": 0.15,
    }
    return StorageSpec(**(defaults | overrides))  # type: ignore[arg-type]


class TestStorageSpec:
    def test_usable_energy(self) -> None:
        assert make_storage().usable_energy_kwh == pytest.approx(3200.0)

    def test_energy_soc_roundtrip(self) -> None:
        spec = make_storage()
        assert spec.energy_at(50.0) == pytest.approx(2000.0)
        assert spec.soc_at(2000.0) == pytest.approx(50.0)

    def test_rejects_inverted_soc_range(self) -> None:
        with pytest.raises(ValidationError, match="必须小于"):
            make_storage(soc_min_percent=90.0, soc_max_percent=10.0)

    def test_rejects_efficiency_above_one(self) -> None:
        with pytest.raises(ValidationError):
            make_storage(eta_charge=1.2)


class TestDispatchPoint:
    def _point(self, **overrides: object) -> DispatchPoint:
        defaults: dict[str, object] = {
            "plan_id": "plan_001",
            "asset_id": "asset_storage_001",
            "ts": NOON,
            "charge_kw": 0.0,
            "discharge_kw": 600.0,
            "planned_soc_percent": 62.0,
            "grid_import_kw": 3200.0,
            "grid_export_kw": 0.0,
            "reason_codes": [ReasonCode.HIGH_PRICE_DISCHARGE],
        }
        return DispatchPoint(**(defaults | overrides))  # type: ignore[arg-type]

    def test_storage_power_sign_discharge_positive(self) -> None:
        assert self._point().storage_power_kw == pytest.approx(600.0)

    def test_storage_power_sign_charge_negative(self) -> None:
        point = self._point(
            charge_kw=800.0,
            discharge_kw=0.0,
            reason_codes=[ReasonCode.LOW_PRICE_CHARGE],
        )
        assert point.storage_power_kw == pytest.approx(-800.0)

    def test_rejects_simultaneous_charge_and_discharge(self) -> None:
        with pytest.raises(ValidationError, match="违反充放互斥"):
            self._point(charge_kw=100.0, discharge_kw=100.0)

    def test_rejects_simultaneous_import_and_export(self) -> None:
        with pytest.raises(ValidationError, match="同时购电与上网"):
            self._point(grid_import_kw=100.0, grid_export_kw=100.0)

    def test_requires_at_least_one_reason_code(self) -> None:
        with pytest.raises(ValidationError):
            self._point(reason_codes=[])

    def test_rejects_naive_timestamp(self) -> None:
        with pytest.raises(ValidationError, match="必须带时区"):
            self._point(ts=datetime(2026, 8, 5, 12, 0))

    def test_rejects_soc_out_of_range(self) -> None:
        with pytest.raises(ValidationError):
            self._point(planned_soc_percent=120.0)


class TestTariffPlan:
    def test_full_day_coverage_required(self) -> None:
        with pytest.raises(ValidationError, match="未覆盖"):
            TariffPlan(
                id="t1",
                park_id="park_demo_001",
                name="残缺方案",
                export_price_yuan_per_kwh=0.38,
                periods=[
                    TariffPeriod(
                        plan_id="t1",
                        label=TariffLabel.FLAT,
                        start_time=time(8, 0),
                        end_time=time(18, 0),
                        price_yuan_per_kwh=0.68,
                    )
                ],
            )

    def test_period_wrapping_midnight(self) -> None:
        period = TariffPeriod(
            plan_id="t1",
            label=TariffLabel.VALLEY,
            start_time=time(23, 0),
            end_time=time(7, 0),
            price_yuan_per_kwh=0.32,
        )
        assert period.covers(time(23, 30))
        assert period.covers(time(3, 0))
        assert not period.covers(time(12, 0))


class TestBenefitResult:
    def _benefit(self, **overrides: object) -> BenefitResult:
        defaults: dict[str, object] = {
            "id": "benefit_001",
            "park_id": "park_demo_001",
            "period_start": DEMO_DAY,
            "baseline_cost_yuan": 28600.0,
            "optimized_cost_yuan": 26320.0,
            "energy_cost_yuan": 26520.0,
            "export_revenue_yuan": 200.0,
            "degradation_cost_yuan": 420.0,
            "gross_benefit_yuan": 2280.0,
            "net_benefit_yuan": 1860.0,
            "throughput_kwh": 6800.0,
            "equivalent_cycles": 1.06,
        }
        return BenefitResult(**(defaults | overrides))  # type: ignore[arg-type]

    def test_valid_reconciliation(self) -> None:
        result = self._benefit()
        assert result.net_benefit_yuan == pytest.approx(1860.0)

    def test_rejects_broken_gross_benefit(self) -> None:
        with pytest.raises(ValidationError, match="毛收益不勾稽"):
            self._benefit(gross_benefit_yuan=9999.0)

    def test_rejects_broken_net_benefit(self) -> None:
        with pytest.raises(ValidationError, match="净收益不勾稽"):
            self._benefit(net_benefit_yuan=2280.0)

    def test_rejects_broken_optimized_cost(self) -> None:
        with pytest.raises(ValidationError, match="优化后成本不勾稽"):
            self._benefit(energy_cost_yuan=30000.0)

    def test_accepts_dr_execution_cost_in_optimized_cost(self) -> None:
        result = self._benefit(
            optimized_cost_yuan=26420.0,
            dr_execution_cost_yuan=100.0,
            gross_benefit_yuan=2180.0,
            net_benefit_yuan=1760.0,
        )
        assert result.dr_execution_cost_yuan == pytest.approx(100.0)

    def test_accepts_start_cost_in_net_benefit(self) -> None:
        result = self._benefit(
            charge_start_count=2,
            discharge_start_count=1,
            charge_start_cost_yuan=6.0,
            discharge_start_cost_yuan=5.0,
            storage_start_cost_yuan=11.0,
            net_benefit_yuan=1849.0,
        )

        assert result.storage_start_cost_yuan == pytest.approx(11.0)

    def test_rejects_start_cost_that_does_not_match_directional_breakdown(self) -> None:
        with pytest.raises(ValidationError, match="启动成本不勾稽"):
            self._benefit(
                charge_start_cost_yuan=6.0,
                discharge_start_cost_yuan=5.0,
                storage_start_cost_yuan=10.0,
                net_benefit_yuan=1850.0,
            )


class TestForecastRun:
    def _run(self, wape: float, baseline_wape: float) -> ForecastRun:
        return ForecastRun(
            id="fc_load_001",
            park_id="park_demo_001",
            target=ForecastTarget.LOAD,
            issue_time=NOON,
            horizon_start=day_grid(DEMO_DAY)[0],
            horizon_end=day_grid(DEMO_DAY)[-1],
            model_name="lightgbm",
            model_version="v1",
            baseline_model="similar_day",
            status=RunStatus.SUCCEEDED,
            metrics=ForecastMetrics(wape=wape),
            metrics_baseline=ForecastMetrics(wape=baseline_wape),
            created_at=NOON,
        )

    def test_beats_baseline_threshold(self) -> None:
        assert self._run(wape=0.08, baseline_wape=0.10).beats_baseline() is True

    def test_marginal_improvement_is_not_enough(self) -> None:
        assert self._run(wape=0.095, baseline_wape=0.10).beats_baseline() is False

    def test_missing_metrics_is_not_production_ready(self) -> None:
        run = self._run(wape=0.08, baseline_wape=0.10)
        run.metrics_baseline = ForecastMetrics()
        assert run.beats_baseline() is False


def test_quality_code_acceptance() -> None:
    assert QualityCode.GOOD.is_algorithm_acceptable
    assert QualityCode.ESTIMATED.is_algorithm_acceptable
    assert not QualityCode.MISSING.is_algorithm_acceptable
    assert not QualityCode.STALE.is_algorithm_acceptable
