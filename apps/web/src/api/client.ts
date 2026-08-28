import type {
  AssetListResponse,
  ClockState,
  DashboardData,
  DisplaySummary,
  DynamicTariff,
  EnergyDayView,
  EnergyStatistics,
  EnergyStatisticsPeriod,
  EnergyFlow,
  BenefitTrend,
  CreateOptimizationRunRequest,
  ForecastRunDetail,
  ForecastRunList,
  OptimizationDetailResponse,
  DeviceParameterVersion,
  ParkConfiguration,
  ParkList,
  ParkOverview,
  StrategyDayView,
  StrategyPointExplanation,
  StrategyRecommendation,
  TariffPlan,
  UpdateDeviceParametersRequest
} from "./types";

const API_BASE = "/api/v1";

interface Envelope<T> {
  request_id: string;
  data?: T | null;
  error?: { code?: string; message?: string } | null;
}

type ApiErrorBody = Envelope<unknown> & {
  detail?: string | Array<{ msg?: string }>;
};

const apiErrorMessage = (payload: ApiErrorBody, status: number): string => {
  if (payload.error?.message) return payload.error.message;
  if (typeof payload.detail === "string") return payload.detail;
  if (Array.isArray(payload.detail)) {
    const messages = payload.detail
      .map((item) => item.msg)
      .filter((message): message is string => Boolean(message));
    if (messages.length > 0) return messages.join("；");
  }
  return `请求失败 (${status})`;
};

async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`);
  const payload = (await response.json()) as ApiErrorBody;
  if (!response.ok || payload.error || payload.data == null) {
    throw new Error(apiErrorMessage(payload, response.status));
  }
  return payload.data as T;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  });
  const payload = (await response.json()) as ApiErrorBody;
  if (!response.ok || payload.error || payload.data == null) {
    throw new Error(apiErrorMessage(payload, response.status));
  }
  return payload.data as T;
}

async function put<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  });
  const payload = (await response.json()) as ApiErrorBody;
  if (!response.ok || payload.error || payload.data == null) {
    throw new Error(apiErrorMessage(payload, response.status));
  }
  return payload.data as T;
}

export async function loadDashboard(): Promise<DashboardData> {
  const parks = await get<ParkList>("/parks");
  const park = parks.items[0];
  if (!park) throw new Error("尚未配置园区");

  const clock = await get<ClockState>("/simulation/clock");
  const day = encodeURIComponent(clock.now.slice(0, 10));
  const parkId = encodeURIComponent(park.id);

  const [configuration, overview, flow, display, benefits, recommendation, assets, tariff, dynamicTariff, forecastRuns, energyDay, strategyDay] =
    await Promise.all([
      get<ParkConfiguration>(`/parks/${parkId}/configuration`),
      get<ParkOverview>(`/parks/${parkId}/overview`),
      get<EnergyFlow>(`/parks/${parkId}/energy-flow`),
      get<DisplaySummary>(`/parks/${parkId}/display-summary?day=${day}`),
      get<BenefitTrend>(`/benefits/trend?park_id=${parkId}&days=370`),
      get<StrategyRecommendation>(
        `/parks/${parkId}/strategy-recommendation?day=${encodeURIComponent(addDays(day, 1))}`
      ),
      get<AssetListResponse>(`/assets?park_id=${parkId}`),
      get<TariffPlan>(`/tariffs/current?park_id=${parkId}`),
      get<DynamicTariff>(`/tariffs/dynamic?park_id=${parkId}&day=${day}`),
      get<ForecastRunList>(`/forecasts/runs?park_id=${parkId}&purpose=DAY_AHEAD`),
      loadEnergyDayView(park.id, clock.now.slice(0, 10)).catch(() => null),
      loadStrategyDayView(park.id, clock.now.slice(0, 10)).catch(() => null)
    ]);

  return {
    clock,
    park,
    configuration,
    overview,
    flow,
    display,
    benefits,
    recommendation,
    assets,
    tariff,
    dynamicTariff,
    forecastRuns,
    energyDay,
    strategyDay,
    energyStatistics: {
      day: null,
      month: null,
      quarter: null
    },
    energyStatisticsHistory: {
      day: [],
      month: [],
      quarter: []
    }
  };
}

export async function loadDashboardStatistics(
  parkId: string,
  anchor: string
): Promise<Pick<DashboardData, "energyStatistics" | "energyStatisticsHistory">> {
  const [day, month, quarter] = await Promise.all([
    loadEnergyStatisticsHistory(parkId, "day", anchor, 15),
    loadEnergyStatisticsHistory(parkId, "month", anchor, 3),
    loadEnergyStatisticsHistory(parkId, "quarter", anchor, 4)
  ]);
  return {
    energyStatistics: {
      day: day[day.length - 1] ?? null,
      month: month[month.length - 1] ?? null,
      quarter: quarter[quarter.length - 1] ?? null
    },
    energyStatisticsHistory: { day, month, quarter }
  };
}

export function loadPlan(planId: string): Promise<OptimizationDetailResponse> {
  return get<OptimizationDetailResponse>(`/dispatch-plans/${encodeURIComponent(planId)}`);
}

export function createOptimizationRun(
  payload: CreateOptimizationRunRequest
): Promise<OptimizationDetailResponse> {
  return post<OptimizationDetailResponse>("/optimization/runs", payload);
}

export function updateDeviceParameters(
  parkId: string,
  payload: UpdateDeviceParametersRequest
): Promise<DeviceParameterVersion> {
  return put<DeviceParameterVersion>(`/parks/${parkId}/device-parameters`, payload);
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

export function loadStrategyDayView(
  parkId: string,
  day: string,
  planId?: string
): Promise<StrategyDayView> {
  const query = new URLSearchParams({ day });
  if (planId) query.set("plan_id", planId);
  return get<StrategyDayView>(
    `/parks/${encodeURIComponent(parkId)}/strategy-day-view?${query.toString()}`
  );
}

export function loadEnergyStatistics(
  parkId: string,
  period: EnergyStatisticsPeriod,
  anchor: string
): Promise<EnergyStatistics> {
  const query = new URLSearchParams({ period, anchor });
  return get<EnergyStatistics>(
    `/parks/${encodeURIComponent(parkId)}/energy-statistics?${query.toString()}`
  );
}

export const statisticsAnchors = (
  period: EnergyStatisticsPeriod,
  anchor: string,
  count: number
): string[] => {
  if (count <= 0) return [];
  if (period === "day") {
    return Array.from({ length: count }, (_, index) => addDays(anchor, index - count + 1));
  }

  const year = Number(anchor.slice(0, 4));
  const month = Number(anchor.slice(5, 7));
  const firstMonth = period === "month"
    ? month
    : Math.floor((month - 1) / 3) * 3 + 1;
  const step = period === "month" ? 1 : 3;
  const firstAnchor = `${year}-${String(firstMonth).padStart(2, "0")}-01`;
  return Array.from({ length: count }, (_, index) => addMonths(firstAnchor, index * step - (count - 1) * step));
};

export async function loadEnergyStatisticsHistory(
  parkId: string,
  period: EnergyStatisticsPeriod,
  anchor: string,
  count: number
): Promise<EnergyStatistics[]> {
  const results = await Promise.all(
    statisticsAnchors(period, anchor, count).map(async (periodAnchor) => {
      try {
        return await loadEnergyStatistics(parkId, period, periodAnchor);
      } catch {
        return null;
      }
    })
  );
  return results.filter((item): item is EnergyStatistics => item !== null);
}

export function loadStrategyPointExplanation(
  parkId: string,
  day: string,
  slot: string,
  planId: string
): Promise<StrategyPointExplanation> {
  const query = new URLSearchParams({ day, slot, plan_id: planId });
  return get<StrategyPointExplanation>(
    `/parks/${encodeURIComponent(parkId)}/strategy-point-explanation?${query.toString()}`
  );
}

function addDays(yyyyMmDd: string, days: number): string {
  const [year, month, day] = yyyyMmDd.split("-").map(Number);
  const value = new Date(Date.UTC(year, month - 1, day + days));
  return value.toISOString().slice(0, 10);
}

function addMonths(yyyyMmDd: string, months: number): string {
  const year = Number(yyyyMmDd.slice(0, 4));
  const month = Number(yyyyMmDd.slice(5, 7));
  const index = year * 12 + month - 1 + months;
  const nextYear = Math.floor(index / 12);
  const nextMonth = (index % 12) + 1;
  return `${nextYear}-${String(nextMonth).padStart(2, "0")}-01`;
}
