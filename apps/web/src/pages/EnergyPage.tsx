import ReactECharts from "echarts-for-react";
import { Gauge, Coins, TrendingUp, PlugZap } from "lucide-react";
import type { DashboardData } from "../api/types";
import { chartColors, formatKwh, formatPercent, formatYuan, timeLabelOf } from "../isolarModel";

const axisLabelStyle = { color: "#8b9099", fontSize: 10 };
const splitLineStyle = { lineStyle: { color: "rgba(255,255,255,.08)", type: "dashed" as const } };
const axisLineStyle = { lineStyle: { color: "rgba(255,255,255,.15)" } };

const EmptyHint = ({ text }: { text: string }) => <div className="empty-hint">{text}</div>;

const Panel = ({ title, note, children, className = "" }: { title: string; note?: string; children: React.ReactNode; className?: string }) => (
  <section className={`energy-panel ${className}`}>
    <header className="energy-panel-head">
      <h2>{title}</h2>
      {note && <span>{note}</span>}
    </header>
    {children}
  </section>
);

const StatRows = ({ rows, dotColors }: { rows: Array<{ label: string; value: string; unit?: string }>; dotColors?: string[] }) => (
  <ul className="stat-rows">
    {rows.map((row, index) => (
      <li key={row.label}>
        <span className="stat-label">
          {dotColors && <i style={{ background: dotColors[index] }} />}
          {row.label}
        </span>
        <strong>
          {row.value}
          {row.unit && <small> {row.unit}</small>}
        </strong>
      </li>
    ))}
  </ul>
);

export const EnergyPage = ({ data }: { data: DashboardData }) => {
  const { display, overview } = data;
  const { energy, pv_allocation: allocation, indicators, series } = display;
  const storageBranch = data.flow.branches.find((branch) => branch.id === "storage_to_bus");
  const storageState = !storageBranch || storageBranch.power_kw <= 1e-6
    ? "待机"
    : storageBranch.direction === "CHARGE" ? "充电中" : "放电中";
  const pvAsset = data.assets.items.find((asset) => asset.type === "PV");

  return (
    <section className="energy-layout">
      <div className="energy-top">
        <Panel title="今日能源协同运行" note="今日实时 · 15min更新" className="energy-realtime">
          {series.length === 0 ? <EmptyHint text="仿真日暂无时序数据" /> : (
            <>
              <div className="energy-chart energy-chart-power">
                <ReactECharts option={makePowerOption(data)} style={{ height: "100%", width: "100%" }} />
              </div>
              <div className="energy-chart energy-chart-soc">
                <ReactECharts option={makeSocOption(data)} style={{ height: "100%", width: "100%" }} />
              </div>
            </>
          )}
        </Panel>

        <Panel title="今日能量流向" note={`截至 ${timeLabelOf(display.as_of)}`} className="energy-flow">
          <p className="energy-subnote">今日累计（后端积分口径）</p>
          <div className="flow-headline">
            <span>光伏 <strong>{formatKwh(energy.pv_generation_kwh)}</strong></span>
            <span>自用率 <strong>{formatPercent(indicators.pv_self_use_rate_percent)}</strong></span>
          </div>
          <ul className="flow-list">
            <li><i className="dot pv" />光伏<b>→</b>园区负荷 / 储能充电 / 上网</li>
            <li><i className="dot grid" />电网 <strong>{formatKwh(energy.grid_import_kwh)}</strong><b>→</b>园区负荷</li>
            <li><i className="dot es" />储能放电 <strong>{formatKwh(energy.storage_discharge_kwh)}</strong><b>→</b>园区负荷</li>
          </ul>
          <ul className="flow-totals">
            <li>园区负荷 <strong>{formatKwh(energy.load_kwh)}</strong></li>
            <li>储能充电 <strong>{formatKwh(energy.storage_charge_kwh)}</strong></li>
            <li>上网 <strong>{formatKwh(energy.grid_export_kwh)}</strong></li>
          </ul>
          <div className="energy-chart energy-chart-sankey">
            {energy.pv_generation_kwh <= 0 && energy.grid_import_kwh <= 0
              ? <EmptyHint text="当日暂无能流数据" />
              : <ReactECharts option={makeSankeyOption(data)} style={{ height: "100%", width: "100%" }} />}
          </div>
        </Panel>
      </div>

      <div className="energy-bottom">
        <Panel title="光伏运行概况">
          <StatRows rows={[
            { label: "当前出力", value: overview.pv_kw.toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "kW" },
            { label: "今日发电", value: energy.pv_generation_kwh.toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "kWh" },
            { label: "峰值功率", value: indicators.peak_pv_kw.toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "kW" },
            { label: "峰值时刻", value: indicators.peak_pv_at ? timeLabelOf(indicators.peak_pv_at) : "—" },
            { label: "当前状态", value: pvAsset?.status === "NORMAL" ? "正常" : pvAsset?.status ?? "—" }
          ]} />
        </Panel>

        <Panel title="光伏去向">
          <div className="split-row">
            <StatRows
              rows={[
                { label: "直接供负荷", value: allocation.direct_load_kwh.toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "kWh" },
                { label: "储能充电", value: allocation.storage_charge_kwh.toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "kWh" },
                { label: "电网上网", value: allocation.grid_export_kwh.toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "kWh" },
                { label: "未利用", value: allocation.curtailed_kwh.toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "kWh" }
              ]}
              dotColors={[chartColors.load, chartColors.storage, chartColors.grid, "#8b9099"]}
            />
            <div className="split-chart">
              {energy.pv_generation_kwh <= 0
                ? <EmptyHint text="当日暂无发电" />
                : <ReactECharts option={makePvShareOption(data)} style={{ height: "100%", width: "100%" }} />}
            </div>
          </div>
        </Panel>

        <Panel title="储能运行概况">
          <div className="split-row">
            <StatRows rows={[
              { label: "当前SOC", value: overview.soc_percent.toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "%" },
              { label: "当前状态", value: storageState },
              { label: "当前功率", value: (storageBranch ? (storageBranch.direction === "CHARGE" ? -1 : 1) * storageBranch.power_kw : 0).toLocaleString("zh-CN", { maximumFractionDigits: 1 }), unit: "kW" },
              { label: "今日循环", value: indicators.equivalent_cycles.toLocaleString("zh-CN", { maximumFractionDigits: 2 }), unit: "次" }
            ]} />
            <div className="split-chart soc-ring">
              <ReactECharts option={makeSocRingOption(overview.soc_percent)} style={{ height: "100%", width: "100%" }} />
              <span className="soc-ring-value">{Math.round(overview.soc_percent)}<small>%</small></span>
            </div>
          </div>
        </Panel>

        <Panel title="储能作用">
          <ul className="benefit-grid">
            <li>
              <Gauge size={18} />
              <span>削峰贡献</span>
              <strong>{indicators.peak_reduction_kw != null ? indicators.peak_reduction_kw.toLocaleString("zh-CN", { maximumFractionDigits: 1 }) : "—"}<small> kW</small></strong>
            </li>
            <li>
              <Coins size={18} />
              <span>最新计划净收益</span>
              <strong>{overview.net_benefit_yuan != null ? formatYuan(overview.net_benefit_yuan) : "—"}</strong>
            </li>
            <li>
              <TrendingUp size={18} />
              <span>光伏自用率</span>
              <strong>{formatPercent(indicators.pv_self_use_rate_percent)}</strong>
            </li>
            <li>
              <PlugZap size={18} />
              <span>电网依赖率</span>
              <strong>{formatPercent(indicators.grid_dependence_rate_percent)}</strong>
            </li>
          </ul>
        </Panel>
      </div>
    </section>
  );
};

const seriesXAxis = (data: DashboardData) => ({
  type: "category" as const,
  data: data.display.series.map((point) => timeLabelOf(point.ts)),
  axisLabel: { ...axisLabelStyle, interval: 15 },
  axisLine: axisLineStyle,
  splitLine: { show: false }
});

const makePowerOption = (data: DashboardData) => ({
  backgroundColor: "transparent",
  color: [chartColors.load, chartColors.pv, chartColors.grid, chartColors.storage],
  tooltip: { trigger: "axis" },
  legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 3, itemGap: 14, textStyle: { color: "#a8adb8", fontSize: 10 }, data: ["负荷", "光伏", "电网", "储能功率"] },
  grid: { top: 26, left: 44, right: 10, bottom: 24 },
  xAxis: seriesXAxis(data),
  yAxis: { type: "value", name: "kW", nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
  series: [
    { name: "负荷", type: "line", showSymbol: false, lineStyle: { width: 1.6 }, data: data.display.series.map((p) => p.load_kw) },
    { name: "光伏", type: "line", showSymbol: false, lineStyle: { width: 1.6 }, areaStyle: { color: "rgba(165,107,232,.16)" }, data: data.display.series.map((p) => p.pv_kw) },
    { name: "电网", type: "line", showSymbol: false, lineStyle: { width: 1.6 }, data: data.display.series.map((p) => p.grid_import_kw) },
    { name: "储能功率", type: "bar", barWidth: 5, itemStyle: { color: chartColors.storage }, data: data.display.series.map((p) => p.storage_power_kw) }
  ]
});

const makeSocOption = (data: DashboardData) => ({
  backgroundColor: "transparent",
  tooltip: { trigger: "axis" },
  grid: { top: 26, left: 44, right: 10, bottom: 24 },
  xAxis: seriesXAxis(data),
  yAxis: {
    type: "value",
    name: "SOC",
    nameTextStyle: axisLabelStyle,
    min: data.configuration.storage_spec.soc_min_percent,
    max: data.configuration.storage_spec.soc_max_percent,
    axisLabel: axisLabelStyle,
    splitLine: splitLineStyle
  },
  series: [
    { name: "SOC", type: "line", showSymbol: false, lineStyle: { width: 1.8, color: chartColors.storage }, areaStyle: { color: "rgba(32,209,111,.12)" }, data: data.display.series.map((p) => p.soc_percent) }
  ]
});

const makeSankeyOption = (data: DashboardData) => {
  const { energy, pv_allocation: allocation } = data.display;
  const links = [
    { source: "光伏", target: "园区负荷", value: +allocation.direct_load_kwh.toFixed(2) },
    { source: "光伏", target: "储能充电", value: +allocation.storage_charge_kwh.toFixed(2) },
    { source: "光伏", target: "上网", value: +allocation.grid_export_kwh.toFixed(2) },
    { source: "光伏", target: "未利用", value: +allocation.curtailed_kwh.toFixed(2) },
    { source: "电网", target: "园区负荷", value: +energy.grid_import_kwh.toFixed(2) },
    { source: "储能放电", target: "园区负荷", value: +energy.storage_discharge_kwh.toFixed(2) }
  ].filter((link) => link.value > 0);
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "item", valueFormatter: (value: number) => formatKwh(value) },
    series: [{
      type: "sankey",
      left: 4, right: 72, top: 6, bottom: 6,
      nodeWidth: 9, nodeGap: 12, draggable: false,
      label: { color: "#c7cbd4", fontSize: 10 },
      lineStyle: { color: "gradient", opacity: 0.32, curveness: 0.5 },
      itemStyle: { borderWidth: 0 },
      emphasis: { focus: "adjacency" },
      data: [
        { name: "光伏", itemStyle: { color: chartColors.pv } },
        { name: "电网", itemStyle: { color: chartColors.grid } },
        { name: "储能放电", itemStyle: { color: chartColors.storage } },
        { name: "园区负荷", itemStyle: { color: chartColors.load } },
        { name: "储能充电", itemStyle: { color: "#1a9e5c" } },
        { name: "上网", itemStyle: { color: "#8b9099" } },
        { name: "未利用", itemStyle: { color: "#4c525c" } }
      ],
      links
    }]
  };
};

const makePvShareOption = (data: DashboardData) => {
  const allocation = data.display.pv_allocation;
  return {
    backgroundColor: "transparent",
    color: [chartColors.load, chartColors.storage, chartColors.grid, "#8b9099"],
    tooltip: { trigger: "item", valueFormatter: (value: number) => formatKwh(value) },
    series: [{
      type: "pie",
      radius: ["58%", "80%"],
      center: ["50%", "50%"],
      label: { show: false },
      itemStyle: { borderColor: "#181b21", borderWidth: 2 },
      data: [
        { name: "直接供负荷", value: +allocation.direct_load_kwh.toFixed(2) },
        { name: "储能充电", value: +allocation.storage_charge_kwh.toFixed(2) },
        { name: "电网上网", value: +allocation.grid_export_kwh.toFixed(2) },
        { name: "未利用", value: +allocation.curtailed_kwh.toFixed(2) }
      ]
    }]
  };
};

const makeSocRingOption = (soc: number) => ({
  backgroundColor: "transparent",
  series: [{
    type: "pie",
    radius: ["62%", "82%"],
    center: ["50%", "50%"],
    label: { show: false },
    silent: true,
    startAngle: 90,
    data: [
      { value: soc, itemStyle: { color: chartColors.storage } },
      { value: Math.max(0, 100 - soc), itemStyle: { color: "rgba(255,255,255,.10)" } }
    ]
  }]
});
