import type { components } from "./schema";

export type ClockState = components["schemas"]["ClockState"];
export type Park = components["schemas"]["Park"];
export type ParkList = components["schemas"]["ParkList"];
export type ParkConfiguration = components["schemas"]["ParkConfiguration"];
export type ParkOverview = components["schemas"]["ParkOverview"];
export type EnergyFlow = components["schemas"]["EnergyFlow"];
export type EnergyFlowBranch = components["schemas"]["EnergyFlowBranch"];
export type DisplaySummary = components["schemas"]["DisplaySummary"];
export type DisplaySeriesPoint = components["schemas"]["DisplaySeriesPoint"];
export type EnergyDayAvailability = components["schemas"]["EnergyDayAvailability"];
export type EnergyDaySnapshot = components["schemas"]["EnergyDaySnapshot"];
export type EnergyDayTimelinePoint = components["schemas"]["EnergyDayTimelinePoint"];
export type EnergyDayView = components["schemas"]["EnergyDayView"];
export type BenefitTrend = components["schemas"]["BenefitTrend"];
export type BenefitSummaryResponse = components["schemas"]["BenefitSummaryResponse"];
export type StrategyRecommendation = components["schemas"]["StrategyRecommendation"];
export type StrategyProfileAvailability = components["schemas"]["StrategyProfileAvailability"];
export type OptimizationDetailResponse = components["schemas"]["OptimizationDetailResponse"];
export type DispatchPointResponse = components["schemas"]["DispatchPointResponse"];
export type ForecastRun = components["schemas"]["ForecastRun"];
export type ForecastRunList = components["schemas"]["ForecastRunList"];
export type ForecastRunDetail = components["schemas"]["ForecastRunDetail"];
export type TariffPlan = components["schemas"]["TariffPlan"];
export type TariffPeriod = components["schemas"]["TariffPeriod"];
export type AssetListResponse = components["schemas"]["AssetListResponse"];
export type ObjectiveProfile = components["schemas"]["ObjectiveProfile"];

export interface DynamicTariffPoint {
  ts: string;
  price_yuan_per_kwh: number;
}

export interface DynamicTariff {
  park_id: string;
  day: string;
  interval_minutes: number;
  source: string;
  unit: string;
  points: DynamicTariffPoint[];
}

export type StrategyDayStatus = "HISTORY" | "TODAY" | "FUTURE";

export interface StrategyCurvePoint {
  ts: string;
  value: number | null;
}

export interface StrategyInputCurves {
  actual: StrategyCurvePoint[];
  forecast: StrategyCurvePoint[];
}

export interface StrategyTariffCurves {
  price: StrategyCurvePoint[];
}

export interface StrategyStorageCurves {
  power_actual: StrategyCurvePoint[];
  power_plan: StrategyCurvePoint[];
  soc_actual: StrategyCurvePoint[];
  soc_plan: StrategyCurvePoint[];
}

export interface StrategyDayView {
  park_id: string;
  day: string;
  today: string;
  day_status: StrategyDayStatus;
  cutoff_index: number;
  plan_id: string | null;
  load: StrategyInputCurves;
  pv: StrategyInputCurves;
  tariff: StrategyTariffCurves;
  storage: StrategyStorageCurves;
}

/** 大屏一次性拉取的首屏数据 */
export interface DashboardData {
  clock: ClockState;
  park: Park;
  configuration: ParkConfiguration;
  overview: ParkOverview;
  flow: EnergyFlow;
  display: DisplaySummary;
  benefits: BenefitTrend;
  recommendation: StrategyRecommendation;
  assets: AssetListResponse;
  tariff: TariffPlan;
  dynamicTariff: DynamicTariff;
  forecastRuns: ForecastRunList;
}
