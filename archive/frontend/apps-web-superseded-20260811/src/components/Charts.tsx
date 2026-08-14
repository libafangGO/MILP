import ReactECharts from "echarts-for-react";
import type { CSSProperties } from "react";

import type { BenefitTrend, DisplaySummary, OptimizationDetail, ParkConfiguration, StrategyRecommendation } from "@/api/types";
import { formatEnergy, profileLabel, timeLabel } from "@/features/shared/viewModel";

export const CHART_PALETTE = {
  load: "#64fff2",
  pv: "#a56be8",
  grid: "#4a83ff",
  storage: "#20d16f",
  soc: "#f3d46b",
  tariff: "#f3d46b",
  export: "#8aa1ff",
} as const;

export const CHART_LEGENDS = {
  power: ["负荷", "光伏", "电网", "储能"],
  coordination: ["负荷", "光伏", "电网", "储能", "SOC"],
  plan: ["储能功率", "购电功率", "SOC"],
  input: ["负荷预测", "光伏预测", "电价"],
  storagePlan: ["储能功率", "SOC"],
} as const;

const axisText = "#8b9099";
const splitLine = "rgba(216,225,240,.10)";
const commonTooltip = {
  trigger: "axis",
  backgroundColor: "rgba(244,247,252,.96)",
  borderWidth: 0,
  textStyle: { color: "#18212e", fontSize: 11 },
  extraCssText: "box-shadow: 0 8px 24px rgba(0,0,0,.28); border-radius: 4px;",
};
const commonLegend = {
  bottom: 0,
  icon: "roundRect",
  itemWidth: 9,
  itemHeight: 4,
  itemGap: 16,
  textStyle: { color: axisText, fontSize: 9 },
};
const categoryAxis = (data: string[]) => ({
  type: "category",
  boundaryGap: false,
  data,
  axisTick: { show: false },
  axisLine: { lineStyle: { color: splitLine } },
  axisLabel: { color: axisText, fontSize: 9, interval: 15, margin: 10 },
});
const valueAxis = (name = "kW") => ({
  type: "value",
  name,
  nameTextStyle: { color: axisText, fontSize: 9, padding: [0, 0, 0, -18] },
  axisLabel: { color: axisText, fontSize: 9 },
  axisTick: { show: false },
  axisLine: { show: false },
  splitLine: { lineStyle: { color: splitLine, type: "dashed" } },
});

export function PowerChart({ display, compact = false }: { display: DisplaySummary; compact?: boolean }) {
  const series = display.series;
  const option = {
    color: [CHART_PALETTE.load, CHART_PALETTE.pv, CHART_PALETTE.grid, CHART_PALETTE.storage],
    animationDuration: 650,
    tooltip: commonTooltip,
    legend: { ...commonLegend, data: CHART_LEGENDS.power },
    grid: { left: 44, right: 12, top: 18, bottom: 34 },
    xAxis: categoryAxis(series.map((point) => timeLabel(point.ts))),
    yAxis: valueAxis(),
    series: [
      { name: "负荷", type: "line", showSymbol: false, data: series.map((point) => point.load_kw), lineStyle: { color: CHART_PALETTE.load, width: 1.4 } },
      { name: "光伏", type: "line", showSymbol: false, data: series.map((point) => point.pv_kw), lineStyle: { color: CHART_PALETTE.pv, width: 1.5 }, areaStyle: { color: "rgba(165,107,232,.08)" } },
      { name: "电网", type: "line", showSymbol: false, data: series.map((point) => point.grid_import_kw - point.grid_export_kw), lineStyle: { color: CHART_PALETTE.grid, width: 1.3 } },
      { name: "储能", type: "line", showSymbol: false, data: series.map((point) => point.storage_power_kw), lineStyle: { color: CHART_PALETTE.storage, width: 1.3 }, areaStyle: { color: "rgba(32,209,111,.06)" } },
    ],
  };

  return <ReactECharts style={{ height: compact ? 220 : 250 }} option={option} />;
}

export function CoordinationChart({ display }: { display: DisplaySummary }) {
  const series = display.series;
  const labels = series.map((point) => timeLabel(point.ts));
  const option = {
    color: [CHART_PALETTE.load, CHART_PALETTE.pv, CHART_PALETTE.grid, CHART_PALETTE.storage, CHART_PALETTE.soc],
    animationDuration: 650,
    tooltip: commonTooltip,
    legend: { ...commonLegend, data: CHART_LEGENDS.coordination },
    grid: [
      { left: 44, right: 14, top: 16, height: "60%" },
      { left: 44, right: 14, top: "73%", height: "23%" },
    ],
    xAxis: [
      { ...categoryAxis(labels), gridIndex: 0, axisLabel: { show: false } },
      { ...categoryAxis(labels), gridIndex: 1 },
    ],
    yAxis: [
      { ...valueAxis("MW"), gridIndex: 0, splitNumber: 4 },
      { ...valueAxis(), gridIndex: 1, name: "SOC %", min: 0, max: 100, nameTextStyle: { color: axisText, fontSize: 9 }, axisLabel: { color: axisText, fontSize: 9 }, splitLine: { show: false } },
    ],
    series: [
      { name: "负荷", type: "line", showSymbol: false, data: series.map((p) => p.load_kw), lineStyle: { color: CHART_PALETTE.load, width: 1.6 } },
      { name: "光伏", type: "line", showSymbol: false, data: series.map((p) => p.pv_kw), lineStyle: { color: CHART_PALETTE.pv, width: 1.6 }, areaStyle: { color: "rgba(165,107,232,.08)" } },
      { name: "电网", type: "line", showSymbol: false, data: series.map((p) => p.grid_import_kw - p.grid_export_kw), lineStyle: { color: CHART_PALETTE.grid, width: 1.4 } },
      { name: "储能", type: "bar", data: series.map((p) => p.storage_power_kw), itemStyle: { color: CHART_PALETTE.storage }, barMaxWidth: 4 },
      { name: "SOC", type: "line", xAxisIndex: 1, yAxisIndex: 1, showSymbol: false, data: series.map((p) => p.soc_percent), lineStyle: { color: CHART_PALETTE.soc, width: 1.4, type: "dashed" } },
    ],
  };

  return <ReactECharts style={{ height: 380 }} option={option} />;
}

export function EnergyFlowSankey({ display }: { display: DisplaySummary }) {
  const { energy, pv_allocation } = display;
  const option = {
    animationDuration: 650,
    tooltip: { ...commonTooltip, trigger: "item", triggerOn: "mousemove" },
    series: [{
      type: "sankey",
      left: 4,
      right: 88,
      top: 8,
      bottom: 8,
      nodeWidth: 14,
      nodeGap: 14,
      data: [
        { name: "光伏", energyValue: energy.pv_generation_kwh, itemStyle: { color: CHART_PALETTE.pv } },
        { name: "电网", energyValue: energy.grid_import_kwh, itemStyle: { color: CHART_PALETTE.grid } },
        { name: "储能放电", energyValue: energy.storage_discharge_kwh, itemStyle: { color: CHART_PALETTE.storage } },
        { name: "储能充电", energyValue: pv_allocation.storage_charge_kwh, itemStyle: { color: CHART_PALETTE.storage } },
        { name: "园区负荷", energyValue: energy.load_kwh, itemStyle: { color: CHART_PALETTE.load } },
        { name: "上网", energyValue: pv_allocation.grid_export_kwh, itemStyle: { color: CHART_PALETTE.export } },
      ],
      links: [
        { source: "光伏", target: "园区负荷", value: pv_allocation.direct_load_kwh },
        { source: "光伏", target: "储能充电", value: pv_allocation.storage_charge_kwh },
        { source: "光伏", target: "上网", value: pv_allocation.grid_export_kwh },
        { source: "电网", target: "园区负荷", value: energy.grid_import_kwh },
        { source: "储能放电", target: "园区负荷", value: energy.storage_discharge_kwh },
      ],
      label: {
        color: "#c6ccd5",
        fontSize: 9,
        formatter: (params: { name: string; energyValue?: number }) => `${params.name}${params.energyValue != null ? `  ${formatEnergy(params.energyValue)}` : ""}`,
      },
      lineStyle: { color: "gradient", curveness: 0.45, opacity: 0.35 },
      emphasis: { focus: "adjacency" },
    }],
  };

  return <ReactECharts style={{ height: 250 }} option={option} />;
}

export function PvAllocationDoughnut({ allocation }: { allocation: DisplaySummary["pv_allocation"] }) {
  const total = allocation.direct_load_kwh + allocation.storage_charge_kwh + allocation.grid_export_kwh + allocation.curtailed_kwh || 1;
  const data = [
    { name: "直接供负荷", value: allocation.direct_load_kwh, itemStyle: { color: CHART_PALETTE.load } },
    { name: "储能充电", value: allocation.storage_charge_kwh, itemStyle: { color: CHART_PALETTE.storage } },
    { name: "电网上网", value: allocation.grid_export_kwh, itemStyle: { color: CHART_PALETTE.export } },
    { name: "未利用", value: allocation.curtailed_kwh, itemStyle: { color: "#525761" } },
  ].filter((item) => item.value > 0);
  const option = {
    animationDuration: 650,
    tooltip: { ...commonTooltip, trigger: "item", formatter: (params: { name: string; value: number }) => `${params.name} ${formatEnergy(params.value)}（${((params.value / total) * 100).toFixed(1)}%）` },
    series: [{
      type: "pie",
      radius: ["55%", "80%"],
      center: ["50%", "50%"],
      itemStyle: { borderRadius: 2 },
      label: { color: "#c6ccd5", fontSize: 9, formatter: "{b} {d}%" },
      data,
    }],
  };

  return <ReactECharts style={{ height: 180 }} option={option} />;
}

export function SocRing({ soc }: { soc: number }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(100, soc));
  return (
    <svg viewBox="0 0 64 64" className="soc-ring" aria-label={`当前SOC ${soc.toFixed(0)}%`}>
      <circle cx={32} cy={32} r={r} fill="none" stroke="rgba(255,255,255,.08)" strokeWidth={6} />
      <circle cx={32} cy={32} r={r} fill="none" stroke={CHART_PALETTE.soc} strokeWidth={6} strokeLinecap="round" strokeDasharray={`${(clamped / 100) * c} ${c}`} transform="rotate(-90 32 32)" />
      <text x={32} y={33} textAnchor="middle" dominantBaseline="middle" fill="#f2f4f7" fontSize={13} fontWeight={600}>{soc.toFixed(0)}%</text>
    </svg>
  );
}

export function BenefitChart({ trend }: { trend: BenefitTrend }) {
  const option = {
    color: [CHART_PALETTE.pv],
    animationDuration: 650,
    tooltip: commonTooltip,
    grid: { left: 38, right: 8, top: 10, bottom: 22 },
    xAxis: { ...categoryAxis(trend.items.map((point) => point.period_start.slice(5))), boundaryGap: true, axisLabel: { color: axisText, fontSize: 9 } },
    yAxis: valueAxis("元"),
    series: [{ type: "bar", data: trend.items.map((point) => point.net_benefit_yuan), itemStyle: { color: CHART_PALETTE.pv, borderRadius: [2, 2, 0, 0] }, barMaxWidth: 18 }],
  };

  return <ReactECharts style={{ height: 154 }} option={option} />;
}

export function TariffInputChart({ configuration, display }: { configuration: ParkConfiguration; display: DisplaySummary }) {
  const tariff = expandTariffPoints(configuration.tariff_plan.periods);
  const option = {
    color: [CHART_PALETTE.load, CHART_PALETTE.pv, CHART_PALETTE.tariff],
    animationDuration: 650,
    tooltip: commonTooltip,
    legend: { ...commonLegend, data: CHART_LEGENDS.input },
    grid: { left: 38, right: 32, top: 14, bottom: 34 },
    xAxis: categoryAxis(display.series.map((point) => timeLabel(point.ts))),
    yAxis: [
      valueAxis("kW"),
      { type: "value", name: "元/kWh", axisLabel: { color: axisText, fontSize: 9 }, splitLine: { show: false } },
    ],
    series: [
      { name: "负荷预测", type: "line", showSymbol: false, data: display.series.map((point) => point.load_kw), lineStyle: { color: CHART_PALETTE.load, width: 1.2 } },
      { name: "光伏预测", type: "line", showSymbol: false, data: display.series.map((point) => point.pv_kw), lineStyle: { color: CHART_PALETTE.pv, width: 1.2 }, areaStyle: { color: "rgba(165,107,232,.08)" } },
      { name: "电价", type: "bar", yAxisIndex: 1, data: tariff, itemStyle: { color: CHART_PALETTE.tariff, opacity: .72 }, barMaxWidth: 4 },
    ],
  };

  return <ReactECharts style={{ height: 168 }} option={option} />;
}

export function StoragePlanPreviewChart({ display }: { display: DisplaySummary }) {
  const option = {
    color: [CHART_PALETTE.storage, CHART_PALETTE.soc],
    animationDuration: 650,
    tooltip: commonTooltip,
    legend: { ...commonLegend, data: CHART_LEGENDS.storagePlan },
    grid: { left: 38, right: 34, top: 14, bottom: 34 },
    xAxis: categoryAxis(display.series.map((point) => timeLabel(point.ts))),
    yAxis: [
      valueAxis("kW"),
      { type: "value", name: "SOC %", min: 0, max: 100, axisLabel: { color: axisText, fontSize: 9 }, splitLine: { show: false } },
    ],
    series: [
      { name: "储能功率", type: "bar", data: display.series.map((point) => point.storage_power_kw), itemStyle: { color: CHART_PALETTE.storage }, barMaxWidth: 4 },
      { name: "SOC", type: "line", yAxisIndex: 1, showSymbol: false, data: display.series.map((point) => point.soc_percent), lineStyle: { color: CHART_PALETTE.soc, width: 1.2, type: "dashed" } },
    ],
  };

  return <ReactECharts style={{ height: 168 }} option={option} />;
}

export function StrategyScoreChart({ recommendation }: { recommendation: StrategyRecommendation }) {
  const labels = recommendation.profiles.map((profile) => profileLabel(profile.objective_profile));
  const scores = recommendation.profiles.map((profile) => {
    if (profile.objective_profile === recommendation.recommended_profile) return 92;
    if (profile.plan_id && profile.net_benefit_yuan != null) return 76;
    if (profile.plan_id) return 62;
    return 42;
  });
  const option = {
    color: [CHART_PALETTE.grid],
    animationDuration: 650,
    tooltip: { ...commonTooltip, trigger: "item" },
    grid: { left: 76, right: 12, top: 8, bottom: 10 },
    xAxis: { type: "value", min: 0, max: 100, axisLabel: { show: false }, axisLine: { show: false }, axisTick: { show: false }, splitLine: { lineStyle: { color: splitLine, type: "dashed" } } },
    yAxis: { type: "category", data: labels, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: "#c9ced6", fontSize: 9 } },
    series: [{
      type: "bar",
      data: scores,
      barWidth: 8,
      itemStyle: {
        borderRadius: 4,
        color: (params: { dataIndex: number }) => recommendation.profiles[params.dataIndex]?.objective_profile === recommendation.recommended_profile ? CHART_PALETTE.storage : CHART_PALETTE.grid,
      },
    }],
  };

  return <ReactECharts style={{ height: 146 }} option={option} />;
}

export function EnergyCompositionChart({ display }: { display: DisplaySummary }) {
  const energy = display.energy;
  const rows = [
    { label: "园区用电", value: energy.load_kwh, color: CHART_PALETTE.load },
    { label: "光伏发电", value: energy.pv_generation_kwh, color: CHART_PALETTE.pv },
    { label: "电网购电", value: energy.grid_import_kwh, color: CHART_PALETTE.grid },
    { label: "储能放电", value: energy.storage_discharge_kwh, color: CHART_PALETTE.storage },
    { label: "上网电量", value: energy.grid_export_kwh, color: CHART_PALETTE.export },
  ];
  const max = Math.max(...rows.map((row) => row.value), 1);

  return <div className="composition-chart">
    {rows.map((row) => <div className="composition-row" key={row.label}>
      <span>{row.label}</span>
      <i style={{ "--bar-width": `${Math.max(3, (row.value / max) * 100)}%`, "--bar-color": row.color } as CSSProperties} />
      <b>{formatEnergy(row.value)}</b>
    </div>)}
  </div>;
}

export function PlanChart({ plan }: { plan: OptimizationDetail }) {
  const option = {
    color: [CHART_PALETTE.storage, CHART_PALETTE.grid, CHART_PALETTE.soc],
    animationDuration: 650,
    tooltip: commonTooltip,
    legend: { ...commonLegend, data: CHART_LEGENDS.plan },
    grid: { left: 42, right: 44, top: 16, bottom: 36 },
    xAxis: categoryAxis(plan.points.map((point) => timeLabel(point.time))),
    yAxis: [
      valueAxis(),
      { type: "value", min: 0, max: 100, axisLabel: { color: axisText, fontSize: 9 }, splitLine: { show: false } },
    ],
    series: [
      { name: "储能功率", type: "bar", data: plan.points.map((point) => point.storage_power_kw), itemStyle: { color: CHART_PALETTE.storage }, barMaxWidth: 4 },
      { name: "购电功率", type: "line", showSymbol: false, data: plan.points.map((point) => point.grid_import_kw), lineStyle: { color: CHART_PALETTE.grid, width: 1.4 } },
      { name: "SOC", type: "line", yAxisIndex: 1, showSymbol: false, data: plan.points.map((point) => point.planned_soc_percent), lineStyle: { color: CHART_PALETTE.soc, width: 1.2, type: "dashed" } },
    ],
  };

  return <ReactECharts style={{ height: 250 }} option={option} />;
}

function expandTariffPoints(periods: ParkConfiguration["tariff_plan"]["periods"]): number[] {
  return Array.from({ length: 96 }, (_, index) => {
    const minutes = index * 15;
    const period = periods.find((item) => containsMinute(minutes, toMinute(item.start_time), toMinute(item.end_time)));
    return period?.price_yuan_per_kwh ?? 0;
  });
}

function toMinute(value: string): number {
  const [hour = "0", minute = "0"] = value.split(":");
  return Number(hour) * 60 + Number(minute);
}

function containsMinute(value: number, start: number, end: number): boolean {
  if (start === end) return true;
  if (start < end) return value >= start && value < end;
  return value >= start || value < end;
}
