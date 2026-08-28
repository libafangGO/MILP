import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { StrategyPointExplanationPanel } from "./components/StrategyPointExplanationPanel";
import type { StrategyPointExplanation } from "./api/types";

const reason = {
  code: "HIGH_PRICE_DISCHARGE",
  title: "High price discharge",
  description: "Price 1.264 Yuan/kWh, planned discharge 500 kW.",
  priority: 70,
  evidence: [{ label: "price", value: 1.264, unit: "元/kWh" as const }]
};

const explanation: StrategyPointExplanation = {
  park_id: "park_demo_001",
  plan_id: "plan-1",
  plan_version: 2,
  snapshot_id: "snapshot-1",
  day: "2026-08-20",
  slot_start: "2026-08-20T06:15:00+02:00",
  slot_end: "2026-08-20T06:30:00+02:00",
  interval_index: 25,
  day_status: "HISTORY",
  selection_state: "EXECUTED",
  day_ahead: {
    available: true,
    action: "DISCHARGE",
    forecast_load_kw: 820.4,
    forecast_pv_kw: 120.2,
    tariff_price_yuan_per_kwh: 1.264,
    storage_power_kw: 500,
    planned_soc_start_percent: 62.4,
    planned_soc_end_percent: 55.1,
    grid_import_kw: 200.2,
    grid_export_kw: 0,
    pv_curtail_kw: 0,
    primary_reason: reason,
    secondary_reasons: []
  },
  execution: {
    available: false,
    availability_reason: "PLAN_FOLLOW_COMPATIBILITY",
    source: "PLAN_FOLLOW_COMPATIBILITY",
    action: null,
    actual_load_kw: null,
    actual_pv_kw: null,
    actual_net_load_kw: null,
    requested_storage_kw: null,
    executed_storage_kw: null,
    executed_soc_start_percent: null,
    executed_soc_end_percent: null,
    actual_grid_import_kw: null,
    actual_grid_export_kw: null,
    storage_deviation_kw: null,
    grid_deviation_kw: null,
    physical_min_kw: null,
    physical_max_kw: null,
    terminal_min_kw: null,
    terminal_max_kw: null,
    business_target_deviation_kw: null,
    baseline_layer: { level: 4, code: "DAY_AHEAD_STORAGE_PLAN_FOLLOWING", title: "日前储能计划跟随层" },
    adjustment_trigger_layer: null,
    final_limiting_layer: null,
    active_layers: [],
    execution_mode: null,
    status: null,
    primary_reason: null,
    secondary_reasons: []
  }
};

describe("strategy point explanation panel", () => {
  it("keeps a stable loading state", () => {
    const markup = renderToStaticMarkup(createElement(StrategyPointExplanationPanel, {
      explanation: null,
      loading: true,
      error: null,
      onRetry: vi.fn()
    }));

    expect(markup).toContain("strategy-point-explanation is-loading");
  });

  it("shows compatibility evidence as unavailable actual execution", () => {
    const markup = renderToStaticMarkup(createElement(StrategyPointExplanationPanel, {
      explanation,
      loading: false,
      error: null,
      onRetry: vi.fn()
    }));

    expect(markup).toContain("06:15-06:30");
    expect(markup).toContain("High price discharge");
    expect(markup).toContain("strategy-point-unavailable");
  });

  it("keeps normal execution concise and explains grid absorption", () => {
    const normalExplanation = {
      ...explanation,
      execution: {
        ...explanation.execution,
        available: true,
        availability_reason: null,
        source: "ACTUAL_EXECUTION_REPLAY",
        action: "DISCHARGE",
        actual_load_kw: 2237,
        actual_pv_kw: 388,
        actual_net_load_kw: 1849,
        requested_storage_kw: 1305,
        executed_storage_kw: 1305,
        storage_deviation_kw: 0,
        actual_grid_import_kw: 544,
        status: "ON_TRACK"
      }
    } as StrategyPointExplanation;

    const markup = renderToStaticMarkup(createElement(StrategyPointExplanationPanel, {
      explanation: normalExplanation,
      loading: false,
      error: null,
      onRetry: vi.fn()
    }));

    expect(markup).toContain("正常跟随");
    expect(markup).toContain("实测负荷和光伏偏差由电网吸收");
    expect(markup).toContain("查看约束详情");
  });

  it("shows day-ahead curtailment and the four-layer execution evidence", () => {
    const detailedExplanation = {
      ...explanation,
      day_ahead: {
        ...explanation.day_ahead,
        pv_curtail_kw: 120.6
      },
      execution: {
        ...explanation.execution,
        available: true,
        availability_reason: null,
        source: "ACTUAL_EXECUTION_REPLAY",
        action: "DISCHARGE",
        actual_load_kw: 3351,
        actual_pv_kw: 1725,
        actual_net_load_kw: 1626,
        requested_storage_kw: 2102,
        executed_storage_kw: 2102,
        storage_deviation_kw: 1602,
        physical_min_kw: -500,
        physical_max_kw: 2500,
        terminal_min_kw: -500,
        terminal_max_kw: 2500,
        business_target_deviation_kw: 0,
        baseline_layer: { level: 4, code: "DAY_AHEAD_STORAGE_PLAN_FOLLOWING", title: "日前储能计划跟随层" },
        adjustment_trigger_layer: { level: 2, code: "BUSINESS_COMMITMENT", title: "业务约束层" },
        final_limiting_layer: { level: 1, code: "PHYSICAL_SAFETY", title: "物理安全层" },
        active_layers: [
          { level: 1, code: "PHYSICAL_SAFETY", title: "物理安全层" },
          { level: 2, code: "BUSINESS_COMMITMENT", title: "业务约束层" }
        ]
      }
    } as StrategyPointExplanation;

    const markup = renderToStaticMarkup(createElement(StrategyPointExplanationPanel, {
      explanation: detailedExplanation,
      loading: false,
      error: null,
      onRetry: vi.fn()
    }));

    expect(markup).not.toContain("计划弃光");
    expect(markup).toContain("电价");
    expect(markup).toContain("1.264 元/kWh");
    expect(markup).toContain("第4层：日前储能计划跟随层");
    expect(markup).toContain("修正发起层：");
    expect(markup).toContain("第2层：业务约束层");
    expect(markup).toContain("最终限制层：");
    expect(markup).toContain("第1层：物理安全层");
    expect(markup).toContain("查看约束详情");
    expect(markup).toContain("实测净负荷");
    expect(markup).toContain("1626 kW");
    expect(markup).toContain("请求储能功率");
    expect(markup).toContain("2102 kW");
  });
});
