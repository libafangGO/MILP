# Figma Overview Style Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align the overview page visual style with the Figma iSolarCloud replica while preserving the current Stage 1 business content.

**Architecture:** Keep the current React page structure and backend data contracts. Apply a Figma-oriented skin through overview-specific classes, a compact three-item KPI strip, softer panels, darker chart surfaces, and adjusted spacing.

**Tech Stack:** React, TypeScript, ECharts, CSS, Vitest.

## Global Constraints

- Do not change OpenAPI, backend APIs, MILP, benefit calculation, or energy balance.
- Frontend must only render and format backend-provided values.
- Do not introduce fake alarm, safety-day, social-contribution, or real-device control data.
- Keep the first viewport as the usable dashboard screen.

---

### Task 1: Add Visual Contract Tests

**Files:**
- Modify: `apps/web/src/components/visualContract.test.tsx`

**Interfaces:**
- Consumes: `KpiStrip` and `OverviewPage`
- Produces: tests for compact KPI grouping and Figma-oriented overview skin

- [x] Add a test that three KPI items render as one ribbon with three items.
- [x] Add a test that overview uses the `figma-replica` skin and only three KPI items.
- [x] Run the focused test and confirm it fails for the missing behavior.

### Task 2: Compact Overview KPI Strip

**Files:**
- Modify: `apps/web/src/components/DashboardUi.tsx`
- Modify: `apps/web/src/features/overview/OverviewPage.tsx`

**Interfaces:**
- Consumes: existing KPI item props
- Produces: one-ribbon behavior for three items and overview with PV, ESS, current load KPIs

- [x] Filter empty KPI groups in `KpiStrip`.
- [x] Change overview KPI items to PV capacity, ESS capacity, and current load.

### Task 3: Figma-Oriented Overview Styling

**Files:**
- Modify: `apps/web/src/styles/global.css`

**Interfaces:**
- Consumes: `.overview-screen.figma-replica`, existing overview panel classes
- Produces: darker, more transparent, flatter iSolarCloud visual style

- [x] Narrow and center the overview KPI ribbon.
- [x] Reduce panel title sizes and chart visual weight.
- [x] Adjust overview column spacing and center scene scale.
- [x] Keep responsive fallbacks intact.

### Task 4: Verify

**Files:**
- Test: `apps/web/src/components/visualContract.test.tsx`

- [x] Run focused visual contract test.
- [x] Run frontend tests, typecheck, and build.
- [x] Browser-check overview at 1280 x 720 for no errors and no scrolling.
