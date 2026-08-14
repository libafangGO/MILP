import ReactECharts from "echarts-for-react";
import { useEffect, useMemo, useState } from "react";

import {
  api,
  type BenefitSummary,
  type ClockState,
  type DayAheadWorkflowResult,
  type DispatchPlanDetail,
  type DispatchPlanList,
  type EnergyFlow,
  type ForecastRun,
  type ForecastRunDetail,
  type ParkOverview,
  type Scenario,
  type TariffPlan,
} from "@/api/client";
import {
  canPublishPlan,
  checkPlanCompleteness,
  describeAction,
  describePlanStatus,
  selectCurrentPoint,
} from "@/dispatch/viewModel";
import {
  checkForecastCompleteness,
  describeForecastTarget,
  describeRunStatus,
  describeScenarioKind,
  selectLatestForecastPair,
  summarizeTariffPlan,
  summarizeWorkflowRun,
} from "@/forecast/viewModel";

const PARK_ID = "park_demo_001";
const STALE_SECONDS = 300;

interface DashboardData {
  clock: ClockState;
  overview: ParkOverview;
  flow: EnergyFlow;
  benefit: BenefitSummary | null;
  plan: DispatchPlanDetail | null;
}

type PageKey = "dashboard" | "dispatch" | "forecast";

export default function App() {
  const [page, setPage] = useState<PageKey>(() => pageFromHash(window.location.hash));
  useEffect(() => {
    const syncPage = () => setPage(pageFromHash(window.location.hash));
    window.addEventListener("hashchange", syncPage);
    return () => window.removeEventListener("hashchange", syncPage);
  }, []);
  const changePage = (nextPage: PageKey) => {
    window.location.hash = nextPage;
    setPage(nextPage);
  };
  const nav = <PageSwitch page={page} onChange={changePage} />;
  if (page === "dispatch") return <DispatchPage nav={nav} />;
  if (page === "forecast") return <ForecastScenarioPage nav={nav} />;
  return <DashboardPage nav={nav} />;
}

function DashboardPage({ nav }: { nav: React.ReactNode }) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = async () => {
    setLoading(true);
    try {
      const [clock, overview, flow] = await Promise.all([
        api.clockState(),
        api.overview(PARK_ID),
        api.energyFlow(PARK_ID),
      ]);
      const [benefit, planList] = await Promise.all([
        optional(() => api.benefitSummary(PARK_ID)),
        optional(() => api.dispatchPlans(PARK_ID)),
      ]);
      const planId = overview.latest_plan_id ?? planList?.items[0]?.plan_id ?? null;
      const plan = planId ? await optional(() => api.dispatchPlan(planId)) : null;
      setData({ clock, overview, flow, benefit, plan });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  if (loading && !data) {
    return <Shell title="能源驾驶舱" subtitle="正在读取仿真时钟、当前态与调度计划..." />;
  }

  if (error && !data) {
    return (
      <Shell title="能源驾驶舱" subtitle="请求失败">
        <EmptyState title="驾驶舱加载失败" detail={error} action={refresh} />
      </Shell>
    );
  }

  if (!data) {
    return (
      <Shell title="能源驾驶舱" subtitle="暂无数据">
        <EmptyState
          title="尚未读取到驾驶舱数据"
          detail="请先启动 API，并确认默认园区已经初始化。"
          action={refresh}
        />
      </Shell>
    );
  }

  const isStale =
    data.overview.data_freshness_seconds !== null &&
    data.overview.data_freshness_seconds > STALE_SECONDS;

  return (
    <Shell
      title="能源驾驶舱"
      subtitle="阶段一 · 峰谷套利闭环"
      right={
        <div className="headerActions">
          {nav}
          <button className="ghostButton" onClick={() => void refresh()}>
            刷新
          </button>
        </div>
      }
    >
      <section className="topBar">
        <StatusItem label="园区" value={data.overview.park_id} />
        <StatusItem label="仿真时间" value={formatDateTime(data.clock.now)} />
        <StatusItem label="时钟" value={`${data.clock.mode} · ${formatSpeed(data.clock.speed)}`} />
        <StatusItem
          label="数据新鲜度"
          value={formatFreshness(data.overview.data_freshness_seconds)}
          tone={isStale ? "warn" : "ok"}
        />
        <StatusItem label="系统状态" value={error ? "部分数据异常" : "运行中"} tone={error ? "warn" : "ok"} />
      </section>

      {isStale && (
        <div className="notice">
          当前 telemetry 数据已延迟 {formatFreshness(data.overview.data_freshness_seconds)}，
          页面保持只读展示，调度计划请以最新生成版本为准。
        </div>
      )}

      {error && <div className="notice warn">上次刷新失败：{error}</div>}

      <section className="dashboardGrid">
        <Panel title="当前指标" className="metricsPanel">
          <div className="metricGrid">
            <Metric label="园区负荷" value={data.overview.load_kw} unit="kW" />
            <Metric label="光伏出力" value={data.overview.pv_kw} unit="kW" />
            <Metric label="购电功率" value={data.overview.grid_import_kw} unit="kW" />
            <Metric label="上网功率" value={data.overview.grid_export_kw} unit="kW" />
            <Metric label="储能 SOC" value={data.overview.soc_percent} unit="%" />
            <Metric
              label="预期净收益"
              value={data.overview.net_benefit_yuan}
              unit="元"
              empty="未生成"
            />
          </div>
        </Panel>

        <Panel title="能源流" className="flowPanel">
          <div className="flowList">
            {data.flow.branches.map((branch) => (
              <div className="flowRow" key={branch.id}>
                <span>{nodeName(branch.from_node)}</span>
                <span className="flowArrow">→</span>
                <span>{nodeName(branch.to_node)}</span>
                <strong>{formatNumber(branch.power_kw)} kW</strong>
                <small>{branch.direction}</small>
              </div>
            ))}
          </div>
        </Panel>

        <Panel title="当前/下一动作" className="actionPanel">
          {data.plan ? <ActionCard plan={data.plan} now={data.clock.now} /> : <PlanEmpty />}
        </Panel>

        <Panel title="24 小时调度时间轴" className="timelinePanel">
          {data.plan ? <PlanChart plan={data.plan} /> : <PlanEmpty />}
        </Panel>

        <Panel title="经济收益" className="benefitPanel">
          {data.benefit ? <BenefitCards benefit={data.benefit} /> : <PlanEmpty />}
        </Panel>

        <Panel title="运行与风险提示" className="riskPanel">
          <ul className="riskList">
            {data.overview.risk_notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
            {!data.plan && <li>今日计划尚未生成，请先在调度中心或 API 创建优化任务。</li>}
          </ul>
        </Panel>
      </section>

      <style>{styles}</style>
    </Shell>
  );
}

interface DispatchData {
  clock: ClockState;
  list: DispatchPlanList;
  selected: DispatchPlanDetail | null;
}

function DispatchPage({ nav }: { nav: React.ReactNode }) {
  const [data, setData] = useState<DispatchData | null>(null);
  const [selectedPlanId, setSelectedPlanId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [operation, setOperation] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const refresh = async (preferredPlanId = selectedPlanId) => {
    setLoading(true);
    try {
      const [clock, list] = await Promise.all([api.clockState(), api.dispatchPlans(PARK_ID)]);
      const planId = preferredPlanId ?? list.items[0]?.plan_id ?? null;
      const selected = planId ? await optional(() => api.dispatchPlan(planId)) : null;
      setSelectedPlanId(selected?.plan_id ?? planId);
      setData({ clock, list, selected });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  const runOperation = async (type: "publish" | "recalculate") => {
    if (!data?.selected) return;
    setOperation(type);
    setMessage(null);
    try {
      const result =
        type === "publish"
          ? await api.publishDispatchPlan(data.selected.plan_id)
          : await api.recalculateDispatchPlan(data.selected.plan_id);
      setMessage(type === "publish" ? "已发布至仿真执行态" : `已重算生成 V${result.version}`);
      await refresh(result.plan_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setOperation(null);
    }
  };

  if (loading && !data) {
    return <Shell title="优化调度中心" subtitle="正在读取计划版本与 96 点明细..." right={nav} />;
  }

  if (error && !data) {
    return (
      <Shell title="优化调度中心" subtitle="请求失败" right={nav}>
        <EmptyState title="调度中心加载失败" detail={error} action={() => refresh(null)} />
      </Shell>
    );
  }

  if (!data || data.list.total === 0) {
    return (
      <Shell title="优化调度中心" subtitle="暂无计划" right={nav}>
        <EmptyState
          title="今日尚未生成调度计划"
          detail="请先通过预测与优化 API 创建日前优化任务，调度中心会显示最新计划版本。"
          action={() => refresh(null)}
        />
      </Shell>
    );
  }

  const selected = data.selected;
  const status = selected ? describePlanStatus(selected.plan_status) : null;
  const completeness = selected ? checkPlanCompleteness(selected) : null;
  const currentPoint = selected ? selectCurrentPoint(selected, data.clock.now) : null;
  const action = currentPoint ? describeAction(currentPoint) : null;

  return (
    <Shell
      title="优化调度中心"
      subtitle="计划审阅 · 仿真发布 · 只增不改"
      right={
        <div className="headerActions">
          {nav}
          <button className="ghostButton" onClick={() => void refresh()}>
            刷新
          </button>
        </div>
      }
    >
      <section className="dispatchLayout">
        <Panel title="计划版本" className="planListPanel">
          <div className="planList">
            {data.list.items.map((plan) => {
              const itemStatus = describePlanStatus(plan.plan_status);
              return (
                <button
                  className={`planListItem ${plan.plan_id === selected?.plan_id ? "active" : ""}`}
                  key={plan.plan_id}
                  onClick={() => {
                    setSelectedPlanId(plan.plan_id);
                    void refresh(plan.plan_id);
                  }}
                >
                  <strong>{plan.plan_date} · V{plan.version}</strong>
                  <span>{plan.plan_id}</span>
                  <small className={itemStatus.tone}>{itemStatus.label}</small>
                  <small>净收益 {formatNumber(plan.summary.net_benefit_yuan)} 元</small>
                </button>
              );
            })}
          </div>
        </Panel>

        <section className="dispatchDetail">
          {!selected && <EmptyState title="请选择计划" detail="从左侧选择一个计划版本查看 96 点明细。" />}

          {selected && (
            <>
              <section className="topBar dispatchTopBar">
                <StatusItem label="计划日期" value={selected.plan_date} />
                <StatusItem label="版本" value={`V${selected.version}`} />
                <StatusItem label="状态" value={status?.label ?? selected.plan_status} tone={status?.tone} />
                <StatusItem label="求解器" value={`${selected.solver} · ${formatGap(selected.gap)}`} />
                <StatusItem label="耗时" value={`${formatNumber(selected.solve_seconds)} 秒`} />
              </section>

              {message && <div className="notice">{message}</div>}
              {error && <div className="notice warn">上次操作失败：{error}</div>}
              {completeness && !completeness.ok && <div className="notice warn">{completeness.message}</div>}

              <section className="dispatchActions">
                <div>
                  <strong>仿真发布说明</strong>
                  <p>仅用于仿真，不下发真实控制。</p>
                </div>
                <button
                  className="primaryButton"
                  disabled={!canPublishPlan(selected.plan_status) || operation !== null}
                  onClick={() => void runOperation("publish")}
                >
                  {operation === "publish" ? "发布中..." : "发布至仿真执行"}
                </button>
                <button
                  className="ghostButton"
                  disabled={operation !== null}
                  onClick={() => void runOperation("recalculate")}
                >
                  {operation === "recalculate" ? "重算中..." : "重算生成新版本"}
                </button>
              </section>

              <section className="dashboardGrid dispatchGrid">
                <Panel title="当前/下一动作" className="actionPanel">
                  {currentPoint && action ? (
                    <div className="actionCard">
                      <strong className={action.tone}>{action.label}</strong>
                      <span>{formatDateTime(currentPoint.time)}</span>
                      <div className="actionPower">{formatNumber(Math.abs(currentPoint.storage_power_kw))} kW</div>
                      <p>SOC {formatNumber(currentPoint.planned_soc_percent)}%</p>
                      <p>原因码：{currentPoint.reason_codes.join(" / ")}</p>
                    </div>
                  ) : (
                    <PlanEmpty />
                  )}
                </Panel>

                <Panel title="收益拆解" className="benefitPanel">
                  <BenefitCards
                    benefit={{
                      plan_id: selected.plan_id,
                      park_id: selected.park_id,
                      period_start: selected.plan_date,
                      calculation_note: "页面展示 API 返回的计划收益摘要。",
                      ...selected.summary,
                    }}
                  />
                </Panel>

                <Panel title="96 点联合曲线" className="timelinePanel">
                  <PlanChart plan={selected} />
                </Panel>

                <Panel title="96 点明细表" className="dispatchTablePanel">
                  <DispatchPointTable plan={selected} />
                </Panel>
              </section>
            </>
          )}
        </section>
      </section>

      <style>{styles}</style>
    </Shell>
  );
}

interface ForecastScenarioData {
  clock: ClockState;
  runs: ForecastRun[];
  loadDetail: ForecastRunDetail | null;
  pvDetail: ForecastRunDetail | null;
  scenarios: Scenario[];
  tariff: TariffPlan | null;
}

function ForecastScenarioPage({ nav }: { nav: React.ReactNode }) {
  const [data, setData] = useState<ForecastScenarioData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [operation, setOperation] = useState<string | null>(null);
  const [runResult, setRunResult] = useState<DayAheadWorkflowResult | null>(null);

  const refresh = async (preferredRunIds?: { loadRunId?: string | null; pvRunId?: string | null }) => {
    setLoading(true);
    try {
      const [clock, runs, scenarios] = await Promise.all([
        api.clockState(),
        api.forecastRuns(PARK_ID),
        api.scenarios(),
      ]);
      const tariff = await optional(() => api.currentTariff(PARK_ID, clock.now.slice(0, 10)));
      const latest = selectLatestForecastPair(runs.items);
      const loadRunId = preferredRunIds?.loadRunId ?? latest.loadRunId;
      const pvRunId = preferredRunIds?.pvRunId ?? latest.pvRunId;
      const [loadDetail, pvDetail] = await Promise.all([
        loadRunId ? optional(() => api.forecastRun(loadRunId)) : Promise.resolve(null),
        pvRunId ? optional(() => api.forecastRun(pvRunId)) : Promise.resolve(null),
      ]);
      setData({ clock, runs: runs.items, loadDetail, pvDetail, scenarios: scenarios.items, tariff });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  const runScenario = async (scenarioId: string) => {
    if (!data) return;
    setOperation(scenarioId);
    setRunResult(null);
    try {
      const result = await api.runDayAheadWorkflow(PARK_ID, scenarioId, data.clock.now.slice(0, 10));
      setRunResult(result);
      await refresh({ loadRunId: result.load_forecast_run_id, pvRunId: result.pv_forecast_run_id });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setOperation(null);
    }
  };

  if (loading && !data) {
    return <Shell title="预测与场景仿真" subtitle="正在读取预测任务与场景..." right={nav} />;
  }

  if (error && !data) {
    return (
      <Shell title="预测与场景仿真" subtitle="请求失败" right={nav}>
        <EmptyState title="预测与仿真页加载失败" detail={error} action={() => refresh()} />
      </Shell>
    );
  }

  if (!data) {
    return (
      <Shell title="预测与场景仿真" subtitle="暂无数据" right={nav}>
        <EmptyState title="暂无预测与场景数据" detail="请确认 API 已启动且默认园区已初始化。" />
      </Shell>
    );
  }

  const loadStatus = data.loadDetail ? describeRunStatus(data.loadDetail.run.status) : null;
  const pvStatus = data.pvDetail ? describeRunStatus(data.pvDetail.run.status) : null;
  const loadCompleteness = data.loadDetail ? checkForecastCompleteness(data.loadDetail) : null;
  const pvCompleteness = data.pvDetail ? checkForecastCompleteness(data.pvDetail) : null;

  return (
    <Shell
      title="预测与场景仿真"
      subtitle="负荷/PV 基线预测 · S01-S06 可复现场景"
      right={
        <div className="headerActions">
          {nav}
          <button className="ghostButton" disabled={loading} onClick={() => void refresh()}>
            {loading ? "刷新中..." : "刷新"}
          </button>
        </div>
      }
    >
      {error && <div className="notice warn">上次操作失败：{error}</div>}
      {runResult && <div className="notice">{summarizeWorkflowRun(runResult)}</div>}

      <section className="forecastLayout">
        <Panel title="场景方案" className="forecastListPanel">
          <div className="planList">
            {data.scenarios.map((scenario) => (
              <button
                className={`planListItem ${operation === scenario.id ? "active" : ""}`}
                key={scenario.id}
                disabled={operation !== null}
                onClick={() => void runScenario(scenario.id)}
              >
                <strong>{scenario.name}</strong>
                <span>{scenario.id} · {describeScenarioKind(scenario.is_builtin)}</span>
                <small>seed {scenario.seed} · V{scenario.version}</small>
                <small>{operation === scenario.id ? "运行闭环中..." : "点击生成日前计划"}</small>
              </button>
            ))}
          </div>
        </Panel>

        <section className="forecastDetail">
          <section className="topBar forecastTopBar">
            <StatusItem
              label="负荷预测"
              value={data.loadDetail ? loadStatus?.label ?? data.loadDetail.run.status : "未生成"}
              tone={data.loadDetail ? loadStatus?.tone : "warn"}
            />
            <StatusItem
              label="光伏预测"
              value={data.pvDetail ? pvStatus?.label ?? data.pvDetail.run.status : "未生成"}
              tone={data.pvDetail ? pvStatus?.tone : "warn"}
            />
            <StatusItem label="电价方案" value={data.tariff?.name ?? "未读取"} tone={data.tariff ? "ok" : "warn"} />
            <StatusItem label="预测任务数" value={`${data.runs.length}`} />
            <StatusItem label="仿真日" value={data.clock.now.slice(0, 10)} />
          </section>

          {loadCompleteness && !loadCompleteness.ok && <div className="notice warn">{loadCompleteness.message}</div>}
          {pvCompleteness && !pvCompleteness.ok && <div className="notice warn">{pvCompleteness.message}</div>}

          <section className="forecastThreeCharts">
            <Panel title="负荷预测曲线">
              {data.loadDetail ? <ForecastChart detail={data.loadDetail} /> : <PlanEmpty />}
            </Panel>
            <Panel title="光伏预测曲线">
              {data.pvDetail ? <ForecastChart detail={data.pvDetail} /> : <PlanEmpty />}
            </Panel>
            <Panel title="电价输入曲线">
              {data.tariff ? <TariffChart tariff={data.tariff} /> : <PlanEmpty />}
            </Panel>
          </section>

          {data.tariff && <div className="tariffSummary">{summarizeTariffPlan(data.tariff)}</div>}
        </section>
      </section>

      <style>{styles}</style>
    </Shell>
  );
}

function Shell({
  title,
  subtitle,
  children,
  right,
}: {
  title: string;
  subtitle: string;
  children?: React.ReactNode;
  right?: React.ReactNode;
}) {
  return (
    <main className="appShell">
      <header className="appHeader">
        <div>
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </div>
        {right}
      </header>
      {children}
      <style>{styles}</style>
    </main>
  );
}

function Panel({
  title,
  children,
  className = "",
}: {
  title: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function PageSwitch({ page, onChange }: { page: PageKey; onChange: (page: PageKey) => void }) {
  return (
    <div className="pageSwitch" aria-label="页面切换">
      <button className={page === "dashboard" ? "active" : ""} onClick={() => onChange("dashboard")}>
        驾驶舱
      </button>
      <button className={page === "dispatch" ? "active" : ""} onClick={() => onChange("dispatch")}>
        调度中心
      </button>
      <button className={page === "forecast" ? "active" : ""} onClick={() => onChange("forecast")}>
        预测仿真
      </button>
    </div>
  );
}

function StatusItem({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "ok" | "warn" | "muted";
}) {
  return (
    <div className={`statusItem ${tone ?? ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function DispatchPointTable({ plan }: { plan: DispatchPlanDetail }) {
  return (
    <div className="tableScroller">
      <table className="dispatchTable">
        <thead>
          <tr>
            <th>时间</th>
            <th>充电 kW</th>
            <th>放电 kW</th>
            <th>储能功率 kW</th>
            <th>SOC %</th>
            <th>购电 kW</th>
            <th>上网 kW</th>
            <th>边际收益 元</th>
            <th>原因码</th>
          </tr>
        </thead>
        <tbody>
          {plan.points.map((point) => (
            <tr key={point.time}>
              <td>{formatDateTime(point.time)}</td>
              <td>{formatNumber(point.charge_kw)}</td>
              <td>{formatNumber(point.discharge_kw)}</td>
              <td>{formatNumber(point.storage_power_kw)}</td>
              <td>{formatNumber(point.planned_soc_percent)}</td>
              <td>{formatNumber(point.grid_import_kw)}</td>
              <td>{formatNumber(point.grid_export_kw)}</td>
              <td>{formatNumber(point.marginal_benefit_yuan)}</td>
              <td>{point.reason_codes.join(" / ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TariffChart({ tariff }: { tariff: TariffPlan }) {
  const points = useMemo(() => expandTariffPoints(tariff), [tariff]);
  const option = useMemo(
    () => ({
      backgroundColor: "transparent",
      tooltip: { trigger: "axis" },
      grid: { left: 48, right: 24, top: 24, bottom: 36 },
      xAxis: {
        type: "category",
        data: points.map((point) => point.time),
        axisLabel: { color: "#8fa3bf", interval: 7 },
        axisLine: { lineStyle: { color: "#2d3e55" } },
      },
      yAxis: {
        type: "value",
        name: "元/kWh",
        axisLabel: { color: "#8fa3bf" },
        splitLine: { lineStyle: { color: "#203247" } },
      },
      series: [
        {
          name: "购电电价",
          type: "bar",
          data: points.map((point) => point.price),
          itemStyle: {
            color: (params: { dataIndex: number }) => tariffColor(points[params.dataIndex]?.label),
          },
        },
      ],
    }),
    [points],
  );
  return <ReactECharts option={option} style={{ height: 280, width: "100%" }} />;
}

function ForecastChart({ detail }: { detail: ForecastRunDetail }) {
  const option = useMemo(
    () => ({
      backgroundColor: "transparent",
      tooltip: { trigger: "axis" },
      legend: {
        textStyle: { color: "#b8c4d8" },
        top: 0,
      },
      grid: { left: 48, right: 28, top: 44, bottom: 36 },
      xAxis: {
        type: "category",
        data: detail.points.map((point) => point.ts.slice(11, 16)),
        axisLabel: { color: "#8fa3bf", interval: 7 },
        axisLine: { lineStyle: { color: "#2d3e55" } },
      },
      yAxis: {
        type: "value",
        name: detail.run.target === "PV" ? "kW" : "kW",
        axisLabel: { color: "#8fa3bf" },
        splitLine: { lineStyle: { color: "#203247" } },
      },
      series: [
        {
          name: describeForecastTarget(detail.run.target),
          type: "line",
          smooth: true,
          symbol: "none",
          data: detail.points.map((point) => point.p50),
          areaStyle: { color: "rgba(95, 208, 255, 0.14)" },
          lineStyle: { color: detail.run.target === "PV" ? "#f7c948" : "#5fd0ff", width: 2 },
        },
      ],
    }),
    [detail],
  );
  return <ReactECharts option={option} style={{ height: 280, width: "100%" }} />;
}

function Metric({
  label,
  value,
  unit,
  empty = "-",
}: {
  label: string;
  value: number | null;
  unit: string;
  empty?: string;
}) {
  return (
    <div className="metric">
      <span>{label}</span>
      <strong>{value === null ? empty : formatNumber(value)}</strong>
      <small>{unit}</small>
    </div>
  );
}

function ActionCard({ plan, now }: { plan: DispatchPlanDetail; now: string }) {
  const point = nearestPoint(plan, now);
  const action =
    point.storage_power_kw > 0 ? "放电" : point.storage_power_kw < 0 ? "充电" : "待机";
  return (
    <div className="actionCard">
      <strong>{action}</strong>
      <span>{formatDateTime(point.time)}</span>
      <div className="actionPower">{formatNumber(Math.abs(point.storage_power_kw))} kW</div>
      <p>SOC {formatNumber(point.planned_soc_percent)}%</p>
      <p>原因码：{point.reason_codes.join(" / ")}</p>
    </div>
  );
}

function PlanChart({ plan }: { plan: DispatchPlanDetail }) {
  const option = useMemo(
    () => ({
      backgroundColor: "transparent",
      tooltip: { trigger: "axis" },
      legend: {
        textStyle: { color: "#b8c4d8" },
        top: 0,
      },
      grid: { left: 48, right: 48, top: 44, bottom: 36 },
      xAxis: {
        type: "category",
        data: plan.points.map((point) => point.time.slice(11, 16)),
        axisLabel: { color: "#8fa3bf", interval: 7 },
        axisLine: { lineStyle: { color: "#2d3e55" } },
      },
      yAxis: [
        {
          type: "value",
          name: "kW",
          axisLabel: { color: "#8fa3bf" },
          splitLine: { lineStyle: { color: "#203247" } },
        },
        {
          type: "value",
          name: "SOC %",
          min: 0,
          max: 100,
          axisLabel: { color: "#8fa3bf" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "储能功率",
          type: "bar",
          data: plan.points.map((point) => point.storage_power_kw),
          itemStyle: { color: "#5fd0ff" },
        },
        {
          name: "SOC",
          type: "line",
          yAxisIndex: 1,
          smooth: true,
          data: plan.points.map((point) => point.planned_soc_percent),
          lineStyle: { color: "#f7c948", width: 2 },
          symbol: "none",
        },
        {
          name: "边际收益",
          type: "line",
          data: plan.points.map((point) => point.marginal_benefit_yuan),
          lineStyle: { color: "#84e0a4", width: 1 },
          symbol: "none",
        },
      ],
    }),
    [plan],
  );
  return <ReactECharts option={option} style={{ height: 310, width: "100%" }} />;
}

function BenefitCards({ benefit }: { benefit: BenefitSummary }) {
  return (
    <div className="benefitGrid">
      <Metric label="基线成本" value={benefit.baseline_cost_yuan} unit="元" />
      <Metric label="优化后成本" value={benefit.optimized_cost_yuan} unit="元" />
      <Metric label="毛收益" value={benefit.gross_benefit_yuan} unit="元" />
      <Metric label="衰减成本" value={benefit.degradation_cost_yuan} unit="元" />
      <Metric label="净收益" value={benefit.net_benefit_yuan} unit="元" />
      <Metric label="吞吐量" value={benefit.throughput_kwh} unit="kWh" />
    </div>
  );
}

function EmptyState({
  title,
  detail,
  action,
}: {
  title: string;
  detail: string;
  action?: () => void | Promise<void>;
}) {
  return (
    <div className="emptyState">
      <h2>{title}</h2>
      <p>{detail}</p>
      {action && (
        <button className="ghostButton" onClick={() => void action()}>
          重试
        </button>
      )}
    </div>
  );
}

function PlanEmpty() {
  return (
    <div className="inlineEmpty">
      今日计划尚未生成。请先通过优化任务 API 创建计划，页面会自动显示最新版本。
    </div>
  );
}

async function optional<T>(loader: () => Promise<T>): Promise<T | null> {
  try {
    return await loader();
  } catch {
    return null;
  }
}

function pageFromHash(hash: string): PageKey {
  const page = hash.replace("#/", "").replace("#", "");
  if (page === "dispatch") return "dispatch";
  if (page === "forecast") return "forecast";
  return "dashboard";
}

function nearestPoint(plan: DispatchPlanDetail, now: string) {
  const index = plan.points.findIndex((point) => point.time >= now);
  return plan.points[index >= 0 ? index : plan.points.length - 1];
}

function formatNumber(value: number) {
  return new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(value);
}

function formatDateTime(value: string) {
  return value.replace("T", " ").slice(0, 16);
}

function formatSpeed(speed: number) {
  return speed === 0 ? "手动步进" : `${speed}x`;
}

function formatGap(gap: number | null) {
  return gap === null ? "gap -" : `gap ${formatNumber(gap * 100)}%`;
}

function formatFreshness(value: number | null) {
  if (value === null) return "暂无 telemetry";
  if (value <= 0) return "同步";
  if (value < 60) return `${Math.round(value)} 秒`;
  return `${Math.round(value / 60)} 分钟`;
}

function nodeName(node: string) {
  const names: Record<string, string> = {
    pv: "光伏",
    grid: "电网",
    storage: "储能",
    bus: "母线",
    load: "负荷",
  };
  return names[node] ?? node;
}

function tariffColor(label: string | undefined) {
  const colors: Record<string, string> = {
    VALLEY: "#84e0a4",
    FLAT: "#5fd0ff",
    PEAK: "#f7c948",
    SHARP: "#ff8b8b",
  };
  return colors[label ?? ""] ?? "#5fd0ff";
}

function expandTariffPoints(tariff: TariffPlan) {
  return Array.from({ length: 96 }, (_, index) => {
    const minutes = index * 15;
    const period = tariff.periods.find((item) =>
      isMinuteInPeriod(minutes, parseClockMinutes(item.start_time), parseClockMinutes(item.end_time)),
    );
    return {
      time: formatQuarterLabel(minutes),
      price: period?.price_yuan_per_kwh ?? 0,
      label: period?.label ?? "FLAT",
    };
  });
}

function isMinuteInPeriod(value: number, start: number, end: number) {
  if (start === end) return true;
  if (start < end) return value >= start && value < end;
  return value >= start || value < end;
}

function parseClockMinutes(value: string) {
  const [hour = "0", minute = "0"] = value.split(":");
  return Number(hour) * 60 + Number(minute);
}

function formatQuarterLabel(minutes: number) {
  const hour = Math.floor(minutes / 60)
    .toString()
    .padStart(2, "0");
  const minute = (minutes % 60).toString().padStart(2, "0");
  return `${hour}:${minute}`;
}

const styles = `
:root {
  color: #e6edf7;
  background: #07111d;
  font-family: Inter, "Microsoft YaHei", system-ui, sans-serif;
  line-height: 1.4;
}
* { box-sizing: border-box; }
html,
body,
#root {
  max-width: 100%;
  overflow-x: hidden;
}
body { margin: 0; min-width: 0; background: #07111d; }
button { font: inherit; }
.appShell {
  max-width: 100vw;
  overflow-x: hidden;
  min-height: 100vh;
  padding: 20px 24px 24px;
  background:
    linear-gradient(180deg, rgba(21, 45, 70, 0.82), rgba(7, 17, 29, 0.96)),
    #07111d;
}
.appHeader {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}
.appHeader h1 {
  margin: 0;
  font-size: 26px;
  letter-spacing: 0;
}
.appHeader p {
  margin: 4px 0 0;
  color: #8fa3bf;
}
.ghostButton {
  border: 1px solid #42617f;
  background: #102236;
  color: #e6edf7;
  padding: 8px 14px;
  border-radius: 6px;
  cursor: pointer;
}
.primaryButton {
  border: 1px solid #33a6d9;
  background: #1178a8;
  color: #ffffff;
  padding: 8px 14px;
  border-radius: 6px;
  cursor: pointer;
}
.ghostButton:disabled,
.primaryButton:disabled {
  cursor: not-allowed;
  opacity: 0.52;
}
.headerActions {
  display: flex;
  align-items: center;
  gap: 10px;
}
.pageSwitch {
  display: inline-grid;
  grid-template-columns: repeat(3, minmax(78px, 1fr));
  gap: 4px;
  padding: 4px;
  border: 1px solid #27415e;
  border-radius: 8px;
  background: #0b1a2a;
}
.pageSwitch button {
  min-width: 0;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: #9fb1c7;
  padding: 7px 8px;
  cursor: pointer;
  white-space: nowrap;
}
.pageSwitch button.active {
  background: #17324f;
  color: #ffffff;
}
.topBar {
  display: grid;
  grid-template-columns: 1.1fr 1.7fr 1fr 1fr 1fr;
  gap: 10px;
  margin-bottom: 12px;
}
.statusItem,
.panel,
.notice,
.emptyState {
  border: 1px solid #1e3550;
  background: rgba(10, 24, 40, 0.88);
  border-radius: 8px;
}
.statusItem {
  min-height: 66px;
  padding: 10px 12px;
}
.statusItem span,
.metric span,
.flowRow small {
  display: block;
  color: #8fa3bf;
  font-size: 12px;
}
.statusItem strong {
  display: block;
  margin-top: 6px;
  font-size: 16px;
  overflow-wrap: anywhere;
}
.statusItem.ok strong { color: #84e0a4; }
.statusItem.warn strong { color: #ffd166; }
.statusItem.muted strong { color: #9fb1c7; }
.notice {
  margin-bottom: 12px;
  padding: 10px 12px;
  color: #dce8f6;
}
.notice.warn { border-color: #806425; color: #ffd166; }
.dashboardGrid {
  min-width: 0;
  display: grid;
  grid-template-columns: 1fr 1.35fr 1fr;
  grid-template-rows: auto auto auto;
  gap: 12px;
}
.dispatchLayout {
  min-width: 0;
  display: grid;
  grid-template-columns: 310px minmax(0, 1fr);
  gap: 12px;
}
.forecastLayout {
  min-width: 0;
  display: grid;
  grid-template-columns: 310px minmax(0, 1fr);
  gap: 12px;
  margin-bottom: 12px;
}
.dispatchDetail {
  min-width: 0;
}
.forecastDetail {
  min-width: 0;
}
.forecastThreeCharts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}
.forecastThreeCharts .panel {
  min-height: 340px;
}
.planListPanel {
  min-height: 620px;
}
.forecastListPanel {
  min-height: 460px;
}
.planList {
  display: grid;
  gap: 10px;
}
.planListItem {
  display: grid;
  gap: 6px;
  width: 100%;
  padding: 12px;
  border: 1px solid #203955;
  border-radius: 6px;
  background: #0c1b2c;
  color: #dce8f6;
  text-align: left;
  cursor: pointer;
}
.planListItem.active {
  border-color: #5fd0ff;
  background: #10243a;
}
.planListItem span,
.planListItem small {
  color: #8fa3bf;
  overflow-wrap: anywhere;
}
.planListItem .ok { color: #84e0a4; }
.planListItem .warn { color: #ffd166; }
.planListItem .muted { color: #9fb1c7; }
.dispatchTopBar {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.forecastTopBar {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.dispatchActions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid #1e3550;
  border-radius: 8px;
  background: rgba(10, 24, 40, 0.88);
}
.dispatchActions div {
  flex: 1;
  min-width: 220px;
}
.dispatchActions p {
  margin: 4px 0 0;
  color: #9fb1c7;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.dispatchGrid {
  min-width: 0;
  grid-template-columns: 0.8fr 1.2fr;
}
.forecastGrid {
  min-width: 0;
  grid-template-columns: 0.8fr 1.2fr;
}
.tariffPanel {
  grid-column: 1 / 3;
  min-height: 0;
}
.tariffSummary {
  margin-bottom: 10px;
  color: #dce8f6;
  overflow-wrap: anywhere;
}
.tariffGrid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.tariffPeriod {
  display: grid;
  gap: 6px;
  min-height: 92px;
  padding: 10px;
  border: 1px solid #203955;
  border-radius: 6px;
  background: #0c1b2c;
}
.tariffPeriod strong {
  font-size: 20px;
  color: #ffffff;
}
.tariffPeriod span,
.tariffPeriod small {
  color: #9fb1c7;
}
.tariff-valley { border-color: #2f8f6b; }
.tariff-flat { border-color: #42617f; }
.tariff-peak { border-color: #a6762b; }
.tariff-sharp { border-color: #a44747; }
.dispatchGrid .timelinePanel,
.forecastGrid .timelinePanel,
.dispatchTablePanel {
  grid-column: 1 / 3;
  min-width: 0;
}
.scenarioPanel {
  min-height: 260px;
}
.scenarioGrid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.scenarioCard {
  display: grid;
  gap: 10px;
  min-height: 168px;
  padding: 12px;
  border: 1px solid #203955;
  border-radius: 6px;
  background: #0c1b2c;
}
.scenarioCard strong,
.scenarioCard span,
.scenarioCard small {
  display: block;
}
.scenarioCard span,
.scenarioCard small,
.scenarioCard p {
  color: #9fb1c7;
}
.scenarioCard p {
  margin: 0;
  overflow-wrap: anywhere;
}
.scenarioCard button {
  align-self: end;
}
.tableScroller {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  border: 1px solid #203955;
  border-radius: 6px;
}
.dispatchTable {
  width: 100%;
  min-width: 1080px;
  border-collapse: collapse;
  font-size: 13px;
}
.dispatchTable th,
.dispatchTable td {
  padding: 9px 10px;
  border-bottom: 1px solid #203247;
  text-align: right;
  white-space: nowrap;
}
.dispatchTable th:first-child,
.dispatchTable td:first-child,
.dispatchTable th:last-child,
.dispatchTable td:last-child {
  text-align: left;
}
.dispatchTable th {
  color: #8fa3bf;
  font-weight: 600;
  background: #0c1b2c;
}
.dispatchTable td {
  color: #dce8f6;
}
.panel {
  min-width: 0;
  padding: 14px;
  min-height: 180px;
}
.panel h2 {
  margin: 0 0 12px;
  font-size: 15px;
  font-weight: 650;
  color: #dce8f6;
}
.metricsPanel { min-height: 260px; }
.flowPanel { min-height: 260px; }
.actionPanel { min-height: 260px; }
.timelinePanel {
  grid-column: 1 / 4;
  min-height: 370px;
}
.benefitPanel { grid-column: 1 / 3; }
.riskPanel { grid-column: 3 / 4; }
.metricGrid,
.benefitGrid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.benefitGrid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.metric {
  min-height: 76px;
  padding: 10px;
  border: 1px solid #203955;
  border-radius: 6px;
  background: #0c1b2c;
}
.metric strong {
  display: inline-block;
  margin-top: 8px;
  font-size: 23px;
  color: #ffffff;
}
.metric small {
  margin-left: 6px;
  color: #8fa3bf;
}
.flowList {
  display: grid;
  gap: 10px;
}
.flowRow {
  display: grid;
  grid-template-columns: 54px 20px 54px 1fr 80px;
  align-items: center;
  gap: 8px;
  padding: 11px 10px;
  border: 1px solid #203955;
  border-radius: 6px;
  background: #0c1b2c;
}
.flowArrow { color: #5fd0ff; text-align: center; }
.flowRow strong { text-align: right; color: #ffffff; }
.flowRow small { text-align: right; }
.actionCard {
  display: grid;
  gap: 8px;
  padding: 12px;
  border: 1px solid #294765;
  border-radius: 6px;
  background: #0c1b2c;
}
.actionCard strong {
  font-size: 28px;
  color: #5fd0ff;
}
.actionCard strong.ok { color: #84e0a4; }
.actionCard strong.warn { color: #ffd166; }
.actionCard strong.muted { color: #5fd0ff; }
.actionCard span,
.actionCard p {
  margin: 0;
  color: #aebdd0;
}
.actionPower {
  font-size: 32px;
  font-weight: 700;
}
.riskList {
  margin: 0;
  padding-left: 18px;
  color: #dce8f6;
}
.riskList li { margin-bottom: 10px; }
.inlineEmpty {
  min-height: 116px;
  display: flex;
  align-items: center;
  padding: 12px;
  border: 1px dashed #36536f;
  border-radius: 6px;
  color: #9fb1c7;
}
.emptyState {
  max-width: 720px;
  padding: 22px;
}
.emptyState h2 { margin: 0 0 8px; }
.emptyState p { color: #aebdd0; }
@media (max-width: 1280px) {
  .appShell { padding: 16px; }
  .topBar { grid-template-columns: repeat(5, minmax(0, 1fr)); }
  .metric strong { font-size: 20px; }
}
@media (max-width: 1040px) {
  .topBar { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .dispatchLayout,
  .forecastLayout { grid-template-columns: 1fr; }
  .forecastThreeCharts { grid-template-columns: 1fr; }
  .planListPanel { min-height: 0; }
  .forecastListPanel { min-height: 0; }
  .dashboardGrid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .scenarioGrid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .timelinePanel,
  .benefitPanel,
  .riskPanel {
    grid-column: 1 / 3;
  }
}
@media (max-width: 680px) {
  .appShell {
    width: 100vw;
    padding: 14px;
  }
  .appHeader {
    align-items: flex-start;
    flex-direction: column;
  }
  .headerActions {
    width: calc(100vw - 28px);
    align-items: stretch;
    flex-direction: column;
  }
  .pageSwitch {
    width: 100%;
    grid-template-columns: 1fr;
  }
  .pageSwitch button { padding: 7px 4px; }
  .ghostButton { width: 100%; }
  .primaryButton { width: 100%; }
  .topBar,
  .dispatchTopBar,
  .forecastTopBar,
  .dashboardGrid,
  .metricGrid,
  .benefitGrid {
    grid-template-columns: 1fr;
  }
  .dispatchActions {
    align-items: stretch;
    flex-direction: column;
  }
  .dispatchActions div { min-width: 0; }
  .dispatchGrid,
  .forecastGrid,
  .scenarioGrid { grid-template-columns: 1fr; }
  .tariffGrid { grid-template-columns: 1fr; }
  .timelinePanel,
  .benefitPanel,
  .riskPanel,
  .tariffPanel,
  .dispatchGrid .timelinePanel,
  .forecastGrid .timelinePanel,
  .dispatchTablePanel {
    grid-column: auto;
  }
  .flowRow {
    grid-template-columns: 48px 18px minmax(48px, 1fr);
  }
  .flowRow strong,
  .flowRow small {
    grid-column: 1 / -1;
    text-align: left;
  }
  .metric strong { font-size: 22px; }
}
`;
