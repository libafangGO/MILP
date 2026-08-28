import { useState } from "react";
import ReactECharts from "echarts-for-react";
import {
  BatteryCharging,
  CloudSun,
  Coins,
  Expand,
  Grid3X3
} from "lucide-react";
import chintLogo from "./assets/chint-logo-transparent.png";
import equipmentScene from "./assets/isolar-equipment.png";
import { useDashboard } from "./hooks/useDashboard";
import type { DashboardData, EnergyDayTimelinePoint, EnergyStatistics, EnergyStatisticsPeriod } from "./api/types";
import { EnergyPage } from "./pages/EnergyPage";
import { StrategyPage } from "./pages/StrategyPage";
import { makeDispatchRealtimeChartOption, makeLoadPvChartOption } from "./powerChart";
import {
  aggregateBenefitTrend,
  chartColors,
  dashboardTabs,
  flowAnimationForBranch,
  flowDeviceLabels,
  flowPaths,
  formatKwh,
  formatKw,
  getDashboardTab,
  overviewStatisticTabs,
  storageSignedPower,
  integerTooltipValue,
  timeLabelOf,
  type DashboardTabId,
  type OverviewStatisticMode
} from "./isolarModel";

const axisLabelStyle = { color: "#8b9099", fontSize: 10 };
const splitLineStyle = { lineStyle: { color: "rgba(255,255,255,.08)", type: "dashed" as const } };
const axisLineStyle = { lineStyle: { color: "rgba(255,255,255,.15)" } };

const EmptyHint = ({ text }: { text: string }) => <div className="empty-hint">{text}</div>;

export const energyAxisUnits = { left: "MWh", right: "kWh" } as const;

export const plantScoreDimensionLabels = [
  "使用行为得分",
  "电池寿命",
  "一致性分数",
  "数据质量",
  "软硬件故障"
] as const;

export const faultStatLabels = ["逆变器", "储能系统", "其他"] as const;
export const faultPanelTitle = "当日故障统计";
export const fixedPlantScoreDimensions = [
  { name: plantScoreDimensionLabels[0], value: 91 },
  { name: plantScoreDimensionLabels[1], value: 88 },
  { name: plantScoreDimensionLabels[2], value: 94 },
  { name: plantScoreDimensionLabels[3], value: 96 },
  { name: plantScoreDimensionLabels[4], value: 92 }
] as const;
export const fixedFaultStats = [
  { label: faultStatLabels[0], value: 0, tone: "blue" },
  { label: faultStatLabels[1], value: 0, tone: "green" },
  { label: faultStatLabels[2], value: 1, tone: "amber" }
] as const;

export const App = () => {
  const [activeTab, setActiveTab] = useState<DashboardTabId>(() =>
    getDashboardTab(window.location.hash.replace(/^#\/?/, "")).id
  );
  const { data, error, loading, refresh } = useDashboard();

  const switchTab = (id: DashboardTabId) => {
    setActiveTab(id);
    window.location.hash = `/${id}`;
  };

  const weather = data?.display.weather;
  const weatherTemperature = weather ? weather.temperature_c.toFixed(1) : null;

  return (
    <main className="isolar-screen">
      <header className="isolar-header">
        <div className="brand">
          <img className="chint-logo" src={chintLogo} alt="CHINT" />
          <span className="brand-name">人工智能研究院</span>
        </div>
        <div className="project-title">{data?.park.name ?? "…"}</div>
        <div className="header-actions">
          <span className="header-weather-line">
            <span>{data ? data.clock.now.replace("T", " ").slice(0, 16) : "…"}</span>
            {weather && <span className="weather"><CloudSun size={15} />{weather.condition} {weatherTemperature}℃</span>}
          </span>
          <span className="avatar-dot" /><Expand size={17} />
        </div>
      </header>

      {loading && <section className="state-page">大屏数据加载中…</section>}
      {!loading && error && (
        <section className="state-page">
          <p>数据加载失败：{error}</p>
          <button type="button" className="apply-button retry" onClick={() => void refresh()}>重试</button>
        </section>
      )}
      {!loading && !error && data && (
        <>
          {!data.clock.is_running && (
            <div className="stale-banner">仿真时钟已暂停（{data.clock.now.replace("T", " ").slice(0, 16)}），页面数据不会随时间推进</div>
          )}
          {activeTab === "overview" && <Overview data={data} />}
          {activeTab === "energy" && <EnergyPage data={data} />}
          {activeTab === "strategy" && <StrategyPage data={data} />}
        </>
      )}

      <nav className="bottom-tabs">
        {dashboardTabs.map((tab) => (
          <button key={tab.id} type="button" className={activeTab === tab.id ? "active" : ""} onClick={() => switchTab(tab.id)}>
            {tab.label}
          </button>
        ))}
      </nav>
    </main>
  );
};

// ---------------------------------------------------------------------------
// 运行概览
// ---------------------------------------------------------------------------

const Overview = ({ data }: { data: DashboardData }) => {
  const [revenueMode, setRevenueMode] = useState<OverviewStatisticMode>("月");
  const [energyMode, setEnergyMode] = useState<OverviewStatisticMode>("月");
  const energyStatistics = energyStatisticsForMode(data, energyMode);

  return (
    <section className="overview-layout">
      <aside className="left-column">
        <AssetStatusPanel data={data} />
        <section className="panel-block chart-block overview-chart overview-chart-top power-chart-card">
          <div className="block-heading"><h2>调度计划</h2></div>
          <div className="chart-fill">
            {!data.strategyDay
              ? <EmptyHint text="调度计划当日暂无数据" />
              : <ReactECharts option={makeDispatchRealtimeChartOption(data.strategyDay)} style={{ height: "100%", width: "100%" }} />}
          </div>
        </section>
        <section className="panel-block chart-block overview-chart overview-chart-bottom revenue-chart-card">
          <div className="block-heading"><h2>收益统计</h2><StatisticTabs active={revenueMode} onChange={setRevenueMode} /></div>
          <div className="chart-fill">
            <span className="chart-unit">元</span>
            {data.benefits.items.length === 0
              ? <EmptyHint text="暂无收益记录" />
              : <ReactECharts option={makeRevenueOption(data, revenueMode)} style={{ height: "100%", width: "100%" }} />}
          </div>
        </section>
      </aside>

      <section className="center-stage">
        <KpiRibbon data={data} />
        <FlowScene data={data} />
      </section>

      <aside className="right-column">
        <LoadPvPanel data={data} />
        <GridPowerPanel data={data} />
        <section className="panel-block chart-block overview-chart overview-chart-bottom energy-chart-card">
          <div className="block-heading"><h2>电量统计</h2><StatisticTabs active={energyMode} onChange={setEnergyMode} /></div>
          <div className="chart-fill">
            <span className="chart-unit energy-axis-unit energy-axis-unit-left">{energyAxisUnits.left}</span>
            <span className="chart-unit energy-axis-unit energy-axis-unit-right">{energyAxisUnits.right}</span>
            {energyStatistics.length > 0
              ? <ReactECharts option={makeEnergyOption(energyStatistics, energyMode)} style={{ height: "100%", width: "100%" }} />
              : <EmptyHint text="暂无周期电量数据" />}
          </div>
        </section>
      </aside>
    </section>
  );
};

const LoadPvPanel = ({ data }: { data: DashboardData }) => {
  const timeline = overviewPowerTimeline(data);
  return (
    <section className="panel-block chart-block load-pv-panel">
      <div className="block-heading"><h2>负荷 / 光伏</h2></div>
      <div className="chart-fill">
        {timeline.length === 0
          ? <EmptyHint text="仿真日暂无负荷和光伏数据" />
          : <ReactECharts option={makeLoadPvChartOption(timeline)} style={{ height: "100%", width: "100%" }} />}
      </div>
    </section>
  );
};

const makeScoreRadarOption = (dimensions: Array<{ name: string; value: number }>) => ({
  backgroundColor: "transparent",
  radar: {
    center: ["50%", "52%"],
    radius: 62,
    splitNumber: 4,
    nameGap: 4,
    axisName: { color: "#a8adb8", fontSize: 9, lineHeight: 10 },
    splitLine: { lineStyle: { color: "rgba(255,255,255,.13)" } },
    splitArea: { show: false },
    axisLine: { lineStyle: { color: "rgba(255,255,255,.16)" } },
    indicator: dimensions.map((dimension) => ({ name: dimension.name, max: 100 }))
  },
  series: [{
    type: "radar",
    data: [{
      value: dimensions.map((dimension) => dimension.value),
      lineStyle: { color: "#4a83ff" },
      itemStyle: { color: "#4a83ff" },
      areaStyle: { color: "rgba(50, 133, 255, .22)" }
    }]
  }]
});

const AssetStatusPanel = (_props: { data: DashboardData }) => {
  const abnormal = fixedFaultStats.reduce((sum, item) => sum + item.value, 0);
  return (
    <section className="panel-block faults">
      <h2>{faultPanelTitle}</h2>
      <div className="fault-content">
        <div className={`fault-ring ${abnormal === 0 ? "is-closed" : ""}`}><span>故障</span><strong>{abnormal}</strong></div>
        <div className="fault-list fault-stat-list">
          {fixedFaultStats.map((item) => (
            <p key={item.label}>
              <i className={item.tone} />
              {item.label}
              <span>{item.value}</span>
            </p>
          ))}
        </div>
      </div>
    </section>
  );
};

const KpiRibbon = ({ data }: { data: DashboardData }) => {
  const { pv_spec: pvSpec, storage_spec: storageSpec } = data.configuration;
  return (
    <div className="kpi-ribbon">
      <div><Grid3X3 size={22} /><span>光伏装机容量</span><strong>{pvSpec.installed_kwp.toLocaleString("zh-CN")}<small> kWp</small></strong></div>
      <div><BatteryCharging size={22} /><span>储能装机容量</span><strong>{storageSpec.max_charge_kw.toLocaleString("zh-CN")}/{storageSpec.capacity_kwh.toLocaleString("zh-CN")}<small> kW/kWh</small></strong></div>
      <div><Coins size={22} /><span>最新计划净收益</span><strong>{data.overview.net_benefit_yuan != null ? data.overview.net_benefit_yuan.toLocaleString("zh-CN", { maximumFractionDigits: 2 }) : "—"}<small> 元</small></strong></div>
    </div>
  );
};

type FlowParticleProps = {
  animation: NonNullable<ReturnType<typeof flowAnimationForBranch>>;
  branchId: string;
  index: number;
};

export const FlowParticle = ({ animation, branchId, index }: FlowParticleProps) => (
  <circle className="flow-particle" r="3.2">
    <animateMotion
      begin={`-${(index * animation.durationSeconds / animation.particleCount).toFixed(2)}s`}
      calcMode="linear"
      dur={`${animation.durationSeconds}s`}
      keyPoints={animation.reverse ? "1;0" : "0;1"}
      keyTimes="0;1"
      path={animation.path}
      repeatCount="indefinite"
      data-branch-id={branchId}
    />
  </circle>
);

export const FlowScene = ({ data }: { data: DashboardData }) => {
  const branchOf = (id: string) => data.flow.branches.find((branch) => branch.id === id);
  const powerOf = (id: string) => branchOf(id)?.power_kw ?? 0;
  const devicePower: Record<string, number> = {
    grid: powerOf("grid_to_bus"),
    load: powerOf("bus_to_load"),
    pv: powerOf("pv_to_bus"),
    storage: storageSignedPower(branchOf("storage_to_bus"))
  };
  const flowAnimations = data.flow.branches
    .map((branch) => ({ branch, animation: flowAnimationForBranch(branch) }))
    .filter((item): item is { branch: typeof data.flow.branches[number]; animation: NonNullable<ReturnType<typeof flowAnimationForBranch>> } => item.animation !== null);
  const activePathIds = new Set(flowAnimations.map((item) => item.animation.pathId));

  return (
    <div className="flow-scene">
      {flowDeviceLabels.map((device) => (
        <div className={`power-label ${device.id}-label`} key={device.id}>
          <strong>{device.label}</strong>
          <span>有功功率 <b>{formatKw(devicePower[device.id])}</b></span>
        </div>
      ))}
      <svg className="flow-lines" viewBox="0 0 720 430" preserveAspectRatio="none" role="img" aria-label="园区能量流动图">
        {flowPaths.map((path) => {
          const active = activePathIds.has(path.id);
          return (
            <g className={`flow-path ${active ? "active" : "inactive"}`} data-flow-id={path.id} key={path.id}>
              <path className="flow-guide" d={path.d} />
            </g>
          );
        })}
        {flowAnimations.flatMap(({ branch, animation }) =>
          Array.from({ length: animation.particleCount }, (_, index) => (
            <FlowParticle animation={animation} branchId={branch.id} index={index} key={`${branch.id}-${index}`} />
          ))
        )}
        <g className="flow-junctions" aria-hidden="true">
          <circle cx="318" cy="185" r="4" />
          <circle cx="383" cy="207" r="4" />
        </g>
      </svg>
      <img className="equipment-scene" src={equipmentScene} alt="" aria-hidden="true" />
    </div>
  );
};

const GridPowerPanel = ({ data }: { data: DashboardData }) => {
  const timeline = overviewPowerTimeline(data);
  return (
    <section className="panel-block chart-block overview-chart overview-chart-top grid-power-chart-card">
      <div className="block-heading"><h2>电网功率</h2></div>
      <div className="chart-fill">
        <span className="chart-unit grid-power-unit">kW</span>
        {timeline.length === 0
          ? <EmptyHint text="仿真日暂无电网数据" />
          : <ReactECharts option={makeGridPowerChartOption(timeline)} style={{ height: "100%", width: "100%" }} />}
      </div>
    </section>
  );
};

const StatisticTabs = ({
  active,
  onChange
}: {
  active: OverviewStatisticMode;
  onChange: (mode: OverviewStatisticMode) => void;
}) => (
  <div className="stat-tabs" aria-label="统计周期">
    {overviewStatisticTabs.map((tab) => (
      <button key={tab} type="button" className={tab === active ? "active" : ""} onClick={() => onChange(tab)}>
        {tab}
      </button>
    ))}
  </div>
);

const overviewPowerTimeline = (data: DashboardData): EnergyDayTimelinePoint[] =>
  data.energyDay?.timeline ?? data.display.series.map((point) => ({ ...point, source: "ACTUAL_EXECUTION" as const }));

const makeRevenueOption = (data: DashboardData, mode: OverviewStatisticMode) => {
  const points = aggregateBenefitTrend(data.benefits.items, mode).slice(-overviewStatisticWindow[mode]);
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    grid: { top: 18, left: 52, right: 12, bottom: 34 },
    xAxis: {
      type: "category",
      data: points.map((point) => point.label),
      axisLabel: axisLabelStyle,
      axisLine: axisLineStyle
    },
    yAxis: { type: "value", axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    series: [
      { name: "收益", type: "bar", barWidth: 14, itemStyle: { color: chartColors.revenue }, data: points.map((point) => point.value) }
    ]
  };
};

export const makeGridPowerChartOption = (timeline: EnergyDayTimelinePoint[]) => {
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
    grid: { top: 10, left: 52, right: 12, bottom: 34 },
    xAxis: {
      type: "category",
      data: timeline.map((point) => timeLabelOf(point.ts)),
      axisLabel: { ...axisLabelStyle, interval: 15 },
      axisLine: axisLineStyle,
      splitLine: { show: false }
    },
    yAxis: { type: "value", name: "kW", nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    legend: { top: 10, right: 10, itemWidth: 9, itemHeight: 3, itemGap: 10, textStyle: { color: "#a8adb8", fontSize: 9 } },
    series: [
      {
        name: "购电功率",
        type: "line",
        showSymbol: false,
        lineStyle: { width: 1.8, color: chartColors.grid },
        data: timeline.map((point) => point.grid_import_kw)
      }
    ]
  };
};

const energyStatisticsPeriod: Record<OverviewStatisticMode, EnergyStatisticsPeriod> = {
  日: "day",
  月: "month",
  季度: "quarter"
};

export const overviewStatisticWindow: Record<OverviewStatisticMode, number> = {
  日: 15,
  月: 3,
  季度: 4
};

const energyStatisticsForMode = (data: DashboardData, mode: OverviewStatisticMode): EnergyStatistics[] =>
  data.energyStatisticsHistory[energyStatisticsPeriod[mode]];

const periodLabelOf = (statistics: EnergyStatistics, mode: OverviewStatisticMode): string => {
  if (mode === "日") return statistics.period_start.slice(0, 10);
  if (mode === "月") return statistics.period_start.slice(0, 7);
  const month = Number(statistics.period_start.slice(5, 7));
  return `${statistics.period_start.slice(0, 4)} Q${Math.floor((month - 1) / 3) + 1}`;
};

export const makeEnergyOption = (statistics: EnergyStatistics[], mode: OverviewStatisticMode) => {
  const periodLabels = statistics.map((item) => periodLabelOf(item, mode));
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", valueFormatter: (value: number) => formatKwh(value) },
    grid: { top: 16, left: 50, right: 52, bottom: 34 },
    legend: {
      top: -4,
      left: "center",
      itemGap: 8,
      textStyle: { color: "#a8adb8", fontSize: 8 },
      itemWidth: 7,
      itemHeight: 7,
      data: ["购电量", "上网电量"]
    },
    xAxis: {
      type: "category",
      data: periodLabels,
      axisLabel: axisLabelStyle,
      axisLine: axisLineStyle,
      splitLine: { show: false }
    },
    yAxis: [
      {
        type: "value",
        name: "",
        axisLabel: { ...axisLabelStyle, formatter: (value: number) => value.toLocaleString("en-US") },
        splitLine: splitLineStyle
      },
      {
        type: "value",
        name: "",
        axisLabel: { ...axisLabelStyle, formatter: (value: number) => value.toLocaleString("en-US") },
        splitLine: { show: false }
      }
    ],
    series: [
      {
        name: "购电量",
        type: "bar",
        yAxisIndex: 0,
        barWidth: 18,
        data: statistics.map((item) => ({
          value: +(item.energy.grid_import_kwh / 1000).toFixed(3),
          itemStyle: { color: chartColors.grid }
        }))
      },
      {
        name: "上网电量",
        type: "bar",
        yAxisIndex: 1,
        barWidth: 18,
        data: statistics.map((item) => ({
          value: +item.energy.grid_export_kwh.toFixed(2),
          itemStyle: { color: "#c9e265" }
        }))
      }
    ]
  };
};
