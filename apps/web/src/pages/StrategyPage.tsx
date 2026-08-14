import { useEffect, useState } from "react";
import ReactECharts from "echarts-for-react";
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight } from "lucide-react";
import { loadForecastDetail, loadPlan, loadStrategyDayView, loadStrategyRecommendation } from "../api/client";
import type {
  DashboardData,
  ForecastRunDetail,
  OptimizationDetailResponse,
  StrategyCurvePoint,
  StrategyDayView
} from "../api/types";
import {
  chartColors,
  dayAxisTick,
  formatKw,
  formatYuan,
  planToWindows,
  profileLabel,
  reasonCodeLabel,
  timeLabelOf,
  windowText
} from "../isolarModel";

const axisLabelStyle = { color: "#8b9099", fontSize: 10 };
const splitLineStyle = { lineStyle: { color: "rgba(255,255,255,.08)", type: "dashed" as const } };
const axisLineStyle = { lineStyle: { color: "rgba(255,255,255,.15)" } };
const minStrategyDate = "2026-01-01";
const maxDatasetDate = "2026-12-31";

const EmptyHint = ({ text }: { text: string }) => <div className="empty-hint">{text}</div>;

const Panel = ({ title, note, children }: { title: string; note?: React.ReactNode; children: React.ReactNode }) => (
  <section className="energy-panel">
    <header className="energy-panel-head">
      <h2>{title}</h2>
      {note && <div className="energy-panel-note">{note}</div>}
    </header>
    {children}
  </section>
);

const planXAxis = (labels: string[]) => ({
  type: "category" as const,
  data: labels,
  axisLabel: { ...axisLabelStyle, interval: (index: number) => index % 16 === 0 || index === labels.length - 1, formatter: (_: string, index: number) => dayAxisTick(index) },
  axisLine: axisLineStyle,
  splitLine: { show: false }
});

export const StrategyPage = ({ data }: { data: DashboardData }) => {
  const { recommendation, configuration, overview, forecastRuns } = data;
  const maxStrategyDate = minDate(addDays(data.clock.now.slice(0, 10), 1), maxDatasetDate);
  const [selectedDate, setSelectedDate] = useState(maxStrategyDate);
  const [recommendationForDay, setRecommendationForDay] = useState(recommendation);
  const [recommendationError, setRecommendationError] = useState<string | null>(null);
  const [candidate, setCandidate] = useState(recommendationForDay.recommended_profile);
  const [applied, setApplied] = useState(recommendationForDay.recommended_profile);
  const [plan, setPlan] = useState<OptimizationDetailResponse | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [forecasts, setForecasts] = useState<{ load?: ForecastRunDetail; pv?: ForecastRunDetail }>({});
  const [dayView, setDayView] = useState<StrategyDayView | null>(null);
  const [dayViewError, setDayViewError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setRecommendationError(null);
    loadStrategyRecommendation(data.park.id, selectedDate)
      .then((next) => {
        if (cancelled) return;
        setRecommendationForDay(next);
        setCandidate(next.recommended_profile);
        setApplied(next.recommended_profile);
      })
      .catch((reason: unknown) => {
        if (!cancelled) {
          setRecommendationError(reason instanceof Error ? reason.message : "策略推荐加载失败");
        }
      });
    return () => { cancelled = true; };
  }, [data.park.id, selectedDate]);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    setDayViewError(null);
    const load = () => loadStrategyDayView(data.park.id, selectedDate)
      .then((next) => { if (!cancelled) setDayView(next); })
      .catch((reason: unknown) => {
        if (!cancelled) {
          setDayView(null);
          setDayViewError(reason instanceof Error ? reason.message : "策略日视图加载失败");
        }
      });
    void load();
    timer = window.setInterval(() => { void load(); }, 60_000);
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearInterval(timer);
    };
  }, [data.park.id, selectedDate]);

  useEffect(() => {
    const profile = recommendationForDay.profiles.find((item) => item.objective_profile === applied);
    if (!profile?.plan_id) {
      setPlan(null);
      return;
    }
    let cancelled = false;
    setPlanError(null);
    loadPlan(profile.plan_id)
      .then((detail) => { if (!cancelled) setPlan(detail); })
      .catch((reason: unknown) => { if (!cancelled) setPlanError(reason instanceof Error ? reason.message : "计划加载失败"); });
    return () => { cancelled = true; };
  }, [applied, recommendationForDay]);

  useEffect(() => {
    if (!plan) return;
    const pickRun = (target: "LOAD" | "PV") => {
      const runs = forecastRuns.items.filter((run) => run.target === target && run.status === "SUCCEEDED");
      return runs.find((run) => run.horizon_start.startsWith(plan.plan_date)) ?? runs[runs.length - 1];
    };
    const loadRun = pickRun("LOAD");
    const pvRun = pickRun("PV");
    let cancelled = false;
    Promise.all([
      loadRun ? loadForecastDetail(loadRun.id) : Promise.resolve(undefined),
      pvRun ? loadForecastDetail(pvRun.id) : Promise.resolve(undefined)
    ]).then(([load, pv]) => { if (!cancelled) setForecasts({ load, pv }); });
    return () => { cancelled = true; };
  }, [plan, forecastRuns]);

  const forecastMatchesPlan = (detail: ForecastRunDetail | undefined) =>
    detail != null && plan != null && detail.run.horizon_start.startsWith(plan.plan_date);

  const windows = plan ? planToWindows(plan.points) : [];
  const canGoPrevious = selectedDate > minStrategyDate;
  const canGoNext = selectedDate < maxStrategyDate;
  const dayStatusText = dayView ? strategyDayStatusText(dayView) : "…";
  const changeDateBy = (days: number) => {
    setSelectedDate((current) => clampDate(addDays(current, days), minStrategyDate, maxStrategyDate));
  };
  const planNote = (
    <>
      <div className="plan-date-control">
        <button
          type="button"
          aria-label="前一天"
          disabled={!canGoPrevious}
          onClick={() => changeDateBy(-1)}
        >
          <ChevronLeft size={14} />
        </button>
        <input
          type="date"
          min={minStrategyDate}
          max={maxStrategyDate}
          value={selectedDate}
          onChange={(event) => setSelectedDate(event.target.value)}
        />
        <button
          type="button"
          aria-label="后一天"
          disabled={!canGoNext}
          onClick={() => changeDateBy(1)}
        >
          <ChevronRight size={14} />
        </button>
      </div>
      <span>{dayStatusText} · {profileLabel(applied)} · 96点</span>
    </>
  );

  return (
    <section className="energy-layout strategy-layout">
      <div className="strategy-top">
        <Panel title="输入曲线" note={dayView ? `${dayView.day} · ${dayStatusText}` : "…"}>
          {dayViewError && <EmptyHint text={`策略日视图加载失败：${dayViewError}`} />}
          {!dayViewError && !dayView && <EmptyHint text="策略日视图加载中" />}
          {dayView && (
            <>
          <div className="forecast-block">
            <div className="forecast-head">
              <h3>负荷曲线</h3>
              <div className="forecast-stats">
                <CurveStats points={dayView.load.forecast} label="预测峰值" />
                {dayView.day_status !== "FUTURE" && <CurveStats points={dayView.load.actual} label="实际峰值" />}
              </div>
            </div>
            <div className="forecast-chart"><ReactECharts option={makeCurveCompareOption("实际负荷", "预测负荷", dayView.load.actual, dayView.load.forecast, chartColors.load, "rgba(100,255,242,.12)", dayView.day_status !== "FUTURE")} style={{ height: "100%", width: "100%" }} /></div>
          </div>
          <div className="forecast-block">
            <div className="forecast-head">
              <h3>光伏曲线</h3>
              <div className="forecast-stats">
                <CurveStats points={dayView.pv.forecast} label="预测峰值" />
                {dayView.day_status !== "FUTURE" && <CurveStats points={dayView.pv.actual} label="实际峰值" />}
              </div>
            </div>
            <div className="forecast-chart"><ReactECharts option={makeCurveCompareOption("实际光伏", "预测光伏", dayView.pv.actual, dayView.pv.forecast, chartColors.pv, "rgba(165,107,232,.14)", dayView.day_status !== "FUTURE")} style={{ height: "100%", width: "100%" }} /></div>
          </div>
          <div className="forecast-block">
            <div className="forecast-head">
              <h3>电价曲线</h3>
              <div className="forecast-stats">
                <CurveStats points={dayView.tariff.price} label="最高" precision={3} unit="元/kWh" />
                <CurveMinStats points={dayView.tariff.price} label="最低" precision={3} unit="元/kWh" />
              </div>
            </div>
            <div className="forecast-chart"><ReactECharts option={makeSingleCurveOption("电价", dayView.tariff.price, chartColors.price, "rgba(240,180,41,.18)")} style={{ height: "100%", width: "100%" }} /></div>
          </div>
            </>
          )}
        </Panel>

        <Panel title="调度计划" note={planNote}>
          {planError && <EmptyHint text={`计划加载失败：${planError}`} />}
          {!planError && !plan && <EmptyHint text="所选策略暂无已发布计划" />}
          {plan && dayView && (
            <>
              <div className="energy-chart strategy-chart-power">
                <ReactECharts option={makeStoragePowerOption(dayView)} style={{ height: "100%", width: "100%" }} />
              </div>
              <div className="energy-chart energy-chart-soc">
                <ReactECharts option={makeStorageSocOption(dayView)} style={{ height: "100%", width: "100%" }} />
              </div>
              <p className="strategy-summary">
                调度摘要：
                {windows.length === 0 && <span>全天无充放电动作</span>}
                {windows.map((window) => (
                  <span key={window.from}><i style={{ background: window.action === "充电" ? chartColors.storage : chartColors.price }} />{windowText(window)} {window.action}</span>
                ))}
              </p>
            </>
          )}
        </Panel>
      </div>

      <div className="energy-bottom">
        <Panel title="策略选择">
          <ul className="radio-list">
            {recommendationForDay.profiles.map((profile) => (
              <li key={profile.objective_profile}>
                <label className={profile.plan_id ? "" : "disabled"}>
                  <input
                    type="radio"
                    name="strategy"
                    disabled={!profile.plan_id}
                    checked={candidate === profile.objective_profile}
                    onChange={() => setCandidate(profile.objective_profile)}
                  />
                  {profileLabel(profile.objective_profile)}
                  {profile.objective_profile === recommendationForDay.recommended_profile && <em>推荐</em>}
                  {!profile.plan_id && <small className="no-plan">无计划</small>}
                </label>
              </li>
            ))}
          </ul>
          <p className="current-choice">当前选择：<strong>{profileLabel(applied)}</strong></p>
          {recommendationError && <p className="strategy-error">{recommendationError}</p>}
          <button type="button" className="apply-button" disabled={candidate === applied || !recommendationForDay.profiles.find((p) => p.objective_profile === candidate)?.plan_id} onClick={() => setApplied(candidate)}>
            切换策略
          </button>
        </Panel>

        <Panel title="运行边界">
          <ul className="stat-rows limits">
            <li><span className="stat-label">SOC</span><strong>{configuration.storage_spec.soc_min_percent}%~{configuration.storage_spec.soc_max_percent}%</strong></li>
            <li><span className="stat-label">充/放电</span><strong>≤{configuration.storage_spec.max_charge_kw.toLocaleString("zh-CN")} kW</strong></li>
            <li><span className="stat-label">并网功率</span><strong>≤{configuration.grid_connection.capacity_kw.toLocaleString("zh-CN")} kW</strong></li>
            <li><span className="stat-label">上网限值</span><strong>≤{configuration.grid_connection.export_limit_kw.toLocaleString("zh-CN")} kW</strong></li>
          </ul>
          <p className="risk-title">风险提示</p>
          <ul className="risk-list">
            {overview.risk_notes.map((note) => (
              <li key={note} className="warn"><AlertTriangle size={13} />{note}</li>
            ))}
            {forecasts.load && (
              <li className="ok"><CheckCircle2 size={13} />负荷预测 WAPE {wapeText(forecasts.load)}</li>
            )}
          </ul>
        </Panel>

        <Panel title="预期效果">
          {plan ? (
            <ul className="stat-rows">
              <li><span className="stat-label">预计净收益</span><strong>{formatYuan(plan.summary.net_benefit_yuan)} / 日</strong></li>
              <li><span className="stat-label">购电成本</span><strong>{formatYuan(plan.summary.baseline_cost_yuan)} → {formatYuan(plan.summary.optimized_cost_yuan)}</strong></li>
              <li><span className="stat-label">最大购电功率</span><strong>{formatKw(Math.max(...plan.points.map((point) => point.grid_import_kw)))}</strong></li>
              <li><span className="stat-label">日末SOC</span><strong>{plan.points[plan.points.length - 1]?.planned_soc_percent.toFixed(0)}%</strong></li>
              <li><span className="stat-label">等效循环</span><strong>{plan.summary.equivalent_cycles.toFixed(2)}</strong></li>
            </ul>
          ) : <EmptyHint text="暂无计划收益数据" />}
        </Panel>

        <Panel title="策略依据">
          <ul className="basis-list">
            {recommendationForDay.reason_codes.map((code) => (
              <li key={code}><strong>{reasonCodeLabel(code)}</strong><span>推荐 {profileLabel(recommendationForDay.recommended_profile)}</span></li>
            ))}
            {plan && [...new Set(plan.points.flatMap((point) => point.reason_codes))].slice(0, 4).map((code) => (
              <li key={code}><strong>{reasonCodeLabel(code)}</strong><span>计划原因码</span></li>
            ))}
          </ul>
        </Panel>
      </div>
    </section>
  );
};

const wapeText = (detail: ForecastRunDetail): string =>
  detail.run.metrics?.wape != null ? `${(detail.run.metrics.wape * 100).toFixed(1)}%` : "—";

const addDays = (yyyyMmDd: string, days: number): string => {
  const [year, month, day] = yyyyMmDd.split("-").map(Number);
  const value = new Date(Date.UTC(year, month - 1, day + days));
  return value.toISOString().slice(0, 10);
};

const minDate = (left: string, right: string): string => left <= right ? left : right;

const clampDate = (value: string, min: string, max: string): string => {
  if (value < min) return min;
  if (value > max) return max;
  return value;
};

const ForecastStats = ({ detail }: { detail: ForecastRunDetail }) => {
  const peak = detail.points.reduce((best, point) => (point.p50 > best.p50 ? point : best), detail.points[0]);
  return (
    <>
      <span>峰值 <strong>{peak ? peak.p50.toLocaleString("zh-CN", { maximumFractionDigits: 1 }) : "—"}<small> kW</small></strong></span>
      <span>峰值时刻 <strong>{peak ? timeLabelOf(peak.ts) : "—"}</strong></span>
      <span>WAPE <strong>{wapeText(detail)}</strong></span>
    </>
  );
};

const strategyDayStatusText = (view: StrategyDayView): string => {
  if (view.day_status === "HISTORY") return "历史";
  if (view.day_status === "TODAY") return `今日 · 已同步${view.cutoff_index}点`;
  return "明日预测";
};

const CurveStats = ({
  points,
  label,
  precision = 1,
  unit = "kW"
}: {
  points: StrategyCurvePoint[];
  label: string;
  precision?: number;
  unit?: string;
}) => {
  const values = points.map((point) => point.value).filter((value): value is number => value != null);
  const peak = values.length > 0 ? Math.max(...values) : null;
  return (
    <span>{label} <strong>{peak != null ? peak.toFixed(precision) : "—"}<small> {unit}</small></strong></span>
  );
};

const CurveMinStats = ({
  points,
  label,
  precision = 1,
  unit = "kW"
}: {
  points: StrategyCurvePoint[];
  label: string;
  precision?: number;
  unit?: string;
}) => {
  const values = points.map((point) => point.value).filter((value): value is number => value != null);
  const min = values.length > 0 ? Math.min(...values) : null;
  return (
    <span>{label} <strong>{min != null ? min.toFixed(precision) : "—"}<small> {unit}</small></strong></span>
  );
};

const curveLabels = (points: StrategyCurvePoint[]): string[] =>
  points.map((point) => timeLabelOf(point.ts));

const curveValues = (points: StrategyCurvePoint[]): Array<number | null> =>
  points.map((point) => point.value == null ? null : +point.value.toFixed(3));

const makeCurveCompareOption = (
  actualName: string,
  forecastName: string,
  actual: StrategyCurvePoint[],
  forecast: StrategyCurvePoint[],
  color: string,
  area: string,
  includeActual: boolean
) => {
  const series: Array<Record<string, unknown>> = [{
    name: forecastName,
    type: "line",
    smooth: true,
    showSymbol: false,
    lineStyle: { width: 1.4, type: "dashed", color: "rgba(180,187,197,.9)" },
    data: curveValues(forecast)
  }];
  if (includeActual) {
    series.unshift({
      name: actualName,
      type: "line",
      smooth: true,
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1.8, color },
      areaStyle: { color: area },
      data: curveValues(actual)
    });
  }
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 3, itemGap: 12, textStyle: { color: "#a8adb8", fontSize: 10 } },
    grid: { top: 24, left: 42, right: 12, bottom: 20 },
    xAxis: planXAxis(curveLabels(forecast)),
    yAxis: { type: "value", axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    series
  };
};

const makeSingleCurveOption = (
  name: string,
  points: StrategyCurvePoint[],
  color: string,
  area: string
) => ({
  backgroundColor: "transparent",
  tooltip: { trigger: "axis" },
  grid: { top: 10, left: 42, right: 12, bottom: 20 },
  xAxis: planXAxis(curveLabels(points)),
  yAxis: { type: "value", axisLabel: axisLabelStyle, splitLine: splitLineStyle },
  series: [{
    name,
    type: "line",
    step: "end",
    showSymbol: false,
    lineStyle: { width: 1.7, color },
    areaStyle: { color: area },
    data: curveValues(points)
  }]
});

const makeStoragePowerOption = (view: StrategyDayView) => {
  const includeActual = view.day_status !== "FUTURE";
  const series: Array<Record<string, unknown>> = [{
    name: view.day_status === "TODAY" ? "剩余计划功率" : "计划储能功率",
    type: "bar",
    barWidth: 5,
    itemStyle: { color: "rgba(32,209,111,.46)" },
    data: curveValues(view.storage.power_plan)
  }];
  if (includeActual) {
    series.unshift({
      name: "实际储能功率",
      type: "line",
      step: "end",
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1.8, color: chartColors.storage },
      data: curveValues(view.storage.power_actual)
    });
  }
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 3, itemGap: 12, textStyle: { color: "#a8adb8", fontSize: 10 } },
    grid: { top: 28, left: 44, right: 18, bottom: 24 },
    xAxis: planXAxis(curveLabels(view.storage.power_plan)),
    yAxis: { type: "value", name: "kW", nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    series
  };
};

const makeStorageSocOption = (view: StrategyDayView) => {
  const includeActual = view.day_status !== "FUTURE";
  const series: Array<Record<string, unknown>> = [{
    name: view.day_status === "TODAY" ? "剩余计划SOC" : "计划SOC",
    type: "line",
    step: "end",
    showSymbol: false,
    lineStyle: { width: 1.5, type: "dashed", color: "rgba(180,187,197,.9)" },
    data: curveValues(view.storage.soc_plan)
  }];
  if (includeActual) {
    series.unshift({
      name: "实际SOC",
      type: "line",
      step: "end",
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1.9, color: chartColors.storage },
      areaStyle: { color: "rgba(32,209,111,.12)" },
      data: curveValues(view.storage.soc_actual)
    });
  }
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 3, itemGap: 12, textStyle: { color: "#a8adb8", fontSize: 10 } },
    grid: { top: 28, left: 44, right: 18, bottom: 24 },
    xAxis: planXAxis(curveLabels(view.storage.soc_plan)),
    yAxis: { type: "value", name: "SOC", min: 0, max: 100, interval: 20, nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    series
  };
};

const makeMiniOption = (values: number[], color: string, area: string) => ({
  backgroundColor: "transparent",
  grid: { top: 6, left: 4, right: 4, bottom: 4 },
  xAxis: { type: "category", show: false, boundaryGap: false, data: values.map((_, i) => i) },
  yAxis: { type: "value", show: false, min: 0 },
  series: [{ type: "line", smooth: true, showSymbol: false, lineStyle: { width: 1.6, color }, areaStyle: { color: area }, data: values }]
});

const makePlanOption = (
  plan: OptimizationDetailResponse,
  prices: number[],
  loadForecast?: ForecastRunDetail,
  pvForecast?: ForecastRunDetail
) => {
  const labels = plan.points.map((point) => timeLabelOf(point.time));
  const series: Array<Record<string, unknown>> = [
    { name: "优化后电网", type: "line", step: "end", showSymbol: false, lineStyle: { width: 1.6 }, data: plan.points.map((p) => p.grid_import_kw) },
    {
      name: "储能功率",
      type: "bar",
      barWidth: 4,
      itemStyle: { color: chartColors.storage },
      // 符号约定：放电为正、充电为负
      data: plan.points.map((p) => +(p.discharge_kw - p.charge_kw).toFixed(2))
    },
    { name: "电价", type: "line", step: "end", showSymbol: false, yAxisIndex: 1, lineStyle: { width: 1.2, type: "dashed", color: chartColors.price }, data: prices }
  ];
  const legendData = ["优化后电网", "储能功率", "电价"];
  if (loadForecast) {
    series.unshift({ name: "负荷预测", type: "line", step: "end", showSymbol: false, lineStyle: { width: 1.6 }, data: loadForecast.points.map((p) => p.p50) });
    legendData.unshift("负荷预测");
  }
  if (pvForecast) {
    series.splice(loadForecast ? 1 : 0, 0, { name: "光伏预测", type: "line", step: "end", showSymbol: false, lineStyle: { width: 1.6 }, areaStyle: { color: "rgba(165,107,232,.16)" }, data: pvForecast.points.map((p) => p.p50) });
    legendData.splice(loadForecast ? 1 : 0, 0, "光伏预测");
  }
  return {
    backgroundColor: "transparent",
    color: [chartColors.load, chartColors.pv, chartColors.grid, chartColors.storage, chartColors.price],
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 3, itemGap: 12, textStyle: { color: "#a8adb8", fontSize: 10 }, data: legendData },
    grid: { top: 28, left: 44, right: 46, bottom: 24 },
    xAxis: planXAxis(labels),
    yAxis: [
      { type: "value", name: "kW", nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
      { type: "value", name: "", min: 0, max: 1.6, interval: 0.4, axisLabel: axisLabelStyle, splitLine: { show: false } }
    ],
    series
  };
};

const makeSocOption = (plan: OptimizationDetailResponse) => ({
  backgroundColor: "transparent",
  tooltip: { trigger: "axis" },
  grid: { top: 24, left: 44, right: 46, bottom: 24 },
  xAxis: planXAxis(plan.points.map((point) => timeLabelOf(point.time))),
  yAxis: { type: "value", name: "SOC", nameTextStyle: axisLabelStyle, min: 0, max: 100, interval: 20, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
  series: [{
    name: "SOC",
    type: "line",
    step: "end",
    showSymbol: false,
    lineStyle: { width: 1.8, color: chartColors.storage },
    areaStyle: { color: "rgba(32,209,111,.12)" },
    data: plan.points.map((p) => p.planned_soc_percent)
  }]
});
