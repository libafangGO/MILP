# S1-09 Dispatch Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a dispatch review page that lets the user inspect plan versions, review the 96-point schedule, publish to simulation, recalculate a new version, and refresh state.

**Architecture:** Keep the current single React app and add a lightweight page switch between dashboard and dispatch center. Add a small dispatch view-model module for display-only derivations so the page does not calculate authoritative benefit, energy balance, or SOC. Extend the existing API client with publish and recalculate methods.

**Tech Stack:** React, TypeScript, Vite, ECharts for React, Node/TypeScript test script compiled with `tsc`.

## Global Constraints

- Stage one only: one park, one storage asset, day-ahead 96-point plan.
- Frontend must not compute authoritative benefit, energy balance, SOC evolution, or dispatch values.
- `storage_power_kw` sign convention: positive discharge, negative charge.
- Publish means `PUBLISHED_SIMULATION` only; no real control channel.
- Loading, empty, error, and operation states must be present.
- No charging piles, V2G, demand charge, rolling optimization, or stage-two pages.

---

### Task 1: Dispatch View Model

**Files:**
- Create: `apps/web/src/dispatch/viewModel.ts`
- Test: `tests/web/dispatch-view-model.test.ts`

**Interfaces:**
- Consumes: `DispatchPlanDetail` and `DispatchPoint` from `apps/web/src/api/client.ts`
- Produces:
  - `describePlanStatus(status: string): { label: string; tone: "ok" | "warn" | "muted" }`
  - `canPublishPlan(status: string): boolean`
  - `describeAction(point: DispatchPoint): "充电" | "放电" | "待机"`
  - `selectCurrentPoint(plan: DispatchPlanDetail, now: string): DispatchPoint`
  - `checkPlanCompleteness(plan: DispatchPlanDetail): { ok: boolean; message: string }`

**Steps:**
- [x] Write failing tests for action selection, status display, publishability, current point selection, and 96-point completeness.
- [x] Run the compiled Node test and verify it fails before implementation.
- [x] Implement the view-model helpers.
- [x] Run the test and verify it passes.

### Task 2: API Client Actions

**Files:**
- Modify: `apps/web/src/api/client.ts`

**Interfaces:**
- Consumes: existing `request<T>()`
- Produces:
  - `api.publishDispatchPlan(planId: string): Promise<DispatchPlanDetail>`
  - `api.recalculateDispatchPlan(planId: string): Promise<DispatchPlanDetail>`

**Steps:**
- [x] Add API client methods for publish and recalculate.
- [x] Run frontend build/type verification.

### Task 3: Dispatch Page UI

**Files:**
- Modify: `apps/web/src/App.tsx`

**Interfaces:**
- Consumes: view-model helpers from Task 1 and API methods from Task 2
- Produces: Single app with `dashboard` and `dispatch` page modes

**Steps:**
- [x] Add page switch in the app header.
- [x] Move existing dashboard rendering into a `DashboardPage` component.
- [x] Add `DispatchPage` with plan list, detail header, action buttons, chart, benefit cards, and 96-point table.
- [x] Implement loading, empty, error, and operation states.
- [x] Ensure publish/recalculate refresh list and selected detail.

### Task 4: Verification And Docs

**Files:**
- Modify: `README.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Steps:**
- [x] Run view-model test.
- [x] Run `npm run build`.
- [x] Run backend regression, lint, type check, and clock check.
- [x] Verify desktop and mobile screenshots against local API data.
- [x] Update S1-09 status and known limits.

## Self-Review

- No placeholders.
- No frontend authoritative numeric calculations.
- All action buttons call S1-07 APIs.
- 96-point table displays API values directly.
