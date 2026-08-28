import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { FlowParticle, FlowScene } from "./App";
import {
  aggregateBenefitTrend,
  dashboardTabs,
  dayAxisTick,
  flowAnimationForBranch,
  flowPaths,
  getDashboardTab,
  overviewStatisticTabs,
  planToWindows,
  realtimePowerResolutionLabel,
  storageSignedPower,
  tariffToAreaSeries,
  tariffToPriceSeries,
  tariffToSegments,
  strategyTimeLabelOf
} from "./isolarModel";
import type { BenefitTrend, DashboardData, DispatchPointResponse, TariffPeriod } from "./api/types";

describe("dashboard tabs", () => {
  it("defines the three large-screen tabs", () => {
    expect(dashboardTabs.map((tab) => tab.id)).toEqual(["overview", "energy", "strategy"]);
    expect(dashboardTabs.map((tab) => tab.label)).toEqual(["概览", "能源", "策略"]);
  });

  it("uses overview as the safe fallback tab", () => {
    expect(getDashboardTab("overview").label).toBe("概览");
    expect(getDashboardTab("missing").id).toBe("overview");
  });

  it("defines overview statistic modes and realtime power resolution label", () => {
    expect([...overviewStatisticTabs]).toEqual(["日", "月", "季度"]);
    expect(realtimePowerResolutionLabel).toBe("实时 · 15min");
  });
});

describe("energy flow paths", () => {
  it("keeps the rounded trunk plus straight pv and load branches while tuning the ground route", () => {
    expect(flowPaths.map((path) => path.id)).toEqual(["grid-bus", "pv-bus", "bus-load"]);
    expect(flowPaths[0].d).not.toMatch(/[CSTAHVZ]/);
    expect(flowPaths[0].d.match(/Q/g)).toHaveLength(2);
    expect(flowPaths.slice(1).every((path) => path.d.split("L").length === 2)).toBe(true);
  });
});

describe("energy flow animation", () => {
  it("does not render a fixed SOC label beside the storage cabinet", () => {
    const markup = renderToStaticMarkup(createElement(FlowScene, {
      data: { flow: { park_id: "park_demo_001", branches: [] }, overview: { soc_percent: 50 } } as unknown as DashboardData
    }));

    expect(markup).not.toContain("soc-label");
  });

  it("renders a moving circular particle instead of a beam", () => {
    const markup = renderToStaticMarkup(createElement("svg", null, createElement(FlowParticle, {
      animation: { pathId: "grid-bus", path: "M0 0 L100 0", reverse: false, durationSeconds: 2.5, particleCount: 1 },
      branchId: "grid_to_bus",
      index: 0
    })));

    expect(markup).toContain('class="flow-particle"');
    expect(markup).toContain('r="3.2"');
    expect(markup).not.toContain("flow-beam");
  });

  it("moves each active branch in its actual source-to-target direction", () => {
    expect(flowAnimationForBranch({ id: "pv_to_bus", from_node: "pv", to_node: "bus", power_kw: 240, direction: "OUT" }))
      .toMatchObject({ pathId: "pv-bus", reverse: false });
    expect(flowAnimationForBranch({ id: "bus_to_load", from_node: "bus", to_node: "load", power_kw: 680, direction: "LOAD" }))
      .toMatchObject({ pathId: "bus-load", reverse: false });
    expect(flowAnimationForBranch({ id: "storage_to_bus", from_node: "bus", to_node: "storage", power_kw: 320, direction: "CHARGE" }))
      .toMatchObject({ pathId: "storage-bus", reverse: true });
  });

  it("stops zero-power branches and makes stronger actual power more visible", () => {
    expect(flowAnimationForBranch({ id: "grid_to_bus", from_node: "grid", to_node: "bus", power_kw: 0, direction: "IMPORT" })).toBeNull();

    const light = flowAnimationForBranch({ id: "grid_to_bus", from_node: "grid", to_node: "bus", power_kw: 150, direction: "IMPORT" });
    const heavy = flowAnimationForBranch({ id: "grid_to_bus", from_node: "grid", to_node: "bus", power_kw: 1500, direction: "IMPORT" });
    expect(light).not.toBeNull();
    expect(heavy).not.toBeNull();
    expect(heavy!.durationSeconds).toBeLessThan(light!.durationSeconds);
    expect(heavy!.particleCount).toBeGreaterThan(light!.particleCount);
  });
});

const valleyPeriod: TariffPeriod = {
  plan_id: "t1",
  label: "VALLEY",
  start_time: "23:00:00",
  end_time: "07:00:00",
  price_yuan_per_kwh: 0.32
};

const peakPeriod: TariffPeriod = {
  plan_id: "t1",
  label: "PEAK",
  start_time: "08:00:00",
  end_time: "11:00:00",
  price_yuan_per_kwh: 1.05
};

describe("tariff mapping", () => {
  it("maps periods to a 96-point price series, honoring overnight valley", () => {
    const series = tariffToPriceSeries([valleyPeriod, peakPeriod]);
    expect(series).toHaveLength(96);
    expect(series[0]).toBe(0.32); // 00:00 仍在谷段
    expect(series[26]).toBe(0.32); // 06:30 谷段
    expect(series[28]).toBe(0); // 07:00 谷段结束，无覆盖时段为 0
    expect(series[32]).toBe(1.05); // 08:00 峰段
  });

  it("maps periods to area chart points", () => {
    const series = tariffToAreaSeries([valleyPeriod, peakPeriod]);
    expect(series).toHaveLength(96);
    expect(series[0]).toEqual({ time: "00:00", price: 0.32 });
    expect(series[32]).toEqual({ time: "08:00", price: 1.05 });
  });

  it("splits overnight periods into two band segments ordered by day time", () => {
    const segments = tariffToSegments([valleyPeriod, peakPeriod]);
    expect(segments.map((segment) => segment.hours)).toEqual([7, 3, 1]);
    expect(segments[0].label).toBe("谷");
    expect(segments[1].label).toBe("峰");
    expect(segments[2].label).toBe("谷");
  });
});

describe("benefit trend statistic modes", () => {
  const items: BenefitTrend["items"] = [
    {
      period_start: "2026-01-01T00:00:00+08:00",
      plan_id: "plan-2026-01-01",
      objective_profile: "STAGE_1_ARBITRAGE",
      gross_benefit_yuan: 20,
      degradation_cost_yuan: 1,
      net_benefit_yuan: 19
    },
    {
      period_start: "2026-01-02T00:00:00+08:00",
      plan_id: "plan-2026-01-02",
      objective_profile: "STAGE_1_ARBITRAGE",
      gross_benefit_yuan: 10,
      degradation_cost_yuan: 2,
      net_benefit_yuan: 8
    },
    {
      period_start: "2026-04-01T00:00:00+08:00",
      plan_id: "plan-2026-04-01",
      objective_profile: "STAGE_1_ARBITRAGE",
      gross_benefit_yuan: 30,
      degradation_cost_yuan: 3,
      net_benefit_yuan: 27
    }
  ];

  it("keeps daily benefit points separate", () => {
    expect(aggregateBenefitTrend(items, "日")).toEqual([
      { label: "01-01", value: 19 },
      { label: "01-02", value: 8 },
      { label: "04-01", value: 27 }
    ]);
  });

  it("groups backend benefit records by month and quarter", () => {
    expect(aggregateBenefitTrend(items, "月")).toEqual([
      { label: "2026-01", value: 27 },
      { label: "2026-04", value: 27 }
    ]);
    expect(aggregateBenefitTrend(items, "季度")).toEqual([
      { label: "2026 Q1", value: 27 },
      { label: "2026 Q2", value: 27 }
    ]);
  });
});

const planPoint = (time: string, charge: number, discharge: number): DispatchPointResponse => ({
  time: `2026-08-13T${time}:00+02:00`,
  charge_kw: charge,
  discharge_kw: discharge,
  storage_power_kw: discharge - charge,
  planned_soc_percent: 50,
  grid_import_kw: 0,
  grid_export_kw: 0,
  pv_curtail_kw: 0,
  dr_kw: 0,
  reason_codes: [],
  marginal_benefit_yuan: 0
});

describe("plan windows", () => {
  it("groups consecutive charge and discharge points into windows", () => {
    const points = [
      planPoint("00:00", 2000, 0),
      planPoint("00:15", 2000, 0),
      planPoint("00:30", 0, 0),
      planPoint("18:00", 0, 1500),
      planPoint("18:15", 0, 1500)
    ];
    expect(planToWindows(points)).toEqual([
      { from: "00:00", to: "00:15", action: "充电" },
      { from: "18:00", to: "18:15", action: "放电" }
    ]);
  });
});

describe("storage sign convention", () => {
  it("treats discharge as positive and charge as negative", () => {
    expect(storageSignedPower({ id: "s", from_node: "storage", to_node: "bus", power_kw: 109.9, direction: "DISCHARGE" })).toBe(109.9);
    expect(storageSignedPower({ id: "s", from_node: "storage", to_node: "bus", power_kw: 109.9, direction: "CHARGE" })).toBe(-109.9);
    expect(storageSignedPower(undefined)).toBe(0);
  });
});

describe("day axis ticks", () => {
  it("keeps fixed-offset demo timestamps on the schedule day", () => {
    const firstPoint = "2026-08-05T00:00:00+02:00";
    const terminalPoint = "2026-08-06T00:00:00+02:00";

    expect(strategyTimeLabelOf(firstPoint)).toBe("00:00");
    expect(strategyTimeLabelOf(terminalPoint)).toBe("00:00");
    expect(strategyTimeLabelOf("2026-08-05T00:00:00+01:00")).toBe("01:00");
  });

  it("labels every 4 hours and closes the day at 24", () => {
    expect(dayAxisTick(0)).toBe("00");
    expect(dayAxisTick(16)).toBe("04");
    expect(dayAxisTick(95)).toBe("24");
    expect(dayAxisTick(3)).toBe("");
  });

  it("places the 24 tick on the final point when a 97-point aligned curve is used", () => {
    expect(dayAxisTick(95, 97)).toBe("");
    expect(dayAxisTick(96, 97)).toBe("24");
  });
});
