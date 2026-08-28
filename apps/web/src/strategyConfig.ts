import type { ObjectiveProfile } from "./api/types";

export interface StrategyConfiguration {
  objective_profile: ObjectiveProfile;
  initial_soc_percent: number;
  enable_demand_charge: boolean;
  demand_price_yuan_per_kw_day: number;
  enable_grid_import_cap: boolean;
  grid_import_cap_kw: number;
  dr_start_time: string;
  dr_end_time: string;
  dr_max_kw: number;
  dr_energy_kwh: number;
  dr_execution_cost_yuan_per_kwh: number;
}

export interface StrategyOptimizationFields {
  objective_profile: ObjectiveProfile;
  terminal_soc_policy: "EQUAL_INITIAL";
  terminal_soc_tolerance_percent: number;
  initial_soc_percent: number;
  grid_import_cap_kw: number | null;
  demand_price_yuan_per_kw_day: number | null;
  dr_start_time: string | null;
  dr_end_time: string | null;
  dr_max_kw: number | null;
  dr_energy_kwh: number | null;
  dr_execution_cost_yuan_per_kwh: number | null;
  dr_baseline_source: "REFERENCE_PLAN" | null;
  dr_reference_plan_id: string | null;
  is_dr_reference: boolean;
}

export const createStrategyConfig = (
  objectiveProfile: ObjectiveProfile,
  initialSocPercent = 50,
  gridImportCapKw = 6000
): StrategyConfiguration => ({
  objective_profile: objectiveProfile,
  initial_soc_percent: initialSocPercent,
  enable_demand_charge: objectiveProfile === "COMPREHENSIVE_VALUE",
  demand_price_yuan_per_kw_day: 2,
  enable_grid_import_cap: objectiveProfile === "COMPREHENSIVE_VALUE",
  grid_import_cap_kw: gridImportCapKw,
  dr_start_time: "18:00",
  dr_end_time: "21:00",
  dr_max_kw: 180,
  dr_energy_kwh: 360,
  dr_execution_cost_yuan_per_kwh: 0.65
});

export const validateStrategyConfig = (config: StrategyConfiguration, gridCapacityKw = Infinity): string | null => {
  if (config.objective_profile === "DEMAND_CAPACITY_CONTROL" && !config.enable_demand_charge && !config.enable_grid_import_cap) {
    return "请启用需量或容量控制";
  }
  if (config.objective_profile === "COMPREHENSIVE_VALUE" && (!config.enable_demand_charge || !config.enable_grid_import_cap)) {
    return "综合价值策略必须同时启用需量和容量控制";
  }
  if (config.enable_grid_import_cap && config.grid_import_cap_kw > gridCapacityKw) return "购电峰值上限不得超过并网容量";
  if (config.objective_profile === "DEMAND_RESPONSE" || config.objective_profile === "COMPREHENSIVE_VALUE") {
    return validateDemandResponse(config);
  }
  return null;
};

export const strategyOptimizationFields = (
  config: StrategyConfiguration,
  drReferencePlanId: string | null = null
): StrategyOptimizationFields => {
  const hasDemandCapacity = config.objective_profile === "DEMAND_CAPACITY_CONTROL" || config.objective_profile === "COMPREHENSIVE_VALUE";
  const hasDemandResponse = config.objective_profile === "DEMAND_RESPONSE" || config.objective_profile === "COMPREHENSIVE_VALUE";
  return {
    objective_profile: config.objective_profile,
    terminal_soc_policy: "EQUAL_INITIAL",
    terminal_soc_tolerance_percent: 1,
    initial_soc_percent: config.initial_soc_percent,
    grid_import_cap_kw: hasDemandCapacity && config.enable_grid_import_cap ? config.grid_import_cap_kw : null,
    demand_price_yuan_per_kw_day: hasDemandCapacity && config.enable_demand_charge ? config.demand_price_yuan_per_kw_day : null,
    dr_start_time: hasDemandResponse ? config.dr_start_time : null,
    dr_end_time: hasDemandResponse ? config.dr_end_time : null,
    dr_max_kw: hasDemandResponse ? config.dr_max_kw : null,
    dr_energy_kwh: hasDemandResponse ? config.dr_energy_kwh : null,
    dr_execution_cost_yuan_per_kwh: hasDemandResponse ? config.dr_execution_cost_yuan_per_kwh : null,
    dr_baseline_source: hasDemandResponse && drReferencePlanId ? "REFERENCE_PLAN" : null,
    dr_reference_plan_id: hasDemandResponse ? drReferencePlanId : null,
    is_dr_reference: config.objective_profile === "ECONOMIC_OPTIMAL",
  };
};

const validateDemandResponse = (config: StrategyConfiguration): string | null => {
  const start = minutesOfDay(config.dr_start_time);
  const end = minutesOfDay(config.dr_end_time);
  if (start == null || end == null || end <= start) return "需求响应结束时间必须晚于开始时间";
  if (config.dr_max_kw <= 0 || config.dr_energy_kwh <= 0 || config.dr_execution_cost_yuan_per_kwh < 0) {
    return "需求响应功率、目标电量和成本必须有效";
  }
  if (config.dr_energy_kwh > config.dr_max_kw * (end - start) / 60) {
    return "目标电量不能超过响应时段可提供的最大电量";
  }
  return null;
};

const minutesOfDay = (value: string): number | null => {
  const matched = /^(\d{2}):(\d{2})$/.exec(value);
  if (!matched) return null;
  const hour = Number(matched[1]);
  const minute = Number(matched[2]);
  return hour <= 23 && minute <= 59 ? hour * 60 + minute : null;
};
