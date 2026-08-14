# S1-10 Forecast And Scenario Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a read-only forecast and scenario page with forecast run inspection, 96-point forecast chart, scenario list, and one-day scenario run action.

**Architecture:** Extend the current single React app page switch with a third page. Add a small forecast/scenario view-model module for display-only labels and completeness checks. Extend the existing API client with forecast and scenario endpoints.

**Tech Stack:** React, TypeScript, Vite, ECharts for React, Node/TypeScript test script compiled with `tsc`.

## Global Constraints

- Stage one only: load/PV P50 baseline forecasts and seeded scenarios.
- Frontend must not calculate forecast errors, generate scenario telemetry, or write prediction values into telemetry.
- Forecast display values must come from forecast API fields.
- Scenario telemetry must come from the seeded simulator through `/scenarios/{id}:run`.
- No GBDT enhancement, P10/P90, scenario parameter editing, rolling optimization, or stage-two pages.

---

### Task 1: Forecast/Scenario View Model

**Files:**
- Create: `apps/web/src/forecast/viewModel.ts`
- Test: `tests/web/forecast-scenario-view-model.test.ts`

**Interfaces:**
- Consumes: `ForecastRun`, `ForecastRunDetail`, `Scenario`, `RunScenarioResult` from `apps/web/src/api/client.ts`
- Produces:
  - `describeForecastTarget(target: string): string`
  - `describeRunStatus(status: string): { label: string; tone: "ok" | "warn" | "muted" }`
  - `checkForecastCompleteness(detail: ForecastRunDetail): { ok: boolean; message: string }`
  - `describeScenarioKind(isBuiltin: boolean): string`
  - `summarizeScenarioRun(result: RunScenarioResult): string`

**Steps:**
- [x] Write failing tests for target labels, run status, 96-point forecast completeness, scenario kind, and run summary.
- [x] Run the compiled Node test and verify it fails before implementation.
- [x] Implement the view-model helpers.
- [x] Run the test and verify it passes.

### Task 2: API Client

**Files:**
- Modify: `apps/web/src/api/client.ts`

**Interfaces:**
- Produces:
  - `api.forecastRuns(parkId: string): Promise<ForecastRunList>`
  - `api.forecastRun(runId: string): Promise<ForecastRunDetail>`
  - `api.scenarios(): Promise<ScenarioList>`
  - `api.runScenario(scenarioId: string, startDate: string, days: number): Promise<RunScenarioResult>`

**Steps:**
- [x] Add TypeScript interfaces for forecast runs, forecast points, scenarios, and run result.
- [x] Add API client methods.
- [x] Run frontend build/type verification.

### Task 3: Forecast And Scenario UI

**Files:**
- Modify: `apps/web/src/App.tsx`

**Interfaces:**
- Consumes: view-model helpers from Task 1 and API methods from Task 2
- Produces: Third page mode `forecast`

**Steps:**
- [x] Add “预测与仿真” page switch option.
- [x] Add `ForecastScenarioPage` with forecast list, forecast detail cards, chart, scenario list, and run result notice.
- [x] Implement loading, empty, error, and operation states.
- [x] Ensure scenario run uses the current simulation date and refreshes page context.

### Task 4: Verification And Docs

**Files:**
- Modify: `README.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Steps:**
- [x] Run forecast/scenario view-model test.
- [x] Run `npm run build`.
- [x] Run backend regression, lint, type check, and clock check.
- [x] Verify desktop and mobile screenshots against local API data.
- [x] Update S1-10 status and known limits.

## Self-Review

- No placeholders.
- No frontend authoritative numeric calculations.
- Forecast values and scenario results are API-backed.
- P10/P90 and scenario editing remain out of scope.
