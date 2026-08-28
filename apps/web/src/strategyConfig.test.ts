import { describe, expect, it } from "vitest";
import {
  createStrategyConfig,
  strategyOptimizationFields,
  validateStrategyConfig
} from "./strategyConfig";
import { dynamicTariffConversionFormula } from "./tariff";
import { curveHeaderClassName } from "./strategyLayout";
import { gridPowerSeriesForDay } from "./gridPower";

describe("strategy configuration", () => {
  it("uses signed planned grid power for a future strategy day", () => {
    const series = gridPowerSeriesForDay(
      "FUTURE",
      [{ ts: "2026-08-22T00:00:00+02:00", value: null }],
      [{ ts: "2026-08-22T00:00:00+02:00", value: 1200 }],
      [{ ts: "2026-08-22T00:00:00+02:00", value: 200 }]
    );

    expect(series.label).toBe("计划电网功率（正购电/负上网）");
    expect(series.points).toEqual([{ ts: "2026-08-22T00:00:00+02:00", value: 1000 }]);
  });

  it("uses one right-aligned header layout for every input curve", () => {
    expect(curveHeaderClassName).toBe("forecast-head curve-head");
  });

  it("discloses the ENTSO-E to CNY conversion beside the tariff curve", () => {
    expect(dynamicTariffConversionFormula).toBe("ENTSO-E EUR/MWh ÷ 1000 × 7.80 = 元/kWh");
  });

  it("requires at least one demand or capacity setting", () => {
    const config = createStrategyConfig("DEMAND_CAPACITY_CONTROL");

    expect(validateStrategyConfig(config)).toBe("请启用需量或容量控制");
  });

  it("requires both demand and capacity controls for comprehensive value", () => {
    const config = createStrategyConfig("COMPREHENSIVE_VALUE");
    config.enable_grid_import_cap = false;

    expect(validateStrategyConfig(config)).toBe("综合价值策略必须同时启用需量和容量控制");
  });

  it("rejects a DR target that exceeds its available window energy", () => {
    const config = createStrategyConfig("DEMAND_RESPONSE");
    config.dr_start_time = "18:00";
    config.dr_end_time = "19:00";
    config.dr_max_kw = 180;
    config.dr_energy_kwh = 181;
    config.dr_execution_cost_yuan_per_kwh = 0.65;

    expect(validateStrategyConfig(config)).toBe("目标电量不能超过响应时段可提供的最大电量");
  });

  it("builds comprehensive optimization fields from all enabled settings", () => {
    const config = createStrategyConfig("COMPREHENSIVE_VALUE");
    config.enable_demand_charge = true;
    config.demand_price_yuan_per_kw_day = 2;
    config.enable_grid_import_cap = true;
    config.grid_import_cap_kw = 1200;
    config.dr_start_time = "18:00";
    config.dr_end_time = "21:00";
    config.dr_max_kw = 180;
    config.dr_energy_kwh = 360;
    config.dr_execution_cost_yuan_per_kwh = 0.65;

    expect(strategyOptimizationFields(config)).toMatchObject({
      objective_profile: "COMPREHENSIVE_VALUE",
      terminal_soc_policy: "EQUAL_INITIAL",
      grid_import_cap_kw: 1200,
      demand_price_yuan_per_kw_day: 2,
      dr_start_time: "18:00",
      dr_end_time: "21:00",
      dr_max_kw: 180,
      dr_energy_kwh: 360,
      dr_execution_cost_yuan_per_kwh: 0.65
    });
  });

  it("uses the park grid capacity as the safe comprehensive cap default", () => {
    const config = createStrategyConfig("COMPREHENSIVE_VALUE", 50, 6000);

    expect(config.grid_import_cap_kw).toBe(6000);
  });

  it("uses an independent economic plan as the DR baseline", () => {
    const config = createStrategyConfig("DEMAND_RESPONSE");

    expect(strategyOptimizationFields(config, "plan_economic_reference")).toMatchObject({
      dr_baseline_source: "REFERENCE_PLAN",
      dr_reference_plan_id: "plan_economic_reference",
      is_dr_reference: false
    });
  });

  it("marks economic plans as eligible DR reference plans", () => {
    expect(strategyOptimizationFields(createStrategyConfig("ECONOMIC_OPTIMAL"))).toMatchObject({
      dr_baseline_source: null,
      dr_reference_plan_id: null,
      is_dr_reference: true
    });
  });
});
