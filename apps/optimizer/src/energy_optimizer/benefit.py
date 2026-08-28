"""阶段一无储能基线与优化收益核算。"""

from __future__ import annotations

from energy_core.timegrid import DELTA_T_HOURS
from energy_domain import BenefitResult, DispatchPlan, SnapshotContent


def calculate_dispatch_benefit(
    snapshot: SnapshotContent,
    plan: DispatchPlan,
    *,
    charge_start_count: int,
    discharge_start_count: int,
) -> BenefitResult:
    """按 docs/03 §2.7 与 §6.4 计算同口径日收益。"""
    baseline_energy_cost_yuan = 0.0
    baseline_export_revenue_yuan = 0.0
    optimized_energy_cost_yuan = 0.0
    optimized_export_revenue_yuan = 0.0
    dr_execution_cost_yuan = 0.0
    throughput_kwh = 0.0

    for index, point in enumerate(plan.points):
        load_kw = snapshot.forecast_load_kw[index]
        pv_kw = snapshot.forecast_pv_kw[index]
        price_yuan_per_kwh = snapshot.tariff_price_yuan_per_kwh[index]

        baseline_import_kw = max(load_kw - pv_kw, 0.0)
        baseline_export_kw = min(
            max(pv_kw - load_kw, 0.0),
            snapshot.grid_connection.export_limit_kw,
        )
        baseline_energy_cost_yuan += baseline_import_kw * price_yuan_per_kwh * DELTA_T_HOURS
        baseline_export_revenue_yuan += (
            baseline_export_kw * snapshot.export_price_yuan_per_kwh * DELTA_T_HOURS
        )

        optimized_energy_cost_yuan += point.grid_import_kw * price_yuan_per_kwh * DELTA_T_HOURS
        optimized_export_revenue_yuan += (
            point.grid_export_kw * snapshot.export_price_yuan_per_kwh * DELTA_T_HOURS
        )
        dr_execution_cost_yuan += (
            point.dr_kw
            * (snapshot.parameters.dr_execution_cost_yuan_per_kwh or 0.0)
            * DELTA_T_HOURS
        )
        throughput_kwh += (point.charge_kw + point.discharge_kw) * DELTA_T_HOURS

    baseline_cost_yuan = baseline_energy_cost_yuan - baseline_export_revenue_yuan
    optimized_cost_yuan = (
        optimized_energy_cost_yuan - optimized_export_revenue_yuan + dr_execution_cost_yuan
    )
    degradation_cost_yuan = throughput_kwh * snapshot.storage_spec.degradation_cost_per_kwh
    charge_start_cost_yuan = (
        charge_start_count * snapshot.parameters.effective_charge_start_cost_yuan_per_start
    )
    discharge_start_cost_yuan = (
        discharge_start_count * snapshot.parameters.effective_discharge_start_cost_yuan_per_start
    )
    storage_start_cost_yuan = charge_start_cost_yuan + discharge_start_cost_yuan
    gross_benefit_yuan = baseline_cost_yuan - optimized_cost_yuan
    net_benefit_yuan = gross_benefit_yuan - degradation_cost_yuan - storage_start_cost_yuan
    equivalent_cycles = (
        throughput_kwh / (2.0 * snapshot.storage_spec.capacity_kwh)
        if snapshot.storage_spec.capacity_kwh > 0
        else 0.0
    )

    return BenefitResult(
        id=f"benefit_{plan.id}",
        park_id=snapshot.park_id,
        period_start=snapshot.plan_date,
        baseline_cost_yuan=baseline_cost_yuan,
        optimized_cost_yuan=optimized_cost_yuan,
        energy_cost_yuan=optimized_energy_cost_yuan,
        export_revenue_yuan=optimized_export_revenue_yuan,
        dr_execution_cost_yuan=dr_execution_cost_yuan,
        degradation_cost_yuan=degradation_cost_yuan,
        charge_start_count=charge_start_count,
        discharge_start_count=discharge_start_count,
        charge_start_cost_yuan=charge_start_cost_yuan,
        discharge_start_cost_yuan=discharge_start_cost_yuan,
        storage_start_cost_yuan=storage_start_cost_yuan,
        gross_benefit_yuan=gross_benefit_yuan,
        net_benefit_yuan=net_benefit_yuan,
        throughput_kwh=throughput_kwh,
        equivalent_cycles=equivalent_cycles,
        calculation_note=(
            "阶段一口径：无储能基线，电量费 - 上网收益，"
            "净收益扣除储能吞吐衰减和启动成本。"
        ),
    )
