import type {
  Api,
  BenefitTrend,
  ClockState,
  DashboardData,
  DisplaySummary,
  EnergyFlow,
  OptimizationDetail,
  ParkConfiguration,
  ParkOverview,
  StrategyRecommendation,
} from "./types";

const API_BASE = "/api/v1";

interface Envelope<T> {
  request_id: string;
  data?: T | null;
  error?: { code?: string; message?: string } | null;
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`);
  const payload = (await response.json()) as Envelope<T>;
  if (!response.ok || payload.error || payload.data == null) {
    throw new Error(payload.error?.message || `数据请求失败 (${response.status})`);
  }
  return payload.data;
}

export async function loadDashboard(): Promise<DashboardData> {
  const parks = await get<Api["ParkList"]>("/parks");
  const park = parks.items[0];
  if (!park) throw new Error("尚未配置园区");

  const clock = await get<ClockState>("/simulation/clock");
  const day = encodeURIComponent(clock.now.slice(0, 10));
  const parkId = encodeURIComponent(park.id);
  const [configuration, overview, flow, display, benefits, recommendation] =
    await Promise.all([
      get<ParkConfiguration>(`/parks/${parkId}/configuration`),
      get<ParkOverview>(`/parks/${parkId}/overview`),
      get<EnergyFlow>(`/parks/${parkId}/energy-flow`),
      get<DisplaySummary>(`/parks/${parkId}/display-summary?day=${day}`),
      get<BenefitTrend>(`/benefits/trend?park_id=${parkId}&days=30`),
      get<StrategyRecommendation>(`/parks/${parkId}/strategy-recommendation`),
    ]);

  return { clock, configuration, overview, flow, display, benefits, recommendation };
}

export function loadPlan(planId: string): Promise<OptimizationDetail> {
  return get<OptimizationDetail>(`/dispatch-plans/${encodeURIComponent(planId)}`);
}
