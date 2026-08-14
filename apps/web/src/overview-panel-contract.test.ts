import { expect, test } from "vitest";
import {
  faultPanelTitle,
  faultStatLabels,
  fixedFaultStats,
  fixedPlantScoreDimensions,
  plantScoreDimensionLabels
} from "./App";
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
