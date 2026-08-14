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
import type { DashboardData } from "./api/types";
import { EnergyPage } from "./pages/EnergyPage";
import { StrategyPage } from "./pages/StrategyPage";
import {
  aggregateBenefitTrend,
  branchToPathId,
  chartColors,
  dashboardTabs,
  dynamicTariffToAreaSeries,
  flowDeviceLabels,
  flowPaths,
  formatKwh,
  formatKw,
  getDashboardTab,
  isBranchActive,
  overviewStatisticTabs,
  realtimePowerResolutionLabel,
  storageSignedPower,
  timeLabelOf,
  type DashboardTabId,
  type OverviewStatisticMode
} from "./isolarModel";

const axisLabelStyle = { color: "#8b9099", fontSize: 10 };
const splitLineStyle = { lineStyle: { color: "rgba(255,255,255,.08)", type: "dashed" as const } };
const axisLineStyle = { lineStyle: { color: "rgba(255,255,255,.15)" } };

const EmptyHint = ({ text }: { text: string }) => <div className="empty-hint">{text}</div>;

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

  return (
    <section className="overview-layout">
      <aside className="left-column">
        <AssetStatusPanel data={data} />
        <section className="panel-block chart-block overview-chart overview-chart-top power-chart-card">
          <div className="block-heading"><h2>功率曲线</h2><span className="chart-note">{realtimePowerResolutionLabel}</span></div>
          <div className="chart-fill">
            <span className="chart-unit">kW</span>
            {data.display.series.length === 0
              ? <EmptyHint text="仿真日暂无实测数据" />
              : <ReactECharts option={makePowerOption(data)} style={{ height: "100%", width: "100%" }} />}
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
        <PlantScorePanel data={data} />
        <TariffPanel data={data} />
        <section className="panel-block chart-block overview-chart overview-chart-bottom energy-chart-card">
          <div className="block-heading"><h2>电量统计</h2><StatisticTabs active={energyMode} onChange={setEnergyMode} /></div>
          <div className="chart-fill">
            <span className="chart-unit">kWh</span>
            <ReactECharts option={makeEnergyOption(data, energyMode)} style={{ height: "100%", width: "100%" }} />
          </div>
        </section>
      </aside>
    </section>
  );
};

const PlantScorePanel = (_props: { data: DashboardData }) => {
  return (
    <section className="panel-block plant-score">
      <div className="score-title"><h2>电站评分</h2></div>
      <ReactECharts option={makeScoreRadarOption([...fixedPlantScoreDimensions])} style={{ height: "var(--radar-chart-height)", width: "100%" }} />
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

const FlowScene = ({ data }: { data: DashboardData }) => {
  const branchOf = (id: string) => data.flow.branches.find((branch) => branch.id === id);
  const powerOf = (id: string) => branchOf(id)?.power_kw ?? 0;
  const devicePower: Record<string, number> = {
    grid: powerOf("grid_to_bus"),
    load: powerOf("bus_to_load"),
    pv: powerOf("pv_to_bus"),
    storage: storageSignedPower(branchOf("storage_to_bus"))
  };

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
          const branch = data.flow.branches.find((b) => branchToPathId[b.id] === path.id);
          const active = branch ? isBranchActive(branch.power_kw) : false;
          return (
            <g className={`flow-path ${active ? "active" : "inactive"}`} data-flow-id={path.id} key={path.id}>
              <path className="flow-guide" d={path.d} />
              {active && (
                <>
                  <path className="flow-energy" d={path.d} />
                  <circle className="flow-particle" r="3.2">
                    <animateMotion dur="2.4s" path={path.d} repeatCount="indefinite" />
                  </circle>
                </>
              )}
            </g>
          );
        })}
        <g className="flow-junctions" aria-hidden="true">
          <circle cx="318" cy="185" r="4" />
          <circle cx="383" cy="207" r="4" />
        </g>
      </svg>
      <img className="equipment-scene" src={equipmentScene} alt="" aria-hidden="true" />
      <span className="soc-label">SOC <b>{data.overview.soc_percent.toLocaleString("zh-CN", { maximumFractionDigits: 1 })}%</b></span>
    </div>
  );
};

const TariffPanel = ({ data }: { data: DashboardData }) => {
  return (
    <section className="panel-block chart-block overview-chart overview-chart-top tariff-area-card tariff-chart-card">
        <div className="block-heading"><h2>动态电价</h2></div>
      <div className="chart-fill">
        <span className="chart-unit">元/kWh</span>
        <ReactECharts option={makeTariffAreaOption(data)} style={{ height: "100%", width: "100%" }} />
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

const makePowerOption = (data: DashboardData) => {
  const series = data.display.series;
  return {
    backgroundColor: "transparent",
    color: [chartColors.pv, chartColors.storage, chartColors.grid, chartColors.load],
    tooltip: { trigger: "axis" },
    legend: { bottom: 0, itemWidth: 8, itemHeight: 8, itemGap: 12, textStyle: { color: "#a8adb8", fontSize: 10 }, data: ["发电", "储能", "电网", "负载"] },
    grid: { top: 12, left: 44, right: 8, bottom: 34 },
    xAxis: {
      type: "category",
      data: series.map((point) => timeLabelOf(point.ts)),
      axisLabel: { ...axisLabelStyle, interval: 15 },
      axisLine: axisLineStyle,
      splitLine: { show: false }
    },
    yAxis: { type: "value", axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    series: [
      { name: "发电", type: "line", showSymbol: false, lineStyle: { width: 1.6 }, areaStyle: { color: "rgba(165,107,232,.18)" }, data: series.map((p) => p.pv_kw) },
      { name: "储能", type: "line", showSymbol: false, lineStyle: { width: 1.4 }, data: series.map((p) => p.storage_power_kw) },
      { name: "电网", type: "line", showSymbol: false, lineStyle: { width: 1.2 }, data: series.map((p) => p.grid_import_kw) },
      { name: "负载", type: "line", showSymbol: false, lineStyle: { width: 1.2 }, data: series.map((p) => p.load_kw) }
    ]
  };
};

const makeRevenueOption = (data: DashboardData, mode: OverviewStatisticMode) => {
  const points = aggregateBenefitTrend(data.benefits.items, mode);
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

const makeTariffAreaOption = (data: DashboardData) => {
  const series = dynamicTariffToAreaSeries(data.dynamicTariff);
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    grid: { top: 10, left: 52, right: 12, bottom: 34 },
    xAxis: {
      type: "category",
      data: series.map((point) => point.time),
      axisLabel: { ...axisLabelStyle, interval: 15 },
      axisLine: axisLineStyle,
      splitLine: { show: false }
    },
    yAxis: { type: "value", axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    series: [{
      name: "节点电价",
      type: "line",
      showSymbol: false,
      smooth: true,
      lineStyle: { width: 1.8, color: chartColors.price },
      areaStyle: { color: "rgba(240, 180, 41, .26)" },
      data: series.map((point) => +point.price.toFixed(4))
    }]
  };
};

const makeEnergyOption = (data: DashboardData, mode: OverviewStatisticMode) => {
  const energy = data.display.energy;
  const items = [
    { name: "发电量", value: energy.pv_generation_kwh, color: chartColors.pv },
    { name: "充电量", value: energy.storage_charge_kwh, color: chartColors.storage },
    { name: "放电量", value: energy.storage_discharge_kwh, color: "#5ff2e8" },
    { name: "负载用电量", value: energy.load_kwh, color: chartColors.load },
    { name: "购电量", value: energy.grid_import_kwh, color: chartColors.grid },
    { name: "馈电量", value: energy.grid_export_kwh, color: "#c9e265" }
  ];
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", valueFormatter: (value: number) => formatKwh(value) },
    grid: { top: 18, left: 44, right: 8, bottom: 44 },
    legend: { bottom: 0, left: 0, right: 0, itemGap: 5, textStyle: { color: "#a8adb8", fontSize: 8 }, itemWidth: 7, itemHeight: 7 },
    xAxis: { type: "category", data: items.map((item) => item.name), axisLabel: { show: false }, axisLine: axisLineStyle },
    yAxis: { type: "value", axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    series: [{ name: `${mode}电量`, type: "bar", barWidth: 14, data: items.map((item) => ({ value: +item.value.toFixed(2), name: item.name, itemStyle: { color: item.color } })) }]
  };
};
