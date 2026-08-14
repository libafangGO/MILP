# Smart Solar UI Replica Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an independent React/Vite/TypeScript Smart Solar prototype under `Smart Solar` that recreates all 19 supplied screenshots as an interactive multi-page dashboard.

**Architecture:** Create a standalone app in `Smart Solar` with shared shell, navigation, dark card system, chart wrappers, data fixtures, guide popovers, and page modules. All data is deterministic frontend fixture data and all interactions are local UI state.

**Tech Stack:** React 18, Vite, TypeScript strict mode, ECharts, lucide-react, Vitest, plain CSS inside `Smart Solar/src/styles.css`.

## Global Constraints

- Only create or modify files under `Smart Solar` plus this implementation plan and its design spec.
- Do not modify `apps/web`, backend code, OpenAPI contracts, optimizer code, or domain model files.
- Do not call backend APIs or connect to real devices.
- Do not calculate authoritative dispatch, SOC, tariff, or benefit values in the prototype.
- Do not add charging pile, V2G, real-device-control, alarm-center, or platform-dispatch features.
- Do not leave `TODO`, `FIXME`, or unfinished placeholder behavior.
- Primary visual target is the screenshot aspect ratio `2560 x 1347`, with desktop support down to `1440 px`.

---

## File Structure

- Create `Smart Solar/package.json`: scripts and dependencies.
- Create `Smart Solar/index.html`: Vite HTML entry.
- Create `Smart Solar/tsconfig.json`: strict TypeScript config.
- Create `Smart Solar/tsconfig.node.json`: Vite node config typing.
- Create `Smart Solar/vite.config.ts`: React and Vitest setup.
- Create `Smart Solar/src/main.tsx`: React mount.
- Create `Smart Solar/src/App.tsx`: app-level route and shared state.
- Create `Smart Solar/src/types.ts`: page, metric, guide, chart, and asset types.
- Create `Smart Solar/src/data/mockData.ts`: deterministic display fixtures.
- Create `Smart Solar/src/data/navigation.ts`: page navigation metadata.
- Create `Smart Solar/src/components/Shell.tsx`: sidebar, topbar, and page frame.
- Create `Smart Solar/src/components/Ui.tsx`: panel, metric card, guide popover, table, product card, modal.
- Create `Smart Solar/src/components/Charts.tsx`: ECharts wrapper and chart option builders.
- Create `Smart Solar/src/pages/Overview.tsx`: screenshots `2.png`, `3.png`.
- Create `Smart Solar/src/pages/SummaryReadings.tsx`: screenshots `4.png`, `5.png`.
- Create `Smart Solar/src/pages/ReportsAnalytics.tsx`: screenshots `6.png`, `8.png`, `9.png`, `13.png`.
- Create `Smart Solar/src/pages/AssetTables.tsx`: screenshots `10.png`, `11.png`.
- Create `Smart Solar/src/pages/EnergyConsumption.tsx`: screenshot `12.png`.
- Create `Smart Solar/src/pages/Co2Savings.tsx`: screenshots `14.png`, `15.png`.
- Create `Smart Solar/src/pages/PvInverter.tsx`: screenshots `16.png`, `17.png`, `18.png`, `19.png`.
- Create `Smart Solar/src/pages/BessManagement.tsx`: screenshot `20.png`.
- Create `Smart Solar/src/pages/MeterManagement.tsx`: screenshot `21.png`.
- Create `Smart Solar/src/viewModel.ts`: pure state helpers for tests.
- Create `Smart Solar/src/styles.css`: all layout, color, typography, responsiveness.
- Create `Smart Solar/src/viewModel.test.ts`: Vitest tests for navigation, filters, guide, modal, and fixtures.

---

### Task 1: Project Scaffold And Typed Fixtures

**Files:**
- Create: `Smart Solar/package.json`
- Create: `Smart Solar/index.html`
- Create: `Smart Solar/tsconfig.json`
- Create: `Smart Solar/tsconfig.node.json`
- Create: `Smart Solar/vite.config.ts`
- Create: `Smart Solar/src/main.tsx`
- Create: `Smart Solar/src/App.tsx`
- Create: `Smart Solar/src/types.ts`
- Create: `Smart Solar/src/data/navigation.ts`
- Create: `Smart Solar/src/data/mockData.ts`
- Create: `Smart Solar/src/viewModel.ts`
- Create: `Smart Solar/src/viewModel.test.ts`

**Interfaces:**
- Produces: `PageId`, `Metric`, `GuideStep`, `AssetSummary`, `SeriesPoint`, `pages`, `mockData`.
- Produces: `getNextGuideIndex(current: number, total: number): number`, `getPreviousGuideIndex(current: number): number`, `toggleInSet(values: string[], value: string): string[]`, `selectPage(current: PageId, next: PageId): PageId`.

- [ ] **Step 1: Create the failing view-model tests**

```ts
import { describe, expect, it } from "vitest";
import { pages } from "./data/navigation";
import { mockData } from "./data/mockData";
import { getNextGuideIndex, getPreviousGuideIndex, selectPage, toggleInSet } from "./viewModel";

describe("Smart Solar prototype view model", () => {
  it("defines all screenshot-backed pages", () => {
    expect(pages.map((page) => page.id)).toEqual([
      "overview",
      "summary",
      "reports",
      "asset-tables",
      "energy-consumption",
      "co2-savings",
      "pv-inverter",
      "bess",
      "meter",
    ]);
  });

  it("keeps every source screenshot mapped", () => {
    const screenshots = pages.flatMap((page) => page.screenshots);
    expect(screenshots).toEqual([
      "2.png",
      "3.png",
      "4.png",
      "5.png",
      "6.png",
      "8.png",
      "9.png",
      "13.png",
      "10.png",
      "11.png",
      "12.png",
      "14.png",
      "15.png",
      "16.png",
      "17.png",
      "18.png",
      "19.png",
      "20.png",
      "21.png",
    ]);
  });

  it("moves guide steps within bounds", () => {
    expect(getNextGuideIndex(0, 3)).toBe(1);
    expect(getNextGuideIndex(2, 3)).toBe(2);
    expect(getPreviousGuideIndex(2)).toBe(1);
    expect(getPreviousGuideIndex(0)).toBe(0);
  });

  it("toggles checked filter values", () => {
    expect(toggleInSet(["A"], "B")).toEqual(["A", "B"]);
    expect(toggleInSet(["A", "B"], "A")).toEqual(["B"]);
  });

  it("contains display fixtures for every page", () => {
    for (const page of pages) {
      expect(mockData[page.id]).toBeDefined();
    }
  });

  it("selects valid pages without altering ids", () => {
    expect(selectPage("overview", "bess")).toBe("bess");
  });
});
```

- [ ] **Step 2: Run the tests and confirm they fail before implementation**

Run: `npm test -- --run`

Expected: FAIL because the app files are not present yet.

- [ ] **Step 3: Create the Vite app configuration and typed fixture modules**

Implement the files listed above with strict TypeScript, all nine page ids, and deterministic chart arrays with at least 24 points for page-level charts and 12 points for compact charts.

- [ ] **Step 4: Run the tests**

Run: `npm test -- --run`

Expected: PASS.

- [ ] **Step 5: Run the initial build**

Run: `npm run build`

Expected: PASS and Vite emits a production bundle.

---

### Task 2: Shared Dark Dashboard Shell

**Files:**
- Create: `Smart Solar/src/components/Shell.tsx`
- Create: `Smart Solar/src/components/Ui.tsx`
- Create: `Smart Solar/src/styles.css`
- Modify: `Smart Solar/src/App.tsx`
- Modify: `Smart Solar/src/main.tsx`
- Modify: `Smart Solar/src/viewModel.test.ts`

**Interfaces:**
- Consumes: `pages`, `PageId`, `GuideStep`.
- Produces: `AppShell`, `Sidebar`, `Topbar`, `Panel`, `MetricCard`, `GuidePopover`, `DataTable`, `ProductCard`, `AddProductModal`.

- [ ] **Step 1: Add tests for local state helpers used by the shell**

Extend `viewModel.test.ts`:

```ts
import { isKnownPage } from "./viewModel";

it("accepts only known page ids", () => {
  expect(isKnownPage("overview")).toBe(true);
  expect(isKnownPage("not-a-page")).toBe(false);
});
```

- [ ] **Step 2: Run tests and confirm failure**

Run: `npm test -- --run`

Expected: FAIL because `isKnownPage` is missing.

- [ ] **Step 3: Implement shell components and CSS foundation**

Implement a full viewport dark layout, left icon sidebar, top toolbar search field, active page state, content frame, reusable panels, guide popovers, dense tables, product cards, modal, hover states, and responsive constraints.

- [ ] **Step 4: Run tests**

Run: `npm test -- --run`

Expected: PASS.

- [ ] **Step 5: Run build**

Run: `npm run build`

Expected: PASS.

---

### Task 3: Chart System

**Files:**
- Create: `Smart Solar/src/components/Charts.tsx`
- Modify: `Smart Solar/src/styles.css`
- Modify: `Smart Solar/src/viewModel.test.ts`

**Interfaces:**
- Consumes: `SeriesPoint`.
- Produces: `ChartPanel`, `makeLineOption(title: string, series: SeriesPoint[], color: string)`, `makeBarOption(title: string, labels: string[], values: number[], colors?: string[])`, `makeMultiLineOption(title: string, series: Array<{ name: string; color: string; points: SeriesPoint[] }>)`.

- [ ] **Step 1: Add option-builder tests**

Extend `viewModel.test.ts`:

```ts
import { makeBarOption, makeLineOption } from "./components/Charts";

it("builds dark line chart options with a named series", () => {
  const option = makeLineOption("Load", [{ label: "00:00", value: 12 }], "#00c2ff");
  expect(option.series?.[0]?.name).toBe("Load");
  expect(option.backgroundColor).toBe("transparent");
});

it("builds bar chart options with category labels", () => {
  const option = makeBarOption("Generation", ["Mon"], [20]);
  expect(option.xAxis).toBeDefined();
  expect(option.series?.[0]?.type).toBe("bar");
});
```

- [ ] **Step 2: Run tests and confirm failure**

Run: `npm test -- --run`

Expected: FAIL because chart helpers are missing.

- [ ] **Step 3: Implement chart wrapper and option builders**

Use `echarts-for-react` or a direct ECharts React wrapper. Configure dark axes, grid, tooltip, legend, line, bar, area, and multi-series options.

- [ ] **Step 4: Run tests and build**

Run: `npm test -- --run`

Expected: PASS.

Run: `npm run build`

Expected: PASS.

---

### Task 4: Overview And Summary Pages

**Files:**
- Create: `Smart Solar/src/pages/Overview.tsx`
- Create: `Smart Solar/src/pages/SummaryReadings.tsx`
- Modify: `Smart Solar/src/App.tsx`
- Modify: `Smart Solar/src/styles.css`

**Interfaces:**
- Consumes: `Panel`, `MetricCard`, `GuidePopover`, `ChartPanel`, `mockData.overview`, `mockData.summary`.
- Produces: `OverviewPage`, `SummaryReadingsPage`.

- [ ] **Step 1: Wire empty page components into App**

Create page components with headings and route selection so navigation can render them.

- [ ] **Step 2: Implement Overview**

Recreate screenshots `2.png` and `3.png`: platform card, weather/system cards, central energy network, power statistics, daily bars, comparison card, trend chart, and onboarding popover.

- [ ] **Step 3: Implement Summary Readings**

Recreate screenshots `4.png` and `5.png`: left config filters, meter groups, summary cards, battery SOC sparkline, generation bars, threshold lines, and guide popover.

- [ ] **Step 4: Run tests and build**

Run: `npm test -- --run`

Expected: PASS.

Run: `npm run build`

Expected: PASS.

---

### Task 5: Reports, Asset Tables, And Energy Consumption

**Files:**
- Create: `Smart Solar/src/pages/ReportsAnalytics.tsx`
- Create: `Smart Solar/src/pages/AssetTables.tsx`
- Create: `Smart Solar/src/pages/EnergyConsumption.tsx`
- Modify: `Smart Solar/src/App.tsx`
- Modify: `Smart Solar/src/styles.css`

**Interfaces:**
- Consumes: shared UI and chart components, `mockData.reports`, `mockData["asset-tables"]`, `mockData["energy-consumption"]`.
- Produces: `ReportsAnalyticsPage`, `AssetTablesPage`, `EnergyConsumptionPage`.

- [ ] **Step 1: Implement Reports & Analytics**

Recreate screenshots `6.png`, `8.png`, `9.png`, and `13.png` with checked report tree, comparative analysis multi-line chart, toolbar buttons, zoom slider, and guide popover variants.

- [ ] **Step 2: Implement Asset Tables**

Recreate screenshots `10.png` and `11.png` with grouped table sections, time-range controls, selected rows, and export controls.

- [ ] **Step 3: Implement Energy Consumption**

Recreate screenshot `12.png` with consumption KPI cards, time grain controls, large line chart, and guide popover.

- [ ] **Step 4: Run tests and build**

Run: `npm test -- --run`

Expected: PASS.

Run: `npm run build`

Expected: PASS.

---

### Task 6: CO2, PV, BESS, And Meter Pages

**Files:**
- Create: `Smart Solar/src/pages/Co2Savings.tsx`
- Create: `Smart Solar/src/pages/PvInverter.tsx`
- Create: `Smart Solar/src/pages/BessManagement.tsx`
- Create: `Smart Solar/src/pages/MeterManagement.tsx`
- Modify: `Smart Solar/src/App.tsx`
- Modify: `Smart Solar/src/styles.css`

**Interfaces:**
- Consumes: shared UI and chart components, `ProductCard`, `AddProductModal`, page fixture data.
- Produces: `Co2SavingsPage`, `PvInverterPage`, `BessManagementPage`, `MeterManagementPage`.

- [ ] **Step 1: Implement CO2 Savings**

Recreate screenshots `14.png` and `15.png` with carbon cards, energy comparison, projection trend, income chart, and energy source breakdown.

- [ ] **Step 2: Implement PV Inverter Management**

Recreate screenshots `16.png`, `17.png`, `18.png`, and `19.png` with product tabs, metric lists, operating status, performance chart, DC string bars, system efficiency, and guide popovers.

- [ ] **Step 3: Implement BESS Management**

Recreate screenshot `20.png` with product card, status filters, battery chart, and Add Product modal.

- [ ] **Step 4: Implement Meter Management**

Recreate screenshot `21.png` with meter product card, status filters, voltage/power chart, and Add Product modal.

- [ ] **Step 5: Run tests and build**

Run: `npm test -- --run`

Expected: PASS.

Run: `npm run build`

Expected: PASS.

---

### Task 7: Local QA, Polish, And Delivery

**Files:**
- Modify: `Smart Solar/src/styles.css`
- Modify: page files only as needed for polish.

**Interfaces:**
- Consumes: completed prototype.
- Produces: buildable local app with a dev server URL.

- [ ] **Step 1: Scan for forbidden placeholders**

Run: `rg "TODO|FIXME|TBD|placeholder|Date\\.now|time\\.time|datetime\\.now" "Smart Solar"`

Expected: no forbidden implementation markers. A dependency lockfile mention is acceptable only if generated by package tooling.

- [ ] **Step 2: Run tests**

Run: `npm test -- --run`

Expected: PASS.

- [ ] **Step 3: Run production build**

Run: `npm run build`

Expected: PASS.

- [ ] **Step 4: Start local dev server**

Run: `npm run dev -- --host 127.0.0.1`

Expected: Vite prints a local URL.

- [ ] **Step 5: Review in browser or screenshot if browser tooling is available**

Open the local URL and inspect primary pages at desktop width. Confirm no text overlap, navigation works, guide popovers work, and all nine page areas render.

---

## Self-Review

- Spec coverage: all 19 screenshots are mapped to tasks 4, 5, and 6; shared shell, charting, interactions, local fixtures, and quality gates are covered.
- Placeholder scan: no task uses open-ended `TBD`, `TODO`, or "implement later" language.
- Type consistency: `PageId`, `mockData`, page ids, chart helper names, and component names are defined before later tasks consume them.
