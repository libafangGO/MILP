import assert from "node:assert/strict";

import type { DispatchPlanDetail, DispatchPoint } from "../../apps/web/src/api/client";
import {
  canPublishPlan,
  checkPlanCompleteness,
  describeAction,
  describePlanStatus,
  selectCurrentPoint,
} from "../../apps/web/src/dispatch/viewModel";

function point(index: number, overrides: Partial<DispatchPoint> = {}): DispatchPoint {
  const hour = Math.floor(index / 4)
    .toString()
    .padStart(2, "0");
  const minute = ((index % 4) * 15).toString().padStart(2, "0");
  return {
    time: `2026-08-05T${hour}:${minute}:00+08:00`,
    charge_kw: 0,
    discharge_kw: 0,
    storage_power_kw: 0,
    planned_soc_percent: 50,
    grid_import_kw: 1000,
    grid_export_kw: 0,
    reason_codes: ["NO_ACTION_LOW_SPREAD"],
    marginal_benefit_yuan: 0,
    ...overrides,
  };
}

function plan(points: DispatchPoint[]): DispatchPlanDetail {
  return {
    run_id: "opt_001",
    snapshot_id: "snap_001",
    plan_id: "plan_001",
    park_id: "park_demo_001",
    plan_date: "2026-08-05",
    version: 1,
    status: "OPTIMAL",
    plan_status: "DRAFT",
    solver: "HiGHS",
    gap: 0,
    solve_seconds: 0.8,
    summary: {
      baseline_cost_yuan: 1000,
      optimized_cost_yuan: 900,
      energy_cost_yuan: 900,
      export_revenue_yuan: 0,
      gross_benefit_yuan: 100,
      degradation_cost_yuan: 10,
      net_benefit_yuan: 90,
      throughput_kwh: 100,
      equivalent_cycles: 0.025,
    },
    points,
  };
}

assert.equal(describeAction(point(0, { storage_power_kw: -120 })).label, "充电");
assert.equal(describeAction(point(0, { storage_power_kw: 250 })).label, "放电");
assert.equal(describeAction(point(0, { storage_power_kw: 0 })).label, "待机");

assert.deepEqual(describePlanStatus("PUBLISHED_SIMULATION"), {
  label: "已发布至仿真",
  tone: "ok",
});
assert.deepEqual(describePlanStatus("SUPERSEDED"), { label: "已被新版本替代", tone: "muted" });
assert.equal(canPublishPlan("DRAFT"), true);
assert.equal(canPublishPlan("PUBLISHED_SIMULATION"), false);

const fullPlan = plan(Array.from({ length: 96 }, (_, index) => point(index)));
assert.equal(selectCurrentPoint(fullPlan, "2026-08-05T06:07:00+08:00").time, "2026-08-05T06:15:00+08:00");
assert.deepEqual(checkPlanCompleteness(fullPlan), {
  ok: true,
  message: "96 点完整连续",
});

const shortPlan = plan(Array.from({ length: 95 }, (_, index) => point(index)));
assert.deepEqual(checkPlanCompleteness(shortPlan), {
  ok: false,
  message: "计划点数为 95，不是阶段一要求的 96 点",
});

const duplicatedPlan = plan(Array.from({ length: 96 }, (_, index) => point(index === 20 ? 19 : index)));
assert.deepEqual(checkPlanCompleteness(duplicatedPlan), {
  ok: false,
  message: "计划时标不连续：第 21 点不是 2026-08-05T05:00:00+08:00",
});
