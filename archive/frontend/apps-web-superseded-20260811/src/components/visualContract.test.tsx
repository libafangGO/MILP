import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("echarts-for-react", () => ({
  default: ({ style }: { style?: Record<string, unknown> }) => <div className="echarts-mock" style={style} />,
}));

import type { DashboardData } from "@/api/types";
import { OverviewPage } from "@/features/overview/OverviewPage";
import { AppShell } from "./AppShell";
import { CHART_LEGENDS, CHART_PALETTE } from "./Charts";
import { KpiStrip } from "./DashboardUi";
import { EnergyFlowScene } from "./EnergyFlowScene";

const dashboardFixture = {
  clock: { now: "2026-08-05T08:00:00+08:00" },
  configuration: {
    park: { name: "演示工商业园区" },
    pv_spec: { installed_kwp: 2000 },
    storage_spec: { capacity_kwh: 4000, max_discharge_kw: 2000 },
    tariff_plan: {
      name: "演示分时电价",
      is_demo: true,
      periods: [
        { label: "VALLEY", start_time: "00:00:00", end_time: "08:00:00", price_yuan_per_kwh: 0.31 },
        { label: "FLAT", start_time: "08:00:00", end_time: "18:00:00", price_yuan_per_kwh: 0.72 },
        { label: "PEAK", start_time: "18:00:00", end_time: "22:00:00", price_yuan_per_kwh: 1.23 },
        { label: "VALLEY", start_time: "22:00:00", end_time: "00:00:00", price_yuan_per_kwh: 0.31 },
      ],
    },
  },
  display: {
    weather: { condition: "晴", temperature_c: 25.8 },
    energy: {
      load_kwh: 12000,
      pv_generation_kwh: 3200,
      grid_import_kwh: 9600,
      grid_export_kwh: 120,
      storage_discharge_kwh: 1800,
    },
    indicators: {
      peak_grid_import_kw: 460,
      peak_grid_import_at: "2026-08-05T18:00:00+08:00",
      equivalent_cycles: 0.82,
    },
    series: Array.from({ length: 96 }, (_, index) => ({
      ts: `2026-08-05T${String(Math.floor(index / 4)).padStart(2, "0")}:${String((index % 4) * 15).padStart(2, "0")}:00+08:00`,
      load_kw: 170 + index,
      pv_kw: index > 24 && index < 72 ? 80 : 0,
      grid_import_kw: 120,
      grid_export_kw: 0,
      storage_power_kw: index > 68 ? 30 : -20,
      soc_percent: 56,
    })),
  },
  benefits: {
    simulated_month_net_benefit_yuan: 128000,
    items: [
      { period_start: "2026-08-01", net_benefit_yuan: 1860 },
      { period_start: "2026-08-02", net_benefit_yuan: 2100 },
    ],
  },
  recommendation: {
    recommended_profile: "ECONOMIC_OPTIMAL",
    reason_codes: ["ECONOMIC_OPERATION"],
    profiles: [
      { objective_profile: "ECONOMIC_OPTIMAL", plan_id: "plan_001" },
      { objective_profile: "DEMAND_CAPACITY_CONTROL", plan_id: "plan_002" },
      { objective_profile: "DEMAND_RESPONSE", plan_id: "plan_003" },
      { objective_profile: "COMPREHENSIVE_VALUE", plan_id: "plan_004" },
    ],
  },
  overview: {
    grid_import_kw: 120,
    pv_kw: 80,
    load_kw: 170,
    soc_percent: 56,
    net_benefit_yuan: 1860,
    latest_plan_id: "plan_001",
    data_freshness_seconds: 10,
  },
  flow: {
    branches: [
      { id: "grid_to_bus", power_kw: 120, direction: "IMPORT" },
      { id: "pv_to_bus", power_kw: 80, direction: "OUT" },
      { id: "storage_to_bus", power_kw: 30, direction: "DISCHARGE" },
      { id: "bus_to_load", power_kw: 170, direction: "LOAD" },
    ],
  },
} as DashboardData;

describe("iSolar visual contract", () => {
  it("uses the title plate and floating capsule navigation", () => {
    const { container } = render(
      <AppShell
        screen="overview"
        data={dashboardFixture}
        refreshing={false}
        onRefresh={() => undefined}
      >
        <div>page</div>
      </AppShell>,
    );

    expect(container.querySelectorAll(".title-plate")).toHaveLength(1);
    expect(container.querySelectorAll(".bottom-capsule")).toHaveLength(1);
    expect(container.querySelectorAll(".bottom-capsule a")).toHaveLength(3);
    expect(container.querySelector(".bottom-nav")).not.toBeInTheDocument();
  });

  it("splits six KPIs into two translucent ribbons", () => {
    const items = Array.from({ length: 6 }, (_, index) => ({
      label: `指标 ${index + 1}`,
      value: `${index + 1}`,
    }));
    const { container } = render(<KpiStrip items={items} />);

    const ribbons = container.querySelectorAll(".kpi-ribbon");
    expect(ribbons).toHaveLength(2);
    expect(ribbons[0].querySelectorAll(".kpi-item")).toHaveLength(3);
    expect(ribbons[1].querySelectorAll(".kpi-item")).toHaveLength(3);
  });

  it("renders three KPIs as one compact Figma-style ribbon", () => {
    const items = Array.from({ length: 3 }, (_, index) => ({
      label: `指标 ${index + 1}`,
      value: `${index + 1}`,
    }));
    const { container } = render(<KpiStrip items={items} />);

    expect(container.querySelectorAll(".kpi-ribbon")).toHaveLength(1);
    expect(container.querySelectorAll(".kpi-item")).toHaveLength(3);
  });

  it("renders anchored power labels and SVG energy paths", () => {
    const { container } = render(<EnergyFlowScene data={dashboardFixture} />);

    expect(container.querySelectorAll(".equipment-node")).toHaveLength(4);
    expect(container.querySelectorAll(".equipment-scene")).toHaveLength(0);
    expect(container.querySelectorAll(".power-label")).toHaveLength(4);
    expect(container.querySelectorAll(".flow-guide").length).toBeGreaterThanOrEqual(4);
    expect(container.querySelectorAll(".flow-energy").length).toBeGreaterThan(0);
    container.querySelectorAll(".flow-guide").forEach((path) => {
      expect(path.getAttribute("d")).not.toMatch(/[CQST]/);
    });
    expect(container.querySelector(".scene-node")).not.toBeInTheDocument();
  });

  it("keeps all equipment nodes on the factory isometric angle", () => {
    const { container } = render(<EnergyFlowScene data={dashboardFixture} />);
    const angles = Array.from(container.querySelectorAll<HTMLElement>(".equipment-node"))
      .map((node) => node.style.getPropertyValue("--factory-isometric-angle"));

    expect(angles).toEqual([
      "perspective(620px) rotateX(5deg) rotateZ(0.4deg)",
      "perspective(620px) rotateX(5deg) rotateZ(0.4deg)",
      "perspective(620px) rotateX(5deg) rotateZ(0.4deg)",
      "perspective(620px) rotateX(5deg) rotateZ(0.4deg)",
    ]);
  });

  it("anchors energy labels to the requested equipment base edges", () => {
    const { container } = render(<EnergyFlowScene data={dashboardFixture} />);

    expect(container.querySelector(".grid-label")).toHaveAttribute("data-anchor", "base-left");
    expect(container.querySelector(".pv-label")).toHaveAttribute("data-anchor", "base-left");
    expect(container.querySelector(".load-label")).toHaveAttribute("data-anchor", "base-right");
    expect(container.querySelector(".storage-label")).toHaveAttribute("data-anchor", "base-bottom");
  });

  it("keeps energy flow segments parallel to equipment base edges", () => {
    const { container } = render(<EnergyFlowScene data={dashboardFixture} />);
    const paths = Array.from(container.querySelectorAll(".flow-guide"))
      .map((path) => path.getAttribute("d") ?? "");

    paths.forEach((path) => {
      const points = Array.from(path.matchAll(/[ML](\d+)\s+(\d+)/g))
        .map((match) => ({ x: Number(match[1]), y: Number(match[2]) }));

      points.slice(1).forEach((point, index) => {
        const previous = points[index];
        const dx = point.x - previous.x;
        const dy = point.y - previous.y;
        const isHorizontalBaseEdge = dy === 0;
        const isVerticalBaseEdge = Math.abs(dx) === Math.abs(dy);

        expect(isHorizontalBaseEdge || isVerticalBaseEdge).toBe(true);
      });
    });
  });

  it("keeps the dashboard chart vocabulary and reference palette", () => {
    expect(CHART_LEGENDS.power).toEqual(["负荷", "光伏", "电网", "储能"]);
    expect(CHART_PALETTE).toMatchObject({
      load: "#64fff2",
      pv: "#a56be8",
      grid: "#4a83ff",
      storage: "#20d16f",
    });
  });

  it("keeps the overview page as left-three, center-flow, right-three layout", () => {
    const { container } = render(<OverviewPage data={dashboardFixture} />);

    expect(container.querySelector(".overview-screen.figma-replica")).toBeInTheDocument();
    expect(container.querySelectorAll(".overview-screen .kpi-item")).toHaveLength(3);
    expect(container.querySelectorAll(".overview-column.left .panel")).toHaveLength(3);
    expect(container.querySelectorAll(".overview-column.right .panel")).toHaveLength(3);
    expect(container.querySelectorAll(".overview-center .flow-panel")).toHaveLength(1);
    expect(container.querySelectorAll(".overview-center .flow-scale-wrap")).toHaveLength(1);
    expect(container.querySelector(".overview-bottom")).not.toBeInTheDocument();
  });

  it("pairs side panels by row for aligned enlarged charts", () => {
    const { container } = render(<OverviewPage data={dashboardFixture} />);

    [1, 2, 3].forEach((row) => {
      expect(container.querySelectorAll(`.overview-column .overview-row-${row}`)).toHaveLength(2);
      expect(container.querySelector(`.overview-column.left .overview-row-${row}`)).toBeInTheDocument();
      expect(container.querySelector(`.overview-column.right .overview-row-${row}`)).toBeInTheDocument();
    });
    expect(container.querySelectorAll(".overview-column .panel")).toHaveLength(6);
  });
});
