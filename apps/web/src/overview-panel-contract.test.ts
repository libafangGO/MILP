import { expect, test } from "vitest";
import {
  faultPanelTitle,
  faultStatLabels,
  fixedFaultStats,
  fixedPlantScoreDimensions,
  plantScoreDimensionLabels
} from "./App";
import { loadEnergyDayView, statisticsAnchors } from "./api/client";
import {
  initialEnergyDaySelection,
  reduceEnergyDaySelection,
  shouldAutoRefreshEnergyDayView
} from "./hooks/useEnergyDayView";
import { DASHBOARD_REFRESH_INTERVAL_MS } from "./hooks/useDashboard";
import { dynamicTariffToAreaSeries, integerTooltipValue, timeLabelOf } from "./isolarModel";
import { makeDispatchRealtimeChartOption, makeLoadPvChartOption, makePowerChartOption, LOAD_PV_CHART_LEGEND, POWER_CHART_LEGEND } from "./powerChart";
import { energyAxisUnits, makeEnergyOption, makeGridPowerChartOption } from "./App";

test("overview score panel uses requested dimensions", () => {
  expect([...plantScoreDimensionLabels]).toEqual([
    "使用行为得分",
    "电池寿命",
    "一致性分数",
    "数据质量",
    "软硬件故障"
  ]);
});

test("overview device status panel uses daily fault statistic categories", () => {
  expect([...faultStatLabels]).toEqual(["逆变器", "储能系统", "其他"]);
  expect(faultPanelTitle).toBe("当日故障统计");
});

test("overview score and fault panels use fixed simulated values", () => {
  expect(fixedPlantScoreDimensions.map((item) => item.value)).toEqual([91, 88, 94, 96, 92]);
  expect(fixedFaultStats.map((item) => [item.label, item.value])).toEqual([
    ["逆变器", 0],
    ["储能系统", 0],
    ["其他", 1]
  ]);
});

test("dynamic tariff chart series uses backend price points directly", () => {
  const series = dynamicTariffToAreaSeries({
    park_id: "park_demo_001",
    day: "2026-08-15",
    interval_minutes: 15,
    source: "CITYLEARN:baeda_3dem:pricing",
    unit: "元/kWh",
    points: [
      { ts: "2026-08-15T00:00:00+01:00", price_yuan_per_kwh: 0.09 },
      { ts: "2026-08-15T00:15:00+01:00", price_yuan_per_kwh: 0.11 }
    ]
  });

  expect(series).toEqual([
    { time: "01:00", price: 0.09 },
    { time: "01:15", price: 0.11 }
  ]);
});

test("energy day view keeps a manually selected slot during a refresh", () => {
  const state = reduceEnergyDaySelection(
    initialEnergyDaySelection("2026-08-19"),
    { type: "select-slot", slot: "12:00" }
  );
  const refreshed = reduceEnergyDaySelection(state, { type: "refresh-default", slot: "05:00" });

  expect(refreshed.selectedSlotStart).toBe("12:00");
  expect(refreshed.hasManualSelection).toBe(true);
});

test("energy day view resets selection when the day changes", () => {
  const state = reduceEnergyDaySelection(
    { day: "2026-08-19", selectedSlotStart: "12:00", hasManualSelection: true },
    { type: "select-day", day: "2026-08-20" }
  );

  expect(state).toEqual({ day: "2026-08-20", selectedSlotStart: null, hasManualSelection: false });
});

test("energy day view auto refreshes only today's non-manual selection", () => {
  expect(shouldAutoRefreshEnergyDayView({ day: "2026-08-19", selectedSlotStart: null, hasManualSelection: false }, "2026-08-19")).toBe(true);
  expect(shouldAutoRefreshEnergyDayView({ day: "2026-08-18", selectedSlotStart: null, hasManualSelection: false }, "2026-08-19")).toBe(false);
  expect(shouldAutoRefreshEnergyDayView({ day: "2026-08-19", selectedSlotStart: "12:00", hasManualSelection: true }, "2026-08-19")).toBe(false);
});

test("energy day view API client includes selected slot only when present", async () => {
  const calls: string[] = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    calls.push(String(input));
    return new Response(JSON.stringify({
      request_id: "req_test",
      data: {
        park_id: "park_demo_001",
        day: "2026-08-19",
        today: "2026-08-19",
        day_status: "TODAY",
        interval_minutes: 15,
        selected_slot_start: "2026-08-19T12:00:00+02:00",
        as_of: "2026-08-19T12:15:00+02:00",
        selection_source: "FORECAST_PLAN",
        timeline: [],
        snapshot: null,
        availability: { available: false, reason: "测试" }
      },
      error: null
    }), { status: 200, headers: { "content-type": "application/json" } });
  }) as typeof fetch;

  try {
    await loadEnergyDayView("park_demo_001", "2026-08-19", "12:00");
    await loadEnergyDayView("park_demo_001", "2026-08-19", null);
  } finally {
    globalThis.fetch = originalFetch;
  }

  expect(calls).toEqual([
    "/api/v1/parks/park_demo_001/energy-day-view?day=2026-08-19&slot=12%3A00",
    "/api/v1/parks/park_demo_001/energy-day-view?day=2026-08-19"
  ]);
});

test("time labels use Germany local display time", () => {
  expect(timeLabelOf("2026-08-19T03:15:00+01:00")).toBe("04:15");
  expect(timeLabelOf("2026-08-19T04:15:00+02:00")).toBe("04:15");
});

test("overview side columns use balanced widths", async () => {
  // @ts-expect-error Node built-in is available in Vitest, but app tsconfig stays browser-focused.
  const { readFileSync } = await import("node:fs");
  const stylesCss = readFileSync("src/styles.css", "utf8");

  expect(stylesCss).toContain(
    "grid-template-columns: clamp(300px, 22.5vw, 360px) minmax(0, 1fr) clamp(300px, 22.5vw, 360px);"
  );
  expect(stylesCss).toContain(
    "grid-template-columns: clamp(280px, 30vw, 340px) minmax(0, 1fr) clamp(280px, 30vw, 340px);"
  );
});

test("dashboard realtime data refreshes every 5 seconds", () => {
  expect(DASHBOARD_REFRESH_INTERVAL_MS).toBe(5_000);
});

test("overview power chart matches the energy collaboration chart", async () => {
  // @ts-expect-error Node built-in is available in Vitest, but app tsconfig stays browser-focused.
  const { readFileSync } = await import("node:fs");
  const chartSource = readFileSync("src/powerChart.ts", "utf8");

  expect(chartSource).toContain('type: "scroll"');
  expect(chartSource).toContain("data: [...POWER_CHART_LEGEND]");
  expect(chartSource).toContain('lineSeries("光伏 实测"');
  expect(chartSource).toContain('areaStyle: name.startsWith("光伏")');
  expect(chartSource).toContain('name: "储能功率"');
});

test("shared power chart exposes every visual power series in its legend", () => {
  const option = makePowerChartOption([
    {
      ts: "2026-08-21T00:00:00+02:00",
      load_kw: 100,
      pv_kw: 0,
      grid_import_kw: 100,
      grid_export_kw: 0,
      storage_power_kw: 0,
      soc_percent: 50,
      source: "ACTUAL_EXECUTION"
    }
  ]);

  expect(option.legend.data).toEqual([...POWER_CHART_LEGEND]);
});

test("load and pv chart is split from the plant score panel", () => {
  const option = makeLoadPvChartOption([
    {
      ts: "2026-08-21T00:00:00+02:00",
      load_kw: 100,
      pv_kw: 20,
      grid_import_kw: 80,
      grid_export_kw: 0,
      storage_power_kw: 0,
      soc_percent: 50,
      source: "ACTUAL_EXECUTION"
    }
  ]);

  expect(option.legend.data).toEqual([...LOAD_PV_CHART_LEGEND]);
  expect(option.series).toHaveLength(4);
  expect(option.series.map((series) => series.name)).toEqual([...LOAD_PV_CHART_LEGEND]);
});

test("overview power chart uses the current-day actual and plan timeline", async () => {
  // @ts-expect-error Node built-in is available in Vitest, but app tsconfig stays browser-focused.
  const { readFileSync } = await import("node:fs");
  const appSource = readFileSync("src/App.tsx", "utf8");

  expect(appSource).toContain('<span className="chart-unit grid-power-unit">kW</span>');
  expect(appSource).toContain("data.energyDay?.timeline");
  expect(appSource).toContain("makeDispatchRealtimeChartOption");
  expect(appSource).toContain("<h2>调度计划</h2>");
  expect(appSource).not.toContain("realtimePowerResolutionLabel");

  // @ts-expect-error Node built-in is available in Vitest, but app tsconfig stays browser-focused.
  const { readFileSync: readClientSource } = await import("node:fs");
  const clientSource = readClientSource("src/api/client.ts", "utf8");
  expect(clientSource).toContain("loadStrategyDayView(park.id, clock.now.slice(0, 10))");
});

test("overview dispatch chart splits storage power and SOC at the current time", () => {
  const point = (value: number | null, index = 0) => ({
    ts: index === 0 ? "2026-08-21T00:00:00+02:00" : "2026-08-21T00:15:00+02:00",
    value
  });
  const view = {
    park_id: "park_demo_001",
    day: "2026-08-21",
    today: "2026-08-21",
    day_status: "TODAY",
    cutoff_index: 1,
    plan_id: "plan_test",
    plan_version: 1,
    snapshot_id: "snapshot_test",
    load: { actual: [point(100), point(101, 1)], forecast: [point(105), point(106, 1)] },
    pv: { actual: [point(20), point(21, 1)], forecast: [point(18), point(19, 1)] },
    tariff: { price: [point(0.5), point(0.6, 1)] },
    storage: {
      power_actual: [point(12), point(null, 1)],
      power_plan: [point(10), point(11, 1)],
      soc_actual: [point(50), point(null, 1)],
      soc_plan: [point(52), point(53, 1)],
      execution: []
    },
    grid: {
      power_actual: [point(88), point(null, 1)],
      import_actual: [point(88), point(null, 1)],
      import_plan: [point(90), point(91, 1)],
      export_actual: [point(0), point(null, 1)],
      export_plan: [point(0), point(0, 1)]
    }
  } as Parameters<typeof makeDispatchRealtimeChartOption>[0];

  const option = makeDispatchRealtimeChartOption(view);
  expect(option.series.map((series) => series.name)).toEqual([
    "执行功率",
    "剩余计划功率",
    "执行SOC",
    "剩余计划SOC"
  ]);
  expect(option.series[0].data).toEqual([12, null]);
  expect(option.series[1].data).toEqual([null, 11]);
  expect(option.series[2].yAxisIndex).toBe(1);
  expect(option.series[2].data).toEqual([50, null]);
  expect(option.series[3].yAxisIndex).toBe(1);
  expect(option.series[3].data).toEqual([null, 53]);
  expect(option.yAxis).toHaveLength(2);
});

test("load and pv chart centers its legend and shifts kW left", () => {
  const option = makeLoadPvChartOption([
    {
      ts: "2026-08-24T00:00:00+02:00",
      load_kw: 100,
      pv_kw: 20,
      grid_import_kw: 80,
      grid_export_kw: 0,
      storage_power_kw: 0,
      soc_percent: 50,
      source: "ACTUAL_EXECUTION"
    }
  ]);

  expect(option.legend.left).toBe("center");
  expect("right" in option.legend).toBe(false);
  expect(option.yAxis.name).toBe("kW");
  expect(option.yAxis.nameGap).toBe(35);
});

test("realtime chart tooltips display integer values", () => {
  expect(integerTooltipValue(1234.56)).toBe("1,235");
  expect(integerTooltipValue(-42.4)).toBe("-42");
  expect(integerTooltipValue(null)).toBe("—");
});

test("overview grid power chart only displays grid import", () => {
  const option = makeGridPowerChartOption([
    {
      ts: "2026-08-21T00:00:00+02:00",
      load_kw: 100,
      pv_kw: 0,
      grid_import_kw: 100,
      grid_export_kw: 2,
      storage_power_kw: 0,
      soc_percent: 50,
      source: "ACTUAL_EXECUTION"
    }
  ]);

  expect(option.series).toHaveLength(1);
  expect(option.series[0].name).toBe("购电功率");
});

test("overview energy statistics uses period x-axis and dual energy units", () => {
  const option = makeEnergyOption([{
    park_id: "park_demo_001",
    period: "month",
    period_start: "2026-08-01T00:00:00+02:00",
    period_end: "2026-09-01T00:00:00+02:00",
    as_of: "2026-08-21T08:47:16+02:00",
    source: "TELEMETRY_AGGREGATION",
    energy: {
      load_kwh: 950284,
      pv_generation_kwh: 250000,
      grid_import_kwh: 700568,
      grid_export_kwh: 1200,
      storage_charge_kwh: 10000,
      storage_discharge_kwh: 9000
    }
  }], "月");

  expect(option.xAxis.data).toEqual(["2026-08"]);
  expect(option.yAxis[0].name).toBe("");
  expect(option.yAxis[1].name).toBe("");
  expect(energyAxisUnits).toEqual({ left: "MWh", right: "kWh" });
  expect(option.series.map((series) => series.name)).toEqual(["购电量", "上网电量"]);
  expect(option.series[0].yAxisIndex).toBe(0);
  expect(option.series[1].yAxisIndex).toBe(1);
  expect(option.series[0].data[0].value).toBeCloseTo(700.568);
  expect(option.series[1].data[0].value).toBe(1200);
});

test("energy statistics anchors cover the requested recent windows", () => {
  expect(statisticsAnchors("day", "2026-08-21", 15)).toEqual([
    "2026-08-07",
    "2026-08-08",
    "2026-08-09",
    "2026-08-10",
    "2026-08-11",
    "2026-08-12",
    "2026-08-13",
    "2026-08-14",
    "2026-08-15",
    "2026-08-16",
    "2026-08-17",
    "2026-08-18",
    "2026-08-19",
    "2026-08-20",
    "2026-08-21"
  ]);
  expect(statisticsAnchors("month", "2026-08-21", 3)).toEqual([
    "2026-06-01",
    "2026-07-01",
    "2026-08-01"
  ]);
  expect(statisticsAnchors("quarter", "2026-08-21", 4)).toEqual([
    "2025-10-01",
    "2026-01-01",
    "2026-04-01",
    "2026-07-01"
  ]);
});
