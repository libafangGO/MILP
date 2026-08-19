import { expect, test } from "vitest";
import {
  faultPanelTitle,
  faultStatLabels,
  fixedFaultStats,
  fixedPlantScoreDimensions,
  plantScoreDimensionLabels
} from "./App";
import { loadEnergyDayView } from "./api/client";
import {
  initialEnergyDaySelection,
  reduceEnergyDaySelection,
  shouldAutoRefreshEnergyDayView
} from "./hooks/useEnergyDayView";
import { dynamicTariffToAreaSeries } from "./isolarModel";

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
    { time: "00:00", price: 0.09 },
    { time: "00:15", price: 0.11 }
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
