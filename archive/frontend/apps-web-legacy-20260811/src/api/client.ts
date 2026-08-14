/** 统一响应封装，对应 docs/03 §5.1。 */
export interface Envelope<T> {
  request_id: string;
  data: T | null;
  error: { code: string; message: string; details: Record<string, unknown> } | null;
}

export type ClockMode = "REAL" | "FIXED" | "SIMULATION";

export interface ClockState {
  mode: ClockMode;
  now: string;
  speed: number;
  is_running: boolean;
  interval_minutes: number;
}

export interface ParkOverview {
  park_id: string;
  sim_time: string;
  latest_plan_id: string | null;
  load_kw: number;
  pv_kw: number;
  grid_import_kw: number;
  grid_export_kw: number;
  soc_percent: number;
  net_benefit_yuan: number | null;
  data_freshness_seconds: number | null;
  risk_notes: string[];
}

export interface EnergyFlowBranch {
  id: string;
  from_node: string;
  to_node: string;
  power_kw: number;
  direction: string;
}

export interface EnergyFlow {
  park_id: string;
  branches: EnergyFlowBranch[];
}

export interface BenefitSummary {
  plan_id: string;
  park_id: string;
  period_start: string;
  baseline_cost_yuan: number;
  optimized_cost_yuan: number;
  energy_cost_yuan: number;
  export_revenue_yuan: number;
  gross_benefit_yuan: number;
  degradation_cost_yuan: number;
  net_benefit_yuan: number;
  throughput_kwh: number;
  equivalent_cycles: number;
  calculation_note: string;
}

export interface DispatchPoint {
  time: string;
  charge_kw: number;
  discharge_kw: number;
  storage_power_kw: number;
  planned_soc_percent: number;
  grid_import_kw: number;
  grid_export_kw: number;
  reason_codes: string[];
  marginal_benefit_yuan: number;
}

export interface DispatchPlanDetail {
  run_id: string;
  snapshot_id: string;
  plan_id: string;
  park_id: string;
  plan_date: string;
  version: number;
  status: string;
  plan_status: string;
  solver: string;
  gap: number | null;
  solve_seconds: number;
  summary: Omit<BenefitSummary, "plan_id" | "park_id" | "period_start" | "calculation_note">;
  points: DispatchPoint[];
}

export interface DispatchPlanList {
  items: DispatchPlanDetail[];
  total: number;
}

export interface ForecastRun {
  id: string;
  park_id: string;
  target: "LOAD" | "PV" | "PRICE";
  issue_time: string;
  horizon_start: string;
  horizon_end: string;
  interval_minutes: number;
  model_name: string;
  model_version: string;
  baseline_model: string;
  status: string;
  metrics: Record<string, number>;
  metrics_baseline: Record<string, number>;
  created_at: string;
}

export interface ForecastPoint {
  ts: string;
  p50: number;
  p10: number | null;
  p90: number | null;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  confidence_score: number;
}

export interface ForecastRunDetail {
  run: ForecastRun;
  points: ForecastPoint[];
}

export interface ForecastRunList {
  items: ForecastRun[];
  total: number;
}

export interface Scenario {
  id: string;
  name: string;
  description: string;
  is_builtin: boolean;
  seed: number;
  parameters: Record<string, unknown>;
  version: number;
  created_from: string | null;
}

export interface ScenarioList {
  items: Scenario[];
  total: number;
}

export interface RunScenarioResult {
  scenario_id: string;
  start_date: string;
  days: number;
  generated_points: number;
  accepted_points: number;
  fingerprint: string;
}

export interface ScenarioRunSummary extends RunScenarioResult {}

export interface DayAheadWorkflowResult {
  park_id: string;
  plan_date: string;
  scenario_id?: string;
  scenario: ScenarioRunSummary;
  load_forecast_run_id: string;
  pv_forecast_run_id: string;
  optimization_run_id: string;
  plan_id: string;
  plan_status: string;
  point_count: number;
  execution_point_count: number;
  net_benefit_yuan: number;
  run_days: number;
  days: DayAheadWorkflowDayResult[];
}

export interface DayAheadWorkflowDayResult {
  park_id: string;
  plan_date: string;
  scenario: ScenarioRunSummary;
  load_forecast_run_id: string;
  pv_forecast_run_id: string;
  optimization_run_id: string;
  plan_id: string;
  plan_status: string;
  point_count: number;
  execution_point_count: number;
  net_benefit_yuan: number;
}

export type TariffLabel = "VALLEY" | "FLAT" | "PEAK" | "SHARP";

export interface TariffPeriod {
  plan_id: string;
  label: TariffLabel;
  start_time: string;
  end_time: string;
  price_yuan_per_kwh: number;
  season: string | null;
}

export interface TariffPlan {
  id: string;
  park_id: string;
  name: string;
  export_price_yuan_per_kwh: number;
  is_demo: boolean;
  effective_from: string;
  effective_to: string | null;
  source: string;
  periods: TariffPeriod[];
}

const BASE = "/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  const body = (await response.json()) as Envelope<T>;
  if (!response.ok || body.error) {
    throw new Error(body.error?.message ?? `请求失败：${response.status}`);
  }
  if (body.data === null) {
    throw new Error("响应缺少 data 字段");
  }
  return body.data;
}

export const api = {
  clockState: () => request<ClockState>("/simulation/clock"),
  stepClock: (steps: number) =>
    request<ClockState>("/simulation/clock:control", {
      method: "POST",
      body: JSON.stringify({ action: "STEP", steps }),
    }),
  overview: (parkId: string) => request<ParkOverview>(`/parks/${parkId}/overview`),
  energyFlow: (parkId: string) => request<EnergyFlow>(`/parks/${parkId}/energy-flow`),
  benefitSummary: (parkId: string) =>
    request<BenefitSummary>(`/benefits/summary?park_id=${encodeURIComponent(parkId)}`),
  dispatchPlans: (parkId: string) =>
    request<DispatchPlanList>(`/dispatch-plans?park_id=${encodeURIComponent(parkId)}`),
  dispatchPlan: (planId: string) => request<DispatchPlanDetail>(`/dispatch-plans/${planId}`),
  publishDispatchPlan: (planId: string) =>
    request<DispatchPlanDetail>(`/dispatch-plans/${planId}:publish`, { method: "POST" }),
  recalculateDispatchPlan: (planId: string) =>
    request<DispatchPlanDetail>(`/dispatch-plans/${planId}:recalculate`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  forecastRuns: (parkId: string) =>
    request<ForecastRunList>(`/forecasts/runs?park_id=${encodeURIComponent(parkId)}`),
  forecastRun: (runId: string) => request<ForecastRunDetail>(`/forecasts/runs/${runId}`),
  scenarios: () => request<ScenarioList>("/scenarios"),
  runScenario: (scenarioId: string, startDate: string, days = 1) =>
    request<RunScenarioResult>(`/scenarios/${scenarioId}:run`, {
      method: "POST",
      body: JSON.stringify({ start_date: startDate, days }),
    }),
  runDayAheadWorkflow: (parkId: string, scenarioId: string, planDate: string) =>
    request<DayAheadWorkflowResult>("/workflows/day-ahead/run", {
      method: "POST",
      body: JSON.stringify({
        park_id: parkId,
        scenario_id: scenarioId,
        plan_date: planDate,
        run_days: 1,
      }),
    }),
  currentTariff: (parkId: string, onDate?: string) =>
    request<TariffPlan>(
      `/tariffs/current?park_id=${encodeURIComponent(parkId)}${
        onDate ? `&on_date=${encodeURIComponent(onDate)}` : ""
      }`,
    ),
};
