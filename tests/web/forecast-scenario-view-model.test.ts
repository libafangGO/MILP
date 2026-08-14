import assert from "node:assert/strict";

import type {
  DayAheadWorkflowResult,
  ForecastPoint,
  ForecastRun,
  ForecastRunDetail,
  TariffPlan,
} from "../../apps/web/src/api/client";
import {
  checkForecastCompleteness,
  describeForecastTarget,
  describeRunStatus,
  describeScenarioKind,
  selectLatestForecastPair,
  summarizeTariffPlan,
  summarizeWorkflowRun,
} from "../../apps/web/src/forecast/viewModel";

function forecastPoint(index: number): ForecastPoint {
  const hour = Math.floor(index / 4)
    .toString()
    .padStart(2, "0");
  const minute = ((index % 4) * 15).toString().padStart(2, "0");
  return {
    ts: `2026-08-05T${hour}:${minute}:00+08:00`,
    p50: 1000 + index,
    p10: null,
    p90: null,
    confidence: "HIGH",
    confidence_score: 0.95,
  };
}

function run(): ForecastRun {
  return {
    id: "fc_load_20260805_001",
    park_id: "park_demo_001",
    target: "LOAD",
    issue_time: "2026-08-05T00:00:00+08:00",
    horizon_start: "2026-08-05T00:00:00+08:00",
    horizon_end: "2026-08-06T00:00:00+08:00",
    interval_minutes: 15,
    model_name: "same_time_average",
    model_version: "baseline-v1",
    baseline_model: "same_time_average",
    status: "SUCCEEDED",
    metrics: { mae: 1.2, rmse: 2.4, wape: 0.03 },
    metrics_baseline: { mae: 1.2, rmse: 2.4, wape: 0.03 },
    created_at: "2026-08-05T00:00:00+08:00",
  };
}

function detail(points: ForecastPoint[]): ForecastRunDetail {
  return { run: run(), points };
}

assert.equal(describeForecastTarget("LOAD"), "负荷预测");
assert.equal(describeForecastTarget("PV"), "光伏预测");
assert.equal(describeForecastTarget("PRICE"), "电价预测");

assert.deepEqual(describeRunStatus("SUCCEEDED"), { label: "成功", tone: "ok" });
assert.deepEqual(describeRunStatus("FAILED"), { label: "失败", tone: "warn" });
assert.deepEqual(describeRunStatus("QUEUED"), { label: "QUEUED", tone: "muted" });

assert.deepEqual(checkForecastCompleteness(detail(Array.from({ length: 96 }, (_, index) => forecastPoint(index)))), {
  ok: true,
  message: "96 点预测完整",
});
assert.deepEqual(checkForecastCompleteness(detail(Array.from({ length: 95 }, (_, index) => forecastPoint(index)))), {
  ok: false,
  message: "预测点数为 95，不是阶段一要求的 96 点",
});

const latestPair = selectLatestForecastPair([
  { ...run(), id: "fc_load_old", target: "LOAD", created_at: "2026-08-05T00:00:00+08:00" },
  { ...run(), id: "fc_pv_latest", target: "PV", created_at: "2026-08-05T00:03:00+08:00" },
  { ...run(), id: "fc_load_latest", target: "LOAD", created_at: "2026-08-05T00:04:00+08:00" },
]);
assert.deepEqual(latestPair, { loadRunId: "fc_load_latest", pvRunId: "fc_pv_latest" });

assert.equal(describeScenarioKind(true), "内置场景");
assert.equal(describeScenarioKind(false), "自定义场景");

const result: DayAheadWorkflowResult = {
  park_id: "park_demo_001",
  plan_date: "2026-08-05",
  scenario_id: "scn_S01",
  scenario: {
    scenario_id: "scn_S01",
    start_date: "2026-07-22",
    days: 15,
    generated_points: 12960,
    accepted_points: 12960,
    fingerprint: "abc123",
  },
  load_forecast_run_id: "fc_load_20260805_001",
  pv_forecast_run_id: "fc_pv_20260805_001",
  optimization_run_id: "opt_001",
  plan_id: "plan_001",
  plan_status: "PUBLISHED_SIMULATION",
  point_count: 96,
  execution_point_count: 96,
  net_benefit_yuan: 123.45,
  run_days: 1,
  days: [],
};
assert.equal(
  summarizeWorkflowRun(result),
  "scn_S01 已生成日前闭环：负荷预测 fc_load_20260805_001，光伏预测 fc_pv_20260805_001，计划 plan_001，净收益 123.45 元",
);

const tariff: TariffPlan = {
  id: "tariff_demo_001",
  park_id: "park_demo_001",
  name: "演示峰谷电价",
  export_price_yuan_per_kwh: 0.42,
  is_demo: true,
  effective_from: "2026-01-01",
  effective_to: null,
  source: "DEMO",
  periods: [
    {
      plan_id: "tariff_demo_001",
      label: "VALLEY",
      start_time: "00:00:00",
      end_time: "08:00:00",
      price_yuan_per_kwh: 0.32,
      season: null,
    },
    {
      plan_id: "tariff_demo_001",
      label: "PEAK",
      start_time: "08:00:00",
      end_time: "12:00:00",
      price_yuan_per_kwh: 1.08,
      season: null,
    },
  ],
};
assert.equal(summarizeTariffPlan(tariff), "演示峰谷电价 · 演示电价 · 购电 0.32-1.08 元/kWh · 上网 0.42 元/kWh");
