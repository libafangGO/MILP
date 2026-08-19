import type {
  AssetListResponse,
  ClockState,
  DashboardData,
  DisplaySummary,
  DynamicTariff,
  EnergyDayView,
  EnergyFlow,
  BenefitTrend,
  ForecastRunDetail,
  ForecastRunList,
  OptimizationDetailResponse,
  ParkConfiguration,
  ParkList,
  ParkOverview,
  StrategyDayView,
  StrategyRecommendation,
  TariffPlan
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
  const parks = await get<ParkList>("/parks");
  const park = parks.items[0];
  if (!park) throw new Error("尚未配置园区");

  const clock = await get<ClockState>("/simulation/clock");
  const day = encodeURIComponent(clock.now.slice(0, 10));
  const parkId = encodeURIComponent(park.id);

  const [configuration, overview, flow, display, benefits, recommendation, assets, tariff, dynamicTariff, forecastRuns] =
    await Promise.all([
      get<ParkConfiguration>(`/parks/${parkId}/configuration`),
      get<ParkOverview>(`/parks/${parkId}/overview`),
      get<EnergyFlow>(`/parks/${parkId}/energy-flow`),
      get<DisplaySummary>(`/parks/${parkId}/display-summary?day=${day}`),
      get<BenefitTrend>(`/benefits/trend?park_id=${parkId}&days=30`),
      get<StrategyRecommendation>(
        `/parks/${parkId}/strategy-recommendation?day=${encodeURIComponent(addDays(day, 1))}`
      ),
      get<AssetListResponse>(`/assets?park_id=${parkId}`),
      get<TariffPlan>(`/tariffs/current?park_id=${parkId}`),
      get<DynamicTariff>(`/tariffs/dynamic?park_id=${parkId}&day=${day}`),
      get<ForecastRunList>(`/forecasts/runs?park_id=${parkId}`)
    ]);

  return { clock, park, configuration, overview, flow, display, benefits, recommendation, assets, tariff, dynamicTariff, forecastRuns };
}

export function loadPlan(planId: string): Promise<OptimizationDetailResponse> {
  return get<OptimizationDetailResponse>(`/dispatch-plans/${encodeURIComponent(planId)}`);
}

export function loadForecastDetail(runId: string): Promise<ForecastRunDetail> {
  return get<ForecastRunDetail>(`/forecasts/runs/${encodeURIComponent(runId)}`);
}

export function loadStrategyRecommendation(
  parkId: string,
  day?: string
): Promise<StrategyRecommendation> {
  const query = day ? `?day=${encodeURIComponent(day)}` : "";
  return get<StrategyRecommendation>(
    `/parks/${encodeURIComponent(parkId)}/strategy-recommendation${query}`
  );
}

export function loadDynamicTariff(parkId: string, day: string): Promise<DynamicTariff> {
  return get<DynamicTariff>(
    `/tariffs/dynamic?park_id=${encodeURIComponent(parkId)}&day=${encodeURIComponent(day)}`
  );
}

export function loadEnergyDayView(
  parkId: string,
  day: string,
  slot?: string | null
): Promise<EnergyDayView> {
  const query = new URLSearchParams({ day });
  if (slot) query.set("slot", slot);
  return get<EnergyDayView>(
    `/parks/${encodeURIComponent(parkId)}/energy-day-view?${query.toString()}`
  );
}

export function loadStrategyDayView(parkId: string, day: string): Promise<StrategyDayView> {
  return get<StrategyDayView>(
    `/parks/${encodeURIComponent(parkId)}/strategy-day-view?day=${encodeURIComponent(day)}`
  );
}

function addDays(yyyyMmDd: string, days: number): string {
  const [year, month, day] = yyyyMmDd.split("-").map(Number);
  const value = new Date(Date.UTC(year, month - 1, day + days));
  return value.toISOString().slice(0, 10);
}
