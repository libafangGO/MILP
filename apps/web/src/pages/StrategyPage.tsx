import { useEffect, useState } from "react";
import ReactECharts from "echarts-for-react";
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight } from "lucide-react";
import { createOptimizationRun, loadForecastDetail, loadPlan, loadStrategyDayView, loadStrategyRecommendation, updateDeviceParameters } from "../api/client";
import type {
  DashboardData,
  ForecastRunDetail,
  OptimizationDetailResponse,
  ObjectiveProfile,
  StrategyCurvePoint,
  StrategyDayView,
  DeviceParameterVersion
} from "../api/types";
import {
  chartColors,
  dayAxisTick,
  formatKw,
  formatYuan,
  integerTooltipValue,
  planToWindows,
  profileLabel,
  strategyTimeLabelOf,
  windowText
} from "../isolarModel";
import {
  createStrategyConfig,
  strategyOptimizationFields,
  type StrategyConfiguration,
  validateStrategyConfig
} from "../strategyConfig";
import { dynamicTariffConversionFormula } from "../tariff";
import { curveHeaderClassName } from "../strategyLayout";
import { gridPowerSeriesForDay } from "../gridPower";

const axisLabelStyle = { color: "#8b9099", fontSize: 10 };
const splitLineStyle = { lineStyle: { color: "rgba(255,255,255,.08)", type: "dashed" as const } };
const axisLineStyle = { lineStyle: { color: "rgba(255,255,255,.15)" } };
const minStrategyDate = "2026-01-01";
const maxDatasetDate = "2026-12-31";
// 暂时隐藏时点解释展示，相关组件和数据链路保留，后续可直接恢复。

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
  axisLabel: { ...axisLabelStyle, interval: (index: number) => index % 16 === 0 || index === labels.length - 1, formatter: (_: string, index: number) => dayAxisTick(index, labels.length) },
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
  const [deviceParameters, setDeviceParameters] = useState<DeviceParameterVersion>(() => ({
    ...configuration.device_parameter_version,
    storage_spec: configuration.storage_spec,
    grid_connection: configuration.grid_connection
  }));
  const [strategyConfigs, setStrategyConfigs] = useState<Record<string, StrategyConfiguration>>(() =>
    profileConfigurations(
      recommendationForDay.profiles.map((profile) => profile.objective_profile),
      overview.soc_percent,
      deviceParameters.grid_connection.capacity_kw
    )
  );
  const [configurationError, setConfigurationError] = useState<string | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setRecommendationError(null);
    loadStrategyRecommendation(data.park.id, selectedDate)
      .then((next) => {
        if (cancelled) return;
        setRecommendationForDay(next);
        setCandidate(next.recommended_profile);
        setApplied(next.recommended_profile);
        setStrategyConfigs(profileConfigurations(
          next.profiles.map((profile) => profile.objective_profile),
          overview.soc_percent,
          deviceParameters.grid_connection.capacity_kw
        ));
      })
      .catch((reason: unknown) => {
        if (!cancelled) {
          setRecommendationError(reason instanceof Error ? reason.message : "策略推荐加载失败");
        }
      });
    return () => { cancelled = true; };
  }, [data.park.id, selectedDate, deviceParameters.grid_connection.capacity_kw, overview.soc_percent]);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    setDayViewError(null);
    const load = () => loadStrategyDayView(data.park.id, selectedDate, plan?.plan_id)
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
  }, [data.park.id, selectedDate, plan?.plan_id]);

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
  const selectedConfig = strategyConfigs[candidate] ?? createStrategyConfig(
    candidate,
    overview.soc_percent,
    deviceParameters.grid_connection.capacity_kw
  );
  const requiresDrBaseline = selectedConfig.objective_profile === "DEMAND_RESPONSE" || selectedConfig.objective_profile === "COMPREHENSIVE_VALUE";
  const drReferencePlanId = recommendationForDay.profiles.find(
    (profile) => profile.objective_profile === "ECONOMIC_OPTIMAL"
  )?.plan_id ?? null;
  const canGoPrevious = selectedDate > minStrategyDate;
  const canGoNext = selectedDate < maxStrategyDate;
  const dayStatusText = dayView ? strategyDayStatusText(dayView) : "…";
  const changeDateBy = (days: number) => {
    setSelectedDate((current) => clampDate(addDays(current, days), minStrategyDate, maxStrategyDate));
  };
  const updateSelectedConfig = (update: (current: StrategyConfiguration) => StrategyConfiguration) => {
    setStrategyConfigs((current) => ({ ...current, [candidate]: update(current[candidate] ?? selectedConfig) }));
    setConfigurationError(null);
  };
  const generatePlan = async () => {
    const validationMessage = validateStrategyConfig(selectedConfig, deviceParameters.grid_connection.capacity_kw);
    if (validationMessage) {
      setConfigurationError(validationMessage);
      return;
    }
    const pickForecastRun = (target: "LOAD" | "PV") =>
      forecastRuns.items.find((run) => run.target === target && run.status === "SUCCEEDED" && run.horizon_start.startsWith(selectedDate));
    const loadRun = pickForecastRun("LOAD");
    const pvRun = pickForecastRun("PV");
    if (!loadRun || !pvRun) {
      setConfigurationError("所选日期缺少可用的负荷或光伏预测，无法生成策略计划");
      return;
    }
    if (requiresDrBaseline && !drReferencePlanId) {
      setConfigurationError("需求响应策略必须先有同日经济最优计划作为独立基线");
      return;
    }
    setIsGenerating(true);
    setConfigurationError(null);
    try {
      const detail = await createOptimizationRun({
        park_id: data.park.id,
        mode: "DAY_AHEAD",
        start_time: loadRun.horizon_start,
        interval_minutes: 15,
        forecast_run_ids: { load: loadRun.id, pv: pvRun.id },
        tariff_plan_id: data.tariff.id,
        parameter_version: "opt-param-v3",
        ...strategyOptimizationFields(selectedConfig, drReferencePlanId)
      });
      const [nextRecommendation, nextDayView] = await Promise.all([
        loadStrategyRecommendation(data.park.id, selectedDate),
        loadStrategyDayView(data.park.id, selectedDate, detail.plan_id)
      ]);
      setRecommendationForDay(nextRecommendation);
      setCandidate(detail.objective_profile);
      setApplied(detail.objective_profile);
      setPlan(detail);
      setDayView(nextDayView);
    } catch (reason: unknown) {
      setConfigurationError(reason instanceof Error ? reason.message : "策略计划生成失败");
    } finally {
      setIsGenerating(false);
    }
  };
  const saveDeviceParameters = async (next: DeviceParameterVersion) => {
    try {
      const saved = await updateDeviceParameters(data.park.id, {
        storage_spec: next.storage_spec,
        grid_connection: next.grid_connection
      });
      setDeviceParameters(saved);
      setStrategyConfigs((current) => Object.fromEntries(Object.entries(current).map(([profile, config]) => [
        profile,
        { ...config, grid_import_cap_kw: Math.min(config.grid_import_cap_kw, saved.grid_connection.capacity_kw) }
      ])));
      setConfigurationError(null);
    } catch (reason: unknown) {
      setConfigurationError(reason instanceof Error ? reason.message : "设备参数保存失败");
    }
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
            <div className={curveHeaderClassName}>
              <h3>负荷曲线</h3>
              <div className="forecast-stats">
                <CurveStats points={dayView.load.forecast} label="预测峰值" />
                {dayView.day_status !== "FUTURE" && <CurveStats points={dayView.load.actual} label="实际峰值" />}
              </div>
            </div>
            <div className="forecast-chart"><ReactECharts option={makeCurveCompareOption("实际负荷", "预测负荷", dayView.load.actual, dayView.load.forecast, chartColors.load, "rgba(100,255,242,.12)", dayView.day_status !== "FUTURE")} style={{ height: "100%", width: "100%" }} /></div>
          </div>
          <div className="forecast-block">
            <div className={curveHeaderClassName}>
              <h3>光伏曲线</h3>
              <div className="forecast-stats">
                <CurveStats points={dayView.pv.forecast} label="预测峰值" />
                {dayView.day_status !== "FUTURE" && <CurveStats points={dayView.pv.actual} label="实际峰值" />}
              </div>
            </div>
            <div className="forecast-chart"><ReactECharts option={makeCurveCompareOption("实际光伏", "预测光伏", dayView.pv.actual, dayView.pv.forecast, chartColors.pv, "rgba(165,107,232,.14)", dayView.day_status !== "FUTURE")} style={{ height: "100%", width: "100%" }} /></div>
          </div>
          <div className="forecast-block">
            <div className={`${curveHeaderClassName} tariff-head`}>
              <h3>电价曲线</h3>
              <div className="forecast-stats">
                <CurveStats points={dayView.tariff.price} label="最高" precision={3} unit="元/kWh" />
                <CurveMinStats points={dayView.tariff.price} label="最低" precision={3} unit="元/kWh" />
              </div>
              <span className="tariff-conversion">{dynamicTariffConversionFormula}</span>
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
              <div className="energy-chart energy-chart-grid">
                <ReactECharts option={makeGridPowerOption(dayView)} style={{ height: "100%", width: "100%" }} />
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
                <label>
                  <input
                    type="radio"
                    name="strategy"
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
          <button type="button" className="apply-button secondary" disabled={candidate === applied || !recommendationForDay.profiles.find((p) => p.objective_profile === candidate)?.plan_id} onClick={() => setApplied(candidate)}>
            查看已有计划
          </button>
        </Panel>

        <Panel title="策略配置" note={profileLabel(candidate)}>
          <StrategyConfigurationForm
            config={selectedConfig}
            onChange={updateSelectedConfig}
            onGenerate={generatePlan}
            error={configurationError}
            isGenerating={isGenerating}
          />
          <div hidden>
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
          </div>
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

        <Panel title="设备参数" note="长期配置 · 新版本仅影响后续计划">
          <DeviceParametersForm value={deviceParameters} onSave={saveDeviceParameters} />
        </Panel>
      </div>
    </section>
  );
};

const profileConfigurations = (
  profiles: ObjectiveProfile[],
  initialSocPercent: number,
  gridImportCapKw: number
): Record<string, StrategyConfiguration> => Object.fromEntries(
  profiles.map((profile) => [profile, createStrategyConfig(profile, initialSocPercent, gridImportCapKw)])
);

const StrategyConfigurationForm = ({
  config,
  onChange,
  onGenerate,
  error,
  isGenerating
}: {
  config: StrategyConfiguration;
  onChange: (update: (current: StrategyConfiguration) => StrategyConfiguration) => void;
  onGenerate: () => void;
  error: string | null;
  isGenerating: boolean;
}) => {
  const includesDemandCapacity = config.objective_profile === "DEMAND_CAPACITY_CONTROL" || config.objective_profile === "COMPREHENSIVE_VALUE";
  const includesDemandResponse = config.objective_profile === "DEMAND_RESPONSE" || config.objective_profile === "COMPREHENSIVE_VALUE";
  const updateNumber = (key: "demand_price_yuan_per_kw_day" | "grid_import_cap_kw" | "dr_max_kw" | "dr_energy_kwh" | "dr_execution_cost_yuan_per_kwh", value: number) =>
    onChange((current) => ({ ...current, [key]: value }));

  return (
    <div className="strategy-config-form">
      <p className="config-fixed-note">期末 SOC：回到初始 SOC {config.initial_soc_percent.toFixed(1)}%（容差 ±1%）</p>

      {config.objective_profile === "ECONOMIC_OPTIMAL" && <p className="config-fixed-note">无单独配置，按电费、上网收益和储能衰减成本求经济最优。</p>}

      {includesDemandCapacity && (
        <>
          <p className="config-section-title">需量与容量</p>
          <label className="config-toggle"><input type="checkbox" checked={config.enable_demand_charge} onChange={(event) => onChange((current) => ({ ...current, enable_demand_charge: event.target.checked }))} />启用需量</label>
          <ConfigNumber label="需量价格" unit="元/kW·日" value={config.demand_price_yuan_per_kw_day} disabled={!config.enable_demand_charge} onChange={(value) => updateNumber("demand_price_yuan_per_kw_day", value)} />
          <label className="config-toggle"><input type="checkbox" checked={config.enable_grid_import_cap} onChange={(event) => onChange((current) => ({ ...current, enable_grid_import_cap: event.target.checked }))} />启用容量</label>
          <ConfigNumber label="购电峰值上限" unit="kW" value={config.grid_import_cap_kw} disabled={!config.enable_grid_import_cap} onChange={(value) => updateNumber("grid_import_cap_kw", value)} />
        </>
      )}

      {includesDemandResponse && (
        <>
          <p className="config-section-title">需求响应</p>
          <div className="config-grid">
            <ConfigTime label="开始时间" value={config.dr_start_time} onChange={(value) => onChange((current) => ({ ...current, dr_start_time: value }))} />
            <ConfigTime label="结束时间" value={config.dr_end_time} onChange={(value) => onChange((current) => ({ ...current, dr_end_time: value }))} />
            <ConfigNumber label="响应功率" unit="kW" value={config.dr_max_kw} onChange={(value) => updateNumber("dr_max_kw", value)} />
            <ConfigNumber label="目标电量" unit="kWh" value={config.dr_energy_kwh} onChange={(value) => updateNumber("dr_energy_kwh", value)} />
            <ConfigNumber label="执行成本" unit="元/kWh" value={config.dr_execution_cost_yuan_per_kwh} step="0.01" onChange={(value) => updateNumber("dr_execution_cost_yuan_per_kwh", value)} />
          </div>
        </>
      )}

      {error && <p className="strategy-error">{error}</p>}
      <button type="button" className="apply-button secondary" disabled={isGenerating} onClick={onGenerate}>{isGenerating ? "生成中…" : "生成并应用计划"}</button>
    </div>
  );
};

type DeviceParameterError = { field: string; message: string };

const validateDeviceParameters = (draft: DeviceParameterVersion): DeviceParameterError[] => {
  const { storage_spec: storage, grid_connection: grid } = draft;
  const values = [
    storage.capacity_kwh,
    storage.soc_min_percent,
    storage.soc_max_percent,
    storage.eta_charge,
    storage.max_charge_kw,
    storage.max_discharge_kw,
    grid.capacity_kw,
    grid.export_limit_kw
  ];
  if (!values.every(Number.isFinite)) {
    return [{ field: "", message: "存在未填写或非数字的参数" }];
  }
  const errors: DeviceParameterError[] = [];
  if (storage.capacity_kwh <= 0) errors.push({ field: "capacity_kwh", message: "储能容量必须大于 0 kWh" });
  if (storage.soc_min_percent < 10 || storage.soc_min_percent > 90) errors.push({ field: "soc_min_percent", message: "SOC 下限需在 10%~90% 之间" });
  if (storage.soc_max_percent < 10 || storage.soc_max_percent > 90) errors.push({ field: "soc_max_percent", message: "SOC 上限需在 10%~90% 之间" });
  if (storage.soc_min_percent >= storage.soc_max_percent) errors.push({ field: "soc_range", message: "SOC 下限必须小于上限" });
  const efficiencyPercent = storage.eta_charge * 100;
  if (efficiencyPercent <= 0 || efficiencyPercent > 100) errors.push({ field: "eta_charge", message: "充放电效率需在 0%~100% 之间" });
  if (storage.max_charge_kw <= 0) errors.push({ field: "max_charge_kw", message: "最大充电功率必须大于 0 kW" });
  if (storage.max_discharge_kw <= 0) errors.push({ field: "max_discharge_kw", message: "最大放电功率必须大于 0 kW" });
  if (grid.capacity_kw <= 0) errors.push({ field: "grid_capacity_kw", message: "并网容量必须大于 0 kW" });
  if (grid.export_limit_kw < 0) errors.push({ field: "grid_export_limit_kw", message: "上网限额不能为负数" });
  if (grid.export_limit_kw > grid.capacity_kw) errors.push({ field: "grid_export_limit_kw", message: "上网限额不能超过并网容量" });
  return errors;
};

const DeviceParametersForm = ({ value, onSave }: { value: DeviceParameterVersion; onSave: (value: DeviceParameterVersion) => void }) => {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const updateStorage = (key: keyof DeviceParameterVersion["storage_spec"], next: number) =>
    setDraft((current) => ({ ...current, storage_spec: { ...current.storage_spec, [key]: next } }));
  const updateGrid = (key: "capacity_kw" | "export_limit_kw", next: number) =>
    setDraft((current) => ({ ...current, grid_connection: { ...current.grid_connection, [key]: next } }));
  const errors = validateDeviceParameters(draft);
  const invalidFields = new Set(errors.map((error) => error.field));
  const socInvalid = errors.some((error) => error.field.startsWith("soc"));

  return (
    <div className="strategy-config-form device-parameters-form">
      <p className="config-section-title">储能硬边界</p>
      <div className="config-grid">
        <ConfigNumber label="储能容量" unit="kWh" value={draft.storage_spec.capacity_kwh} invalid={invalidFields.has("capacity_kwh")} onChange={(next) => updateStorage("capacity_kwh", next)} />
        <ConfigNumber label="SOC下限" unit="%" value={draft.storage_spec.soc_min_percent} invalid={socInvalid} onChange={(next) => updateStorage("soc_min_percent", next)} />
        <ConfigNumber label="SOC上限" unit="%" value={draft.storage_spec.soc_max_percent} invalid={socInvalid} onChange={(next) => updateStorage("soc_max_percent", next)} />
        <ConfigNumber
          label="充放电效率"
          unit="%"
          value={Number((draft.storage_spec.eta_charge * 100).toFixed(1))}
          step="0.1"
          invalid={invalidFields.has("eta_charge")}
          onChange={(next) => setDraft((current) => ({
            ...current,
            storage_spec: {
              ...current.storage_spec,
              eta_charge: next / 100,
              eta_discharge: next / 100
            }
          }))}
        />
        <ConfigNumber label="最大充电功率" unit="kW" value={draft.storage_spec.max_charge_kw} invalid={invalidFields.has("max_charge_kw")} onChange={(next) => updateStorage("max_charge_kw", next)} />
        <ConfigNumber label="最大放电功率" unit="kW" value={draft.storage_spec.max_discharge_kw} invalid={invalidFields.has("max_discharge_kw")} onChange={(next) => updateStorage("max_discharge_kw", next)} />
      </div>
      <p className="config-section-title">并网硬边界</p>
      <div className="config-grid">
        <ConfigNumber label="并网容量" unit="kW" value={draft.grid_connection.capacity_kw} invalid={invalidFields.has("grid_capacity_kw")} onChange={(next) => updateGrid("capacity_kw", next)} />
        <ConfigNumber label="上网限额" unit="kW" value={draft.grid_connection.export_limit_kw} invalid={invalidFields.has("grid_export_limit_kw")} onChange={(next) => updateGrid("export_limit_kw", next)} />
      </div>
      {errors.length > 0 && <p className="strategy-error">{errors[0].message}</p>}
      <button type="button" className="apply-button secondary" disabled={errors.length > 0} onClick={() => onSave(draft)}>保存设备参数</button>
    </div>
  );
};

const ConfigNumber = ({ label, unit, value, onChange, disabled = false, step = "1", invalid = false }: { label: string; unit: string; value: number; onChange: (value: number) => void; disabled?: boolean; step?: string; invalid?: boolean }) => (
  <label className={`config-input${invalid ? " invalid" : ""}`}><span>{label}<small>{unit}</small></span><input type="number" value={Number.isFinite(value) ? value : ""} step={step} disabled={disabled} aria-invalid={invalid} onChange={(event) => onChange(event.currentTarget.valueAsNumber)} /></label>
);

const ConfigTime = ({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) => (
  <label className="config-input"><span>{label}</span><input type="time" value={value} onChange={(event) => onChange(event.currentTarget.value)} /></label>
);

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
      <span>峰值时刻 <strong>{peak ? strategyTimeLabelOf(peak.ts) : "—"}</strong></span>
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
  points.map((point) => strategyTimeLabelOf(point.ts));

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
    tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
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
  tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
  grid: { top: 10, left: 42, right: 12, bottom: 20 },
  xAxis: planXAxis(curveLabels(points)),
  yAxis: { type: "value", axisLabel: axisLabelStyle, splitLine: splitLineStyle },
  series: [{
    name,
    type: "line",
    smooth: true,
    showSymbol: true,
    symbol: "circle",
    symbolSize: 3,
    lineStyle: { width: 1.7, color },
    areaStyle: { color: area },
    data: curveValues(points)
  }]
});

const makeStoragePowerOption = (view: StrategyDayView) => {
  const includeActual = view.day_status !== "FUTURE";
  const series: Array<Record<string, unknown>> = [{
    name: "日前调度功率",
    type: "line",
    step: "end",
    showSymbol: false,
    lineStyle: { width: 1.4, type: "dashed", color: "rgba(180,187,197,.9)" },
    data: curveValues(view.storage.power_plan)
  }];
  if (view.intraday_run_id) {
    series.push({
      name: "日内滚动功率",
      type: "line",
      step: "end",
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1.8, color: "#f5b942" },
      data: view.intraday_storage_power_kw ?? []
    });
  }
  if (includeActual) {
    series.unshift({
      name: "实际执行功率",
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
    tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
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
    name: "日前调度SOC",
    type: "line",
    smooth: true,
    showSymbol: true,
    symbol: "circle",
    symbolSize: 3,
    lineStyle: { width: 1.5, type: "dashed", color: "rgba(180,187,197,.9)" },
    data: curveValues(view.storage.soc_plan)
  }];
  if (view.intraday_run_id) {
    series.push({
      name: "日内滚动SOC",
      type: "line",
      smooth: true,
      showSymbol: true,
      symbol: "circle",
      symbolSize: 3,
      connectNulls: false,
      lineStyle: { width: 1.8, color: "#f5b942" },
      data: view.intraday_storage_soc_percent ?? []
    });
  }
  if (includeActual) {
    series.unshift({
      name: "实际执行SOC",
      type: "line",
      smooth: true,
      showSymbol: true,
      symbol: "circle",
      symbolSize: 3,
      connectNulls: false,
      lineStyle: { width: 1.9, color: chartColors.storage },
      areaStyle: { color: "rgba(32,209,111,.12)" },
      data: curveValues(view.storage.soc_actual)
    });
  }
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
    legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 3, itemGap: 12, textStyle: { color: "#a8adb8", fontSize: 10 } },
    grid: { top: 28, left: 44, right: 18, bottom: 24 },
    xAxis: planXAxis(curveLabels(view.storage.soc_plan)),
    yAxis: { type: "value", name: "SOC", min: 0, max: 100, interval: 20, nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
    series
  };
};

const makeGridPowerOption = (view: StrategyDayView) => {
  const dayAheadGridPower = gridPowerSeriesForDay(
    "FUTURE",
    view.grid.power_actual,
    view.grid.import_plan,
    view.grid.export_plan
  );
  const includeActual = view.day_status !== "FUTURE";
  const series: Array<Record<string, unknown>> = [{
    name: "日前调度电网功率",
    type: "line",
    step: "end",
    showSymbol: false,
    connectNulls: false,
    lineStyle: { width: 1.4, type: "dashed", color: "rgba(180,187,197,.9)" },
    data: curveValues(dayAheadGridPower.points)
  }];
  if (view.intraday_run_id) {
    series.push({
      name: "日内滚动电网功率",
      type: "line",
      step: "end",
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1.8, color: "#f5b942" },
      data: view.intraday_grid_power_kw ?? []
    });
  }
  if (includeActual) {
    series.unshift({
      name: "实际执行电网功率",
      type: "line",
      step: "end",
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1.8, color: chartColors.grid },
      data: curveValues(view.grid.power_actual)
    });
  }
  return {
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", valueFormatter: integerTooltipValue },
    legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 3, itemGap: 12, textStyle: { color: "#a8adb8", fontSize: 10 } },
    grid: { top: 28, left: 44, right: 18, bottom: 24 },
    xAxis: planXAxis(curveLabels(dayAheadGridPower.points)),
    yAxis: { type: "value", name: "kW", nameTextStyle: axisLabelStyle, axisLabel: axisLabelStyle, splitLine: splitLineStyle },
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
  const labels = plan.points.map((point) => strategyTimeLabelOf(point.time));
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
  xAxis: planXAxis(plan.points.map((point) => strategyTimeLabelOf(point.time))),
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
