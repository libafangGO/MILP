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
export type CreateOptimizationRunRequest = components["schemas"]["CreateOptimizationRunRequest"];
export type DrBaselineSource = components["schemas"]["DrBaselineSource"];

export type DemandResponseBaselineRequest =
  | {
      dr_baseline_source: "EXTERNAL";
      dr_baseline_grid_import_kw: number[];
      dr_reference_plan_id?: never;
    }
  | {
      dr_baseline_source: "REFERENCE_PLAN";
      dr_baseline_grid_import_kw?: never;
      dr_reference_plan_id: string;
    };
export type DispatchPointResponse = components["schemas"]["DispatchPointResponse"];
export type ForecastRun = components["schemas"]["ForecastRun"];
export type ForecastRunList = components["schemas"]["ForecastRunList"];
export type ForecastRunDetail = components["schemas"]["ForecastRunDetail"];
export type TariffPlan = components["schemas"]["TariffPlan"];
export type TariffPeriod = components["schemas"]["TariffPeriod"];
export type AssetListResponse = components["schemas"]["AssetListResponse"];
export type ObjectiveProfile = components["schemas"]["ObjectiveProfile"];
export type GridConnection = components["schemas"]["GridConnection"];
export type StorageSpec = components["schemas"]["StorageSpec"];

export type EnergyStatisticsPeriod = "day" | "month" | "quarter";

export interface EnergyStatistics {
  park_id: string;
  period: EnergyStatisticsPeriod;
  period_start: string;
  period_end: string;
  as_of: string;
  source: "TELEMETRY_AGGREGATION";
  energy: {
    load_kwh: number;
    pv_generation_kwh: number;
    grid_import_kwh: number;
    grid_export_kwh: number;
    storage_charge_kwh: number;
    storage_discharge_kwh: number;
  };
}

export interface DeviceParameterVersion {
  id: string;
  park_id: string;
  version: number;
  effective_from: string;
  created_at: string;
  storage_spec: StorageSpec;
  grid_connection: GridConnection;
}

export interface UpdateDeviceParametersRequest {
  storage_spec: StorageSpec;
  grid_connection: GridConnection;
  effective_from?: string;
}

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

export interface StrategyGridCurves {
  power_actual: StrategyCurvePoint[];
  import_actual: StrategyCurvePoint[];
  import_plan: StrategyCurvePoint[];
  export_actual: StrategyCurvePoint[];
  export_plan: StrategyCurvePoint[];
}

export interface StrategyStorageCurves {
  power_actual: StrategyCurvePoint[];
  power_plan: StrategyCurvePoint[];
  soc_actual: StrategyCurvePoint[];
  soc_plan: StrategyCurvePoint[];
  execution: StrategyExecutionPoint[];
}

export interface StrategyExecutionPoint {
  ts: string;
  planned_kw: number;
  executed_kw: number;
  status: string;
  reason_codes: string[];
  commitment_deviation_kw: number;
  terminal_soc_deviation_percent: number;
}

export interface StrategyDayView {
  park_id: string;
  day: string;
  today: string;
  day_status: StrategyDayStatus;
  cutoff_index: number;
  plan_id: string | null;
  plan_version: number | null;
  snapshot_id: string | null;
  intraday_run_id?: string | null;
  intraday_issue_time?: string | null;
  intraday_data_cutoff_time?: string | null;
  intraday_status?: string | null;
  intraday_storage_power_kw?: Array<number | null>;
  intraday_storage_soc_percent?: Array<number | null>;
  intraday_grid_power_kw?: Array<number | null>;
  execution_source?: "SIMULATED_INTRADAY_REPLAY" | "EXECUTION_RECORD" | "UNAVAILABLE";
  request_source?: Array<"INTRADAY_MILP" | "DAY_AHEAD_FALLBACK" | null>;
  request_execution_deviation_kw?: Array<number | null>;
  load: StrategyInputCurves;
  pv: StrategyInputCurves;
  tariff: StrategyTariffCurves;
  storage: StrategyStorageCurves;
  grid: StrategyGridCurves;
}

export type StrategyPointAction = "CHARGE" | "DISCHARGE" | "IDLE";

export interface StrategyReasonEvidence {
  label: string;
  value: number;
  unit: "kW" | "%" | "元/kWh";
}

export interface StrategyReasonDetail {
  code: string;
  title: string;
  description: string;
  priority: number;
  evidence: StrategyReasonEvidence[];
}

export interface StrategyDayAheadExplanation {
  available: true;
  action: StrategyPointAction;
  forecast_load_kw: number;
  forecast_pv_kw: number;
  tariff_price_yuan_per_kwh: number;
  storage_power_kw: number;
  planned_soc_start_percent: number;
  planned_soc_end_percent: number;
  grid_import_kw: number;
  grid_export_kw: number;
  pv_curtail_kw: number;
  primary_reason: StrategyReasonDetail;
  secondary_reasons: StrategyReasonDetail[];
}

export interface StrategyExplanationLayer {
  level: 1 | 2 | 3 | 4;
  code: string;
  title: string;
}

export type StrategyExecutionAvailabilityReason =
  | "PENDING"
  | "NO_PERSISTED_EVIDENCE"
  | "PLAN_FOLLOW_COMPATIBILITY"
  | null;

export interface StrategyExecutionExplanation {
  available: boolean;
  availability_reason: StrategyExecutionAvailabilityReason;
  source: "ACTUAL_EXECUTION_REPLAY" | "PLAN_FOLLOW_COMPATIBILITY" | "LEGACY_UNKNOWN";
  action: StrategyPointAction | null;
  actual_load_kw: number | null;
  actual_pv_kw: number | null;
  actual_net_load_kw: number | null;
  requested_storage_kw: number | null;
  executed_storage_kw: number | null;
  executed_soc_start_percent: number | null;
  executed_soc_end_percent: number | null;
  actual_grid_import_kw: number | null;
  actual_grid_export_kw: number | null;
  storage_deviation_kw: number | null;
  grid_deviation_kw: number | null;
  physical_min_kw: number | null;
  physical_max_kw: number | null;
  terminal_min_kw: number | null;
  terminal_max_kw: number | null;
  business_target_deviation_kw: number | null;
  baseline_layer: StrategyExplanationLayer;
  adjustment_trigger_layer: StrategyExplanationLayer | null;
  final_limiting_layer: StrategyExplanationLayer | null;
  active_layers: StrategyExplanationLayer[];
  execution_mode: string | null;
  status: string | null;
  primary_reason: StrategyReasonDetail | null;
  secondary_reasons: StrategyReasonDetail[];
}

export interface StrategyPointExplanation {
  park_id: string;
  plan_id: string;
  plan_version: number;
  snapshot_id: string;
  day: string;
  slot_start: string;
  slot_end: string;
  interval_index: number;
  day_status: StrategyDayStatus;
  selection_state: "EXECUTED" | "PENDING";
  day_ahead: StrategyDayAheadExplanation;
  execution: StrategyExecutionExplanation;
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
  energyDay: EnergyDayView | null;
  strategyDay: StrategyDayView | null;
  energyStatistics: Record<EnergyStatisticsPeriod, EnergyStatistics | null>;
  energyStatisticsHistory: Record<EnergyStatisticsPeriod, EnergyStatistics[]>;
}
