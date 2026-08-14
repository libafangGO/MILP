import type { components } from "./schema";

export type Api = components["schemas"];
export type ClockState = Api["ClockState"];
export type Park = Api["Park"];
export type ParkConfiguration = Api["ParkConfiguration"];
export type ParkOverview = Api["ParkOverview"];
export type EnergyFlow = Api["EnergyFlow"];
export type DisplaySummary = Api["DisplaySummary"];
export type BenefitTrend = Api["BenefitTrend"];
export type StrategyRecommendation = Api["StrategyRecommendation"];
export type OptimizationDetail = Api["OptimizationDetailResponse"];
export type ObjectiveProfile = Api["ObjectiveProfile"];

export interface DashboardData {
  clock: ClockState;
  configuration: ParkConfiguration;
  overview: ParkOverview;
  flow: EnergyFlow;
  display: DisplaySummary;
  benefits: BenefitTrend;
  recommendation: StrategyRecommendation;
}
