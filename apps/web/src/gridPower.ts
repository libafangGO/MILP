import type { StrategyCurvePoint, StrategyDayStatus } from "./api/types";

export const gridPowerSeriesForDay = (
  dayStatus: StrategyDayStatus,
  actual: StrategyCurvePoint[],
  importPlan: StrategyCurvePoint[],
  exportPlan: StrategyCurvePoint[]
): { label: string; points: StrategyCurvePoint[] } => {
  if (dayStatus !== "FUTURE") {
    return { label: "实际电网功率（正购电/负上网）", points: actual };
  }

  return {
    label: "计划电网功率（正购电/负上网）",
    points: importPlan.map((importPoint, index) => {
      const exportPoint = exportPlan[index];
      return {
        ts: importPoint.ts,
        value: importPoint.value == null || exportPoint?.value == null
          ? null
          : importPoint.value - exportPoint.value
      };
    })
  };
};
