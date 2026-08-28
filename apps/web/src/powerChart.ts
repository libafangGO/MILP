import type { EnergyDayTimelinePoint, StrategyCurvePoint, StrategyDayView } from "./api/types";
import { chartColors, dayAxisTick, integerTooltipValue, strategyTimeLabelOf, timeLabelOf } from "./isolarModel";

const axisLabelStyle = { color: "#8b9099", fontSize: 10 };
const splitLineStyle = { lineStyle: { color: "rgba(255,255,255,.08)", type: "dashed" as const } };
const axisLineStyle = { lineStyle: { color: "rgba(255,255,255,.15)" } };

export const POWER_CHART_LEGEND = [
  "负荷 实测",
  "负荷 预测",
  "光伏 实测",
  "光伏 预测",
  "电网 实测",
  "电网 预测",
  "储能功率"
] as const;

export const LOAD_PV_CHART_LEGEND = [
  "负荷 实测",
  "负荷 预测",
  "光伏 实测",
  "光伏 预测"
] as const;

const selectedMarkLine = (selectedSlot: string | null | undefined) =>
  selectedSlot
    ? {
        symbol: "none",
        silent: true,
        label: { show: false },
        lineStyle: { color: "rgba(255,255,255,.35)", width: 1 },
        data: [{ xAxis: selectedSlot }]
      }
    : undefined;

const sourceSeries = (
  timeline: EnergyDayTimelinePoint[],
  key: "load_kw" | "pv_kw" | "grid_import_kw",
  source: EnergyDayTimelinePoint["source"]
): Array<number | null> =>
  timeline.map((point) => point.source === source ? point[key] : null);

const lineSeries = (
  name: string,
  data: Array<number | null>,
  color: string,
  dashed: boolean,
  selectedSlot?: string | null
) => ({
  name,
  type: "line",
  showSymbol: false,
  connectNulls: false,
  lineStyle: { width: dashed ? 1.4 : 1.8, color, type: dashed ? "dashed" : "solid" },
  areaStyle: name.startsWith("光伏") && !dashed ? { color: "rgba(165,107,232,.14)" } : undefined,
  markLine: selectedMarkLine(selectedSlot),
  data
});

export const makePowerChartOption = (
  timeline: EnergyDayTimelinePoint[],
  selectedSlot: string | null | undefined = null
) => ({
  backgroundColor: "transparent",
  color: [chartColors.load, chartColors.pv, chartColors.grid, chartColors.storage],
  tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
  legend: {
    type: "scroll",
    top: 0,
    left: 0,
    right: 0,
    itemWidth: 10,
    itemHeight: 3,
    itemGap: 10,
    textStyle: { color: "#a8adb8", fontSize: 9 },
    data: [...POWER_CHART_LEGEND]
  },
  grid: { top: 26, left: 44, right: 10, bottom: 24 },
  xAxis: {
    type: "category" as const,
    data: timeline.map((point) => timeLabelOf(point.ts)),
    axisLabel: { ...axisLabelStyle, interval: 15 },
    axisLine: axisLineStyle,
    splitLine: { show: false }
  },
  yAxis: { type: "value", name: "kW", nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
  series: [
    lineSeries("负荷 实测", sourceSeries(timeline, "load_kw", "ACTUAL_EXECUTION"), chartColors.load, false, selectedSlot),
    lineSeries("负荷 预测", sourceSeries(timeline, "load_kw", "FORECAST_PLAN"), chartColors.load, true),
    lineSeries("光伏 实测", sourceSeries(timeline, "pv_kw", "ACTUAL_EXECUTION"), chartColors.pv, false),
    lineSeries("光伏 预测", sourceSeries(timeline, "pv_kw", "FORECAST_PLAN"), chartColors.pv, true),
    lineSeries("电网 实测", sourceSeries(timeline, "grid_import_kw", "ACTUAL_EXECUTION"), chartColors.grid, false),
    lineSeries("电网 预测", sourceSeries(timeline, "grid_import_kw", "FORECAST_PLAN"), chartColors.grid, true),
    {
      name: "储能功率",
      type: "bar",
      barWidth: 5,
      itemStyle: { color: chartColors.storage },
      data: timeline.map((point) => point.storage_power_kw)
    }
  ]
});

export const makeLoadPvChartOption = (timeline: EnergyDayTimelinePoint[]) => ({
  backgroundColor: "transparent",
  color: [chartColors.load, chartColors.pv],
  tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
  legend: {
    type: "scroll",
    top: 0,
    left: "center",
    itemWidth: 10,
    itemHeight: 3,
    itemGap: 10,
    textStyle: { color: "#a8adb8", fontSize: 9 },
    data: [...LOAD_PV_CHART_LEGEND]
  },
  grid: { top: 26, left: 44, right: 10, bottom: 24 },
  xAxis: {
    type: "category" as const,
    data: timeline.map((point) => timeLabelOf(point.ts)),
    axisLabel: { ...axisLabelStyle, interval: 15 },
    axisLine: axisLineStyle,
    splitLine: { show: false }
  },
  yAxis: {
    type: "value",
    name: "kW",
    nameGap: 35,
    nameTextStyle: axisLabelStyle,
    axisLabel: axisLabelStyle,
    splitLine: splitLineStyle
  },
  series: [
    lineSeries("负荷 实测", sourceSeries(timeline, "load_kw", "ACTUAL_EXECUTION"), chartColors.load, false),
    lineSeries("负荷 预测", sourceSeries(timeline, "load_kw", "FORECAST_PLAN"), chartColors.load, true),
    lineSeries("光伏 实测", sourceSeries(timeline, "pv_kw", "ACTUAL_EXECUTION"), chartColors.pv, false),
    lineSeries("光伏 预测", sourceSeries(timeline, "pv_kw", "FORECAST_PLAN"), chartColors.pv, true)
  ]
});

const strategySegmentValues = (
  points: StrategyCurvePoint[],
  include: (index: number) => boolean
) => points.map((point, index) => include(index) ? point.value : null);

const strategyXAxis = (points: StrategyCurvePoint[]) => ({
  type: "category" as const,
  data: points.map((point) => strategyTimeLabelOf(point.ts)),
  axisLabel: {
    ...axisLabelStyle,
    interval: (index: number) => index % 16 === 0 || index === points.length - 1,
    formatter: (_value: string, index: number) => dayAxisTick(index, points.length)
  },
  axisLine: axisLineStyle,
  splitLine: { show: false }
});

export const makeDispatchRealtimeChartOption = (view: StrategyDayView) => {
  const actualEndIndex = Math.max(0, Math.min(view.cutoff_index, view.storage.power_plan.length));
  const includeActual = view.day_status !== "FUTURE" && actualEndIndex > 0;
  const includePlan = view.day_status !== "HISTORY" && actualEndIndex < view.storage.power_plan.length;
  const actualPoint = (index: number) => includeActual && index < actualEndIndex;
  const planPoint = (index: number) => includePlan && index >= actualEndIndex;
  const series: Array<Record<string, unknown>> = [];

  if (includeActual) {
    series.push({
      name: "执行功率",
      type: "line",
      step: "end",
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1.8, color: chartColors.storage },
      data: strategySegmentValues(view.storage.power_actual, actualPoint)
    });
  }

  if (includePlan) {
    series.push({
      name: view.day_status === "TODAY" ? "剩余计划功率" : "计划储能功率",
      type: "line",
      step: "end",
      showSymbol: false,
      lineStyle: { width: 1.4, type: "dashed", color: "rgba(32,209,111,.62)" },
      data: strategySegmentValues(view.storage.power_plan, planPoint)
    });
  }

  if (includeActual) {
    series.push({
      name: "执行SOC",
      type: "line",
      yAxisIndex: 1,
      smooth: true,
      showSymbol: true,
      symbol: "circle",
      symbolSize: 3,
      connectNulls: false,
      lineStyle: { width: 1.9, color: chartColors.grid },
      areaStyle: { color: "rgba(74,131,255,.12)" },
      data: strategySegmentValues(view.storage.soc_actual, actualPoint)
    });
  }

  if (includePlan) {
    series.push({
      name: view.day_status === "TODAY" ? "剩余计划SOC" : "计划SOC",
      type: "line",
      yAxisIndex: 1,
      smooth: true,
      showSymbol: true,
      symbol: "circle",
      symbolSize: 3,
      lineStyle: { width: 1.5, type: "dashed", color: "rgba(100,255,242,.72)" },
      data: strategySegmentValues(view.storage.soc_plan, planPoint)
    });
  }

  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
    legend: { top: 0, left: 40, itemWidth: 10, itemHeight: 3, itemGap: 9, textStyle: { color: "#a8adb8", fontSize: 9 } },
    grid: { top: 30, left: 44, right: 54, bottom: 24 },
    xAxis: strategyXAxis(view.storage.power_plan),
    yAxis: [
      { type: "value", name: " ", nameGap: 0, nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
      { type: "value", name: " ", nameGap: 0, min: 0, max: 100, interval: 20, nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: { show: false } }
    ],
    series
  };
};
