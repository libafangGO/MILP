import ReactECharts from "echarts-for-react";
import { CalendarDays, ChevronLeft, ChevronRight, Gauge, PlugZap, RefreshCw, TrendingUp } from "lucide-react";
import type { ReactNode } from "react";
import type { DashboardData, EnergyDaySnapshot, EnergyDayTimelinePoint, EnergyDayView } from "../api/types";
import { useEnergyDayView } from "../hooks/useEnergyDayView";
import { chartColors, formatKwh, formatPercent, formatKw, timeLabelOf } from "../isolarModel";
import { makePowerChartOption } from "../powerChart";

const axisLabelStyle = { color: "#8b9099", fontSize: 10 };
const splitLineStyle = { lineStyle: { color: "rgba(255,255,255,.08)", type: "dashed" as const } };
const axisLineStyle = { lineStyle: { color: "rgba(255,255,255,.15)" } };

const EmptyHint = ({ text }: { text: string }) => <div className="empty-hint">{text}</div>;

const Panel = ({
  title,
  note,
  children,
  className = ""
}: {
  title: string;
  note?: ReactNode;
  children: ReactNode;
  className?: string;
}) => (
  <section className={`energy-panel ${className}`}>
    <header className="energy-panel-head">
      <h2>{title}</h2>
      {note && <div className="energy-panel-note">{note}</div>}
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
  const today = data.clock.now.slice(0, 10);
  const { data: energyDayView, error, loading, selection, refresh, selectDay, selectSlot } =
    useEnergyDayView(data.park.id, today);
    const timeline = energyDayView?.timeline ?? [];
    const snapshot = energyDayView?.snapshot ?? null;
    const pvShare = snapshot ? pvShareLeader(snapshot) : null;
  const selectedSlot = energyDayView ? timeLabelOf(energyDayView.selected_slot_start) : selection.selectedSlotStart;
  const sourceLabelText = energyDayView ? dayViewSourceLabel(energyDayView) : "加载中";
  const chartEvents = {
    click: (params: { dataIndex?: number }) => {
      const point = params.dataIndex == null ? undefined : timeline[params.dataIndex];
      if (point) selectSlot(timeLabelOf(point.ts));
    }
  };
  const unavailableReason = energyDayView?.availability.available === false
    ? energyDayView.availability.reason ?? "所选日期缺少完整预测或已发布计划"
    : null;

  const dayControls = (
    <div className="energy-date-controls" aria-label="能源日视图日期选择">
      <button type="button" aria-label="前一天" title="前一天" onClick={() => selectDay(addDays(selection.day, -1))}>
        <ChevronLeft size={15} />
      </button>
      <input
        type="date"
        value={selection.day}
        aria-label="选择日期"
        onChange={(event) => selectDay(event.target.value)}
      />
      <button type="button" aria-label="今天" title="今天" onClick={() => selectDay(today)}>
        <CalendarDays size={15} />
      </button>
      <button type="button" aria-label="后一天" title="后一天" onClick={() => selectDay(addDays(selection.day, 1))}>
        <ChevronRight size={15} />
      </button>
      <button type="button" aria-label="刷新" title="刷新" onClick={() => void refresh()}>
        <RefreshCw size={15} />
      </button>
    </div>
  );

  return (
    <section className="energy-layout">
      {error && <div className="energy-error">能源日视图加载失败：{error}</div>}

      <div className="energy-top">
        <Panel title="能源协同运行" note={dayControls} className="energy-realtime">
          {loading && timeline.length === 0 && <EmptyHint text="能源日视图加载中" />}
          {!loading && timeline.length === 0 && <EmptyHint text={unavailableReason ?? "所选日期暂无时序数据"} />}
          {timeline.length > 0 && (
            <>
              <div className="energy-chart energy-chart-power">
                <ReactECharts
                  option={makePowerChartOption(timeline, selectedSlot)}
                  onEvents={chartEvents}
                  style={{ height: "100%", width: "100%" }}
                />
              </div>
              <div className="energy-chart energy-chart-soc">
                <ReactECharts
                  option={makeSocOption(
                    timeline,
                    selectedSlot,
                    data.configuration.storage_spec.soc_min_percent,
                    data.configuration.storage_spec.soc_max_percent
                  )}
                  onEvents={chartEvents}
                  style={{ height: "100%", width: "100%" }}
                />
              </div>
            </>
          )}
        </Panel>

        <Panel title="能源流向快照" note={snapshot ? sourceLabelText : "不可用"} className="energy-flow">
          {!snapshot && <EmptyHint text={unavailableReason ?? "暂无统一快照"} />}
          {snapshot && (
            <>
              <p className="energy-subnote">截至所选区间结束的后端聚合</p>
              <div className="flow-headline">
                <span>光伏 <strong>{formatKwh(snapshot.energy.pv_generation_kwh)}</strong></span>
                <span>自用率 <strong>{formatPercent(snapshot.indicators.pv_self_use_rate_percent)}</strong></span>
              </div>
              <ul className="flow-list">
                {snapshot.flow.branches.map((branch) => (
                  <li key={branch.id}>
                    <i className={`dot ${flowDotClass(branch.id)}`} />
                    {flowNodeLabel(branch.from_node)}
                    <strong>{formatKw(branch.power_kw)}</strong>
                    <b>→</b>
                    {flowNodeLabel(branch.to_node)}
                  </li>
                ))}
              </ul>
              <ul className="flow-totals">
                <li>园区负荷 <strong>{formatKwh(snapshot.energy.load_kwh)}</strong></li>
                <li>储能充电 <strong>{formatKwh(snapshot.energy.storage_charge_kwh)}</strong></li>
                <li>上网 <strong>{formatKwh(snapshot.energy.grid_export_kwh)}</strong></li>
              </ul>
              <div className="energy-chart energy-chart-sankey">
                {snapshot.flow.branches.length === 0
                  ? <EmptyHint text="所选区间暂无流向功率" />
                  : <ReactECharts option={makeSankeyOption(snapshot)} style={{ height: "100%", width: "100%" }} />}
              </div>
            </>
          )}
        </Panel>
      </div>

      <div className="energy-bottom">
        <Panel title="光伏运行概况">
          {!snapshot ? <EmptyHint text={unavailableReason ?? "暂无光伏快照"} /> : (
            <StatRows rows={[
              { label: "所选出力", value: numberText(snapshot.pv_kw), unit: "kW" },
              { label: "累计发电", value: numberText(snapshot.energy.pv_generation_kwh), unit: "kWh" },
              { label: "峰值功率", value: numberText(snapshot.indicators.peak_pv_kw), unit: "kW" },
              { label: "峰值时刻", value: snapshot.indicators.peak_pv_at ? timeLabelOf(snapshot.indicators.peak_pv_at) : "—" },
              { label: "当前状态", value: snapshot.pv_status }
            ]} />
          )}
        </Panel>

        <Panel title="光伏去向">
          {!snapshot ? <EmptyHint text={unavailableReason ?? "暂无光伏去向"} /> : (
            <div className="split-row">
              <StatRows
                rows={[
                  { label: "直接供负荷", value: numberText(snapshot.pv_allocation.direct_load_kwh), unit: "kWh" },
                  { label: "储能充电", value: numberText(snapshot.pv_allocation.storage_charge_kwh), unit: "kWh" },
                  { label: "电网上网", value: numberText(snapshot.pv_allocation.grid_export_kwh), unit: "kWh" },
                  { label: "未利用", value: numberText(snapshot.pv_allocation.curtailed_kwh), unit: "kWh" }
                ]}
                dotColors={[chartColors.load, chartColors.storage, chartColors.grid, "#8b9099"]}
              />
              <div className="split-chart pv-share-ring">
                {snapshot.energy.pv_generation_kwh <= 0
                  ? <EmptyHint text="所选窗口暂无发电" />
                  : (
                    <>
                      <ReactECharts option={makePvShareOption(snapshot)} style={{ height: "100%", width: "100%" }} />
                      {pvShare && (
                        <span className="pv-share-ring-value">
                          <strong>{pvShare.label}</strong>
                          <small>{pvShare.percent}%</small>
                        </span>
                      )}
                    </>
                  )}
              </div>
            </div>
          )}
        </Panel>

        <Panel title="储能运行概况">
          {!snapshot ? <EmptyHint text={unavailableReason ?? "暂无储能快照"} /> : (
            <div className="split-row">
              <StatRows rows={[
                { label: "所选SOC", value: numberText(snapshot.storage_soc_percent), unit: "%" },
                { label: "当前状态", value: storageStatusLabel(snapshot.storage_status) },
                { label: "所选功率", value: numberText(snapshot.storage_power_kw), unit: "kW" },
                { label: "累计循环", value: snapshot.indicators.equivalent_cycles.toLocaleString("zh-CN", { maximumFractionDigits: 2 }), unit: "次" }
              ]} />
              <div className="split-chart soc-ring">
                <ReactECharts option={makeSocRingOption(snapshot.storage_soc_percent)} style={{ height: "100%", width: "100%" }} />
                <span className="soc-ring-value">{Math.round(snapshot.storage_soc_percent)}<small>%</small></span>
              </div>
            </div>
          )}
        </Panel>

        <Panel title="储能作用">
          {!snapshot ? <EmptyHint text={unavailableReason ?? "暂无储能作用快照"} /> : (
            <ul className="benefit-grid">
              <li>
                <Gauge size={18} />
                <span>削峰贡献</span>
                <strong>{snapshot.indicators.peak_reduction_kw != null ? numberText(snapshot.indicators.peak_reduction_kw) : "—"}<small> kW</small></strong>
              </li>
              <li>
                <TrendingUp size={18} />
                <span>累计放电</span>
                <strong>{numberText(snapshot.energy.storage_discharge_kwh)}<small> kWh</small></strong>
              </li>
              <li>
                <PlugZap size={18} />
                <span>光伏自用率</span>
                <strong>{formatPercent(snapshot.indicators.pv_self_use_rate_percent)}</strong>
              </li>
              <li>
                <PlugZap size={18} />
                <span>电网依赖率</span>
                <strong>{formatPercent(snapshot.indicators.grid_dependence_rate_percent)}</strong>
              </li>
            </ul>
          )}
        </Panel>
      </div>
    </section>
  );
};

const addDays = (yyyyMmDd: string, days: number): string => {
  const [year, month, day] = yyyyMmDd.split("-").map(Number);
  const value = new Date(Date.UTC(year, month - 1, day + days));
  return value.toISOString().slice(0, 10);
};

const numberText = (value: number): string =>
  value.toLocaleString("zh-CN", { maximumFractionDigits: 1 });

const integerText = (value: unknown): string => {
  const numeric = typeof value === "number" ? value : Number(value);
  return Number.isFinite(numeric) ? Math.round(numeric).toLocaleString("zh-CN") : "";
};

const dayViewSourceLabel = (view: EnergyDayView): string => {
  const sources = new Set(view.timeline.map((point) => point.source));
  if (sources.size > 1) return "实测/执行 + 预测/计划";
  return sourceLabel(view.selection_source);
};

const sourceLabel = (source: EnergyDayTimelinePoint["source"]): string =>
  source === "ACTUAL_EXECUTION" ? "实测/执行" : "预测/计划";

const storageStatusLabel = (status: EnergyDaySnapshot["storage_status"]): string => {
  if (status === "CHARGING") return "充电中";
  if (status === "DISCHARGING") return "放电中";
  return "待机";
};

const flowNodeLabel = (node: string): string => ({
  pv: "光伏",
  grid: "电网",
  storage: "储能",
  bus: "交流母线",
  load: "园区负荷"
}[node] ?? node);

const flowDotClass = (branchId: string): string => {
  if (branchId.startsWith("pv")) return "pv";
  if (branchId.startsWith("grid")) return "grid";
  return "es";
};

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

const seriesXAxis = (timeline: EnergyDayTimelinePoint[]) => ({
  type: "category" as const,
  data: timeline.map((point) => timeLabelOf(point.ts)),
  axisLabel: { ...axisLabelStyle, interval: 15 },
  axisLine: axisLineStyle,
  splitLine: { show: false }
});

const sourceSeries = (
  timeline: EnergyDayTimelinePoint[],
  key: "load_kw" | "pv_kw" | "grid_import_kw" | "soc_percent",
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

const makeSocOption = (
  timeline: EnergyDayTimelinePoint[],
  selectedSlot: string | null | undefined,
  socMin: number,
  socMax: number
) => ({
  backgroundColor: "transparent",
  tooltip: { trigger: "axis", valueFormatter: integerText },
  grid: { top: 26, left: 44, right: 10, bottom: 24 },
  xAxis: seriesXAxis(timeline),
  yAxis: {
    type: "value",
    name: "SOC",
    nameTextStyle: axisLabelStyle,
    min: socMin,
    max: socMax,
    axisLabel: axisLabelStyle,
    splitLine: splitLineStyle
  },
  series: [
    lineSeries("SOC 实测", sourceSeries(timeline, "soc_percent", "ACTUAL_EXECUTION"), chartColors.storage, false, selectedSlot),
    lineSeries("SOC 计划", sourceSeries(timeline, "soc_percent", "FORECAST_PLAN"), chartColors.storage, true)
  ]
});

const makeSankeyOption = (snapshot: EnergyDaySnapshot) => {
  const links = snapshot.flow.branches
    .filter((branch) => branch.power_kw > 0)
    .map((branch) => ({
      source: flowNodeLabel(branch.from_node),
      target: flowNodeLabel(branch.to_node),
      value: +branch.power_kw.toFixed(2)
    }));
  const nodes = Array.from(new Set(links.flatMap((link) => [link.source, link.target])))
    .map((name) => ({ name, itemStyle: { color: flowColor(name) } }));
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "item", valueFormatter: (value: number) => `${integerText(value)} kW` },
    series: [{
      type: "sankey",
      left: 4,
      right: 72,
      top: 6,
      bottom: 6,
      nodeWidth: 9,
      nodeGap: 12,
      draggable: false,
      label: { color: "#c7cbd4", fontSize: 10 },
      lineStyle: { color: "gradient", opacity: 0.32, curveness: 0.5 },
      itemStyle: { borderWidth: 0 },
      emphasis: { focus: "adjacency" },
      data: nodes,
      links
    }]
  };
};

const flowColor = (name: string): string => {
  if (name === "光伏") return chartColors.pv;
  if (name === "电网") return chartColors.grid;
  if (name === "储能") return chartColors.storage;
  if (name === "园区负荷") return chartColors.load;
  return "#8b9099";
};

const pvShareDestinations = (snapshot: EnergyDaySnapshot) => [
  { label: "直接供负荷", value: snapshot.pv_allocation.direct_load_kwh },
  { label: "储能充电", value: snapshot.pv_allocation.storage_charge_kwh },
  { label: "电网上网", value: snapshot.pv_allocation.grid_export_kwh },
  { label: "未利用", value: snapshot.pv_allocation.curtailed_kwh }
];

export const pvShareLeader = (snapshot: EnergyDaySnapshot) => {
  const destinations = pvShareDestinations(snapshot);
  const leader = destinations.reduce((current, destination) =>
    destination.value > current.value ? destination : current
  );
  const total = snapshot.energy.pv_generation_kwh;

  return {
    label: leader.label,
    percent: total > 0
      ? Math.min(100, Math.max(0, Math.round((leader.value / total) * 100)))
      : 0
  };
};

export const makePvShareOption = (snapshot: EnergyDaySnapshot) => ({
  backgroundColor: "transparent",
  color: [chartColors.load, chartColors.storage, chartColors.grid, "#8b9099"],
  tooltip: { trigger: "item", valueFormatter: (value: number) => formatKwh(value) },
  series: [{
    type: "pie",
    radius: ["58%", "80%"],
    center: ["50%", "50%"],
    label: { show: false },
    itemStyle: { borderColor: "#181b21", borderWidth: 2 },
      data: pvShareDestinations(snapshot).map(({ label, value }) => ({
        name: label,
        value: +value.toFixed(2)
      }))
  }]
});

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
