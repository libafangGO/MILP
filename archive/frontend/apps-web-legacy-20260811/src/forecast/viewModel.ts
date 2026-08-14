import type { DayAheadWorkflowResult, ForecastRun, ForecastRunDetail, TariffPlan } from "../api/client";
import type { Tone } from "../dispatch/viewModel";

export interface LabeledTone {
  label: string;
  tone: Tone;
}

export interface CompletenessResult {
  ok: boolean;
  message: string;
}

export function describeForecastTarget(target: string): string {
  const targets: Record<string, string> = {
    LOAD: "负荷预测",
    PV: "光伏预测",
    PRICE: "电价预测",
  };
  return targets[target] ?? target;
}

export function describeRunStatus(status: string): LabeledTone {
  const statuses: Record<string, LabeledTone> = {
    SUCCEEDED: { label: "成功", tone: "ok" },
    RUNNING: { label: "运行中", tone: "warn" },
    FAILED: { label: "失败", tone: "warn" },
  };
  return statuses[status] ?? { label: status, tone: "muted" };
}

export function checkForecastCompleteness(detail: ForecastRunDetail): CompletenessResult {
  if (detail.points.length !== 96) {
    return {
      ok: false,
      message: `预测点数为 ${detail.points.length}，不是阶段一要求的 96 点`,
    };
  }
  return { ok: true, message: "96 点预测完整" };
}

export function selectLatestForecastPair(runs: ForecastRun[]): {
  loadRunId: string | null;
  pvRunId: string | null;
} {
  const sorted = [...runs].sort((left, right) => right.created_at.localeCompare(left.created_at));
  return {
    loadRunId: sorted.find((run) => run.target === "LOAD")?.id ?? null,
    pvRunId: sorted.find((run) => run.target === "PV")?.id ?? null,
  };
}

export function describeScenarioKind(isBuiltin: boolean): string {
  return isBuiltin ? "内置场景" : "自定义场景";
}

export function summarizeWorkflowRun(result: DayAheadWorkflowResult): string {
  const scenarioId = result.scenario_id ?? result.scenario.scenario_id;
  return `${scenarioId} 已生成日前闭环：负荷预测 ${result.load_forecast_run_id}，光伏预测 ${result.pv_forecast_run_id}，计划 ${result.plan_id}，净收益 ${formatNumber(result.net_benefit_yuan)} 元`;
}

export function summarizeTariffPlan(plan: TariffPlan): string {
  const prices = plan.periods.map((period) => period.price_yuan_per_kwh);
  const minPrice = Math.min(...prices);
  const maxPrice = Math.max(...prices);
  const kind = plan.is_demo ? "演示电价" : "正式电价";
  return `${plan.name} · ${kind} · 购电 ${formatNumber(minPrice)}-${formatNumber(maxPrice)} 元/kWh · 上网 ${formatNumber(plan.export_price_yuan_per_kwh)} 元/kWh`;
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(value);
}
