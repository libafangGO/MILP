# Overview Six Chart Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rework the overview page into the approved single-page layout with three charts on the left, the energy flow scene in the center, and three charts on the right.

**Architecture:** Keep the existing API contract and data flow. Reuse `DisplaySummary`, `BenefitTrend`, `StrategyRecommendation`, and `ParkConfiguration` data already loaded by the dashboard client. Add only presentation-level chart components and CSS classes.

**Tech Stack:** React, TypeScript, ECharts, Vitest, CSS.

## Global Constraints

- Frontend must only display and format backend/API values; it must not calculate authoritative benefit or energy balance.
- Storage power sign follows the existing project contract: positive discharge, negative charge.
- Do not add backend fields or change OpenAPI for this visual-only layout update.
- The first screen must remain the usable dashboard, not a landing page.

---

### Task 1: Lock Overview Structure With A Visual Contract Test

**Files:**
- Modify: `apps/web/src/components/visualContract.test.tsx`

**Interfaces:**
- Consumes: `OverviewPage({ data }: { data: DashboardData })`
- Produces: a failing test requiring `.overview-column.left`, `.overview-center`, and `.overview-column.right`

- [x] Write a failing test asserting left column has 3 panels, right column has 3 panels, center has 1 flow panel, and old `.overview-bottom` is absent.
- [x] Run `npm test -- --run src/components/visualContract.test.tsx -t "overview page"` from `apps/web`.
- [x] Confirm failure is caused by missing layout classes.

### Task 2: Add Overview-Only Presentation Charts

**Files:**
- Modify: `apps/web/src/components/Charts.tsx`

**Interfaces:**
- Consumes: `DisplaySummary`, `ParkConfiguration["tariff_plan"]`, `StrategyRecommendation`
- Produces: `TariffInputChart`, `StoragePlanPreviewChart`, `StrategyScoreChart`, `EnergyCompositionChart`

- [x] Implement tariff bar display from tariff periods for 96 visual slots.
- [x] Implement storage power plus SOC preview from display series.
- [x] Implement strategy score bars from profile availability and recommendation.
- [x] Implement energy composition bars from backend daily totals.

### Task 3: Recompose Overview Page

**Files:**
- Modify: `apps/web/src/features/overview/OverviewPage.tsx`

**Interfaces:**
- Consumes: chart components from Task 2 and existing `EnergyFlowScene`
- Produces: single grid with left three panels, center energy flow, right three panels

- [x] Left panels: running power curve, tomorrow dispatch inputs, benefit statistics.
- [x] Center panel: realtime energy flow only.
- [x] Right panels: strategy score, storage dispatch plan, energy composition.
- [x] Keep stale data banner and KPI strip.

### Task 4: Style The Screenshot-Like Single Page

**Files:**
- Modify: `apps/web/src/styles/global.css`

**Interfaces:**
- Consumes: classes emitted by OverviewPage and chart components
- Produces: 1920-style left/center/right overview layout with responsive fallback

- [x] Replace overview bottom layout with a three-column single-page grid.
- [x] Size side panels so three stacked panels fit within the first viewport.
- [x] Keep the center flow scene dominant.

### Task 5: Verify

**Files:**
- Test: `apps/web/src/components/visualContract.test.tsx`

- [x] Run focused visual contract test.
- [x] Run frontend test suite.
- [x] Run frontend typecheck and build.
