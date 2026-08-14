# Three-Screen Energy Dashboard Rebuild Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the active frontend with three API-driven full-screen energy dashboards while preserving the existing frontend in an archive directory.

**Architecture:** Add backend display read models for daily energy aggregation, persisted MILP benefit trends, and deterministic strategy recommendations. Rebuild `apps/web` as a focused React application with a shared full-screen shell and three feature modules, reusing the approved equipment bitmap but no hard-coded operational values.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, Pydantic, pytest, React 18, TypeScript 5, Vite 5, ECharts 5, Lucide React, Vitest, Testing Library.

## Global Constraints

- All timestamps use the injected `Clock`; business code must not call system time directly.
- Daily series use 15-minute intervals and at most 96 points for one day.
- Storage power is positive for discharge and negative for charge.
- Grid import and grid export remain separate non-negative values.
- Frontend code does not calculate authoritative benefits or energy balances.
- Benefit trend values come only from persisted MILP benefit rows; missing dates remain missing.
- Old frontend files are moved intact to `archive/frontend/apps-web-legacy-20260811`.
- The repository has an unborn `main` branch, so do not create partial root commits; leave changes unstaged unless the user later requests repository initialization.

---

### Task 1: Freeze Display API Contracts

**Files:**
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `docs/08-BACKEND_API_DATA_TYPES.md`
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`
- Modify: `apps/api/src/energy_api/modules/optimization/router.py`
- Test: `tests/contract/test_business_api_contract.py`
- Test: `tests/contract/test_optimization_contract.py`

**Interfaces:**
- Produces: `DisplaySummary`, `BenefitTrend`, `StrategyRecommendation`, and `objective_profile` in `OptimizationDetailResponse`.
- Consumes: existing telemetry, park configuration, optimization, snapshot, and benefit storage.

- [ ] **Step 1: Add failing contract assertions**

Add tests that request:

```python
GET /api/v1/parks/park_demo_001/display-summary?day=2026-08-05
GET /api/v1/benefits/trend?park_id=park_demo_001&days=30
GET /api/v1/parks/park_demo_001/strategy-recommendation
```

Assert the response envelope, units, source labels, reason codes, separated import/export series, and `objective_profile` field.

- [ ] **Step 2: Run the contract tests and verify 404 or missing-field failures**

Run: `uv run pytest tests/contract/test_business_api_contract.py tests/contract/test_optimization_contract.py -q`

Expected: failures name the new routes and `objective_profile` field.

- [ ] **Step 3: Document exact contracts before implementation**

Add the approved request parameters and response fields to `docs/03` and `docs/08`. Keep the 15-minute, timezone, sign, and source semantics explicit.

- [ ] **Step 4: Add Pydantic response models and route signatures**

Define the response models in the dashboard module and expose `objective_profile: ObjectiveProfile` from `_to_detail`.

- [ ] **Step 5: Run contract tests and retain expected implementation failures**

The routes may still fail because repository aggregation is not implemented; verify the failures now occur inside the new behavior rather than at route discovery.

### Task 2: Implement Daily Display Aggregation

**Files:**
- Create: `apps/api/src/energy_api/modules/dashboard/service.py`
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`
- Modify: `apps/api/src/energy_api/repositories/telemetry_repository.py`
- Test: `tests/unit/test_dashboard_display_service.py`
- Test: `tests/contract/test_business_api_contract.py`

**Interfaces:**
- Produces: `build_display_summary(...) -> DisplaySummary`.
- Consumes: telemetry points, park configuration, latest stored plan, and simulation time.

- [ ] **Step 1: Write failing aggregation tests with a hand-checked four-point fixture**

Use four 15-minute points with literal expected kWh values. Cover load/PV/import/export totals, signed charge/discharge energy, peak timestamps, weather label, PV allocation, rates, and missing telemetry.

- [ ] **Step 2: Run the unit test and verify the import/function failure**

Run: `uv run pytest tests/unit/test_dashboard_display_service.py -q`

- [ ] **Step 3: Implement the pure aggregation service**

Use `0.25 h` explicitly, keep import/export separate, allocate PV by contemporaneous physical flow, and return `None` for values that cannot be derived rather than inventing them.

- [ ] **Step 4: Add repository support for bounded day queries**

Reuse the existing ordered telemetry query and add only the narrow helper needed by the dashboard service.

- [ ] **Step 5: Connect the display-summary route and run tests**

Run: `uv run pytest tests/unit/test_dashboard_display_service.py tests/contract/test_business_api_contract.py -q`

Expected: all daily aggregation and route tests pass.

### Task 3: Implement Benefit Trend and Strategy Recommendation

**Files:**
- Modify: `apps/api/src/energy_api/repositories/optimization_repository.py`
- Modify: `apps/api/src/energy_api/modules/dashboard/service.py`
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`
- Test: `tests/unit/test_dashboard_display_service.py`
- Test: `tests/contract/test_business_api_contract.py`

**Interfaces:**
- Produces: `latest_benefits_by_day(park_id, days, end_date)` and `recommend_strategy(...)`.
- Consumes: stored optimization profiles, immutable snapshot payloads, and MILP benefit rows.

- [ ] **Step 1: Add failing latest-version trend tests**

Create two plan versions for one day and one plan for another day. Assert that the trend includes only the latest version for each date and never fabricates a missing date.

- [ ] **Step 2: Add failing recommendation rule tests**

Cover DR configured, capacity risk, multiple active value constraints, and ordinary economic operation with literal expected profile and reason codes.

- [ ] **Step 3: Run the tests and verify expected failures**

Run: `uv run pytest tests/unit/test_dashboard_display_service.py tests/contract/test_business_api_contract.py -q`

- [ ] **Step 4: Implement repository query and pure recommendation rules**

Use the latest stored plan and its snapshot. Recommendation reads configuration only; it does not solve or publish a plan.

- [ ] **Step 5: Connect routes and run backend checks**

Run: `uv run pytest tests/unit/test_dashboard_display_service.py tests/contract/test_business_api_contract.py tests/contract/test_optimization_contract.py -q`

Expected: all tests pass.

### Task 4: Archive the Legacy Frontend and Establish the New App

**Files:**
- Move: `apps/web` to `archive/frontend/apps-web-legacy-20260811`
- Create: `apps/web/package.json`
- Create: `apps/web/tsconfig.json`
- Create: `apps/web/vite.config.ts`
- Create: `apps/web/index.html`
- Create: `apps/web/src/main.tsx`
- Create: `apps/web/src/app/App.tsx`
- Create: `apps/web/src/app/routes.ts`
- Create: `apps/web/src/styles/tokens.css`
- Create: `apps/web/src/styles/global.css`
- Test: `apps/web/src/app/routes.test.ts`

**Interfaces:**
- Produces: `PageId = "overview" | "coordination" | "strategy"`, `readPageFromHash`, and `navigateToPage`.
- Consumes: no feature data yet.

- [ ] **Step 1: Verify source and target paths before moving**

Resolve both absolute paths and confirm the target is under `archive/frontend` and does not exist.

- [ ] **Step 2: Move the complete old frontend**

Use one PowerShell `Move-Item -LiteralPath` operation. Verify the archived `package.json`, source tree, and lock file exist afterward.

- [ ] **Step 3: Write a failing route test**

Assert valid hash routes and fallback to `overview` for unknown hashes.

- [ ] **Step 4: Run the frontend test and verify failure**

Run: `npm test -- --run src/app/routes.test.ts`

- [ ] **Step 5: Create the minimal Vite project and route implementation**

Add React, ECharts, Lucide, Vitest, jsdom, and Testing Library. Preserve the `/api` proxy and port `5173`.

- [ ] **Step 6: Install dependencies and run the route test**

Run: `npm install` then `npm test -- --run src/app/routes.test.ts`

Expected: pass.

### Task 5: Build Typed API and Presentation View Models

**Files:**
- Create: `apps/web/src/api/schema.ts`
- Create: `apps/web/src/api/client.ts`
- Create: `apps/web/src/api/types.ts`
- Create: `apps/web/src/components/StateView.tsx`
- Create: `apps/web/src/features/shared/viewModel.ts`
- Create: `apps/web/src/features/strategy/viewModel.ts`
- Test: `apps/web/src/features/shared/viewModel.test.ts`
- Test: `apps/web/src/features/strategy/viewModel.test.ts`

**Interfaces:**
- Produces: typed API methods, `formatPower`, `formatEnergy`, `formatCurrency`, `weatherLabel`, `actionSegments`, and `strategyPresentation`.
- Consumes: documented backend envelopes and exact API fields.

- [ ] **Step 1: Start the local API and generate OpenAPI types**

Run the project API against the development database, then run `npm run gen:api` from `apps/web`.

- [ ] **Step 2: Write failing view-model tests**

Use literal fixtures to cover units, reason-code mapping, storage sign presentation, consecutive timeline segmentation, empty arrays, and unknown reason-code fallback.

- [ ] **Step 3: Run tests and verify missing-function failures**

Run: `npm test -- --run src/features/shared/viewModel.test.ts src/features/strategy/viewModel.test.ts`

- [ ] **Step 4: Implement typed API and view models**

Keep calculations presentation-only. API errors retain server messages. Do not duplicate backend benefit or energy formulas.

- [ ] **Step 5: Run tests and typecheck**

Run: `npm test -- --run` and `npm run typecheck`.

### Task 6: Build the Shared Full-Screen Shell

**Files:**
- Create: `apps/web/src/components/AppShell.tsx`
- Create: `apps/web/src/components/KpiStrip.tsx`
- Create: `apps/web/src/components/BottomNav.tsx`
- Create: `apps/web/src/components/Panel.tsx`
- Create: `apps/web/src/components/EnergyFlowScene.tsx`
- Create: `apps/web/src/components/Charts.tsx`
- Copy: `Smart Solar/src/assets/isolar-equipment.png` to `apps/web/src/assets/energy-equipment.png`
- Modify: `apps/web/src/styles/global.css`
- Test: `apps/web/src/components/AppShell.test.tsx`

**Interfaces:**
- Produces: stable shell slots for top bar, KPI strip, page body, and bottom navigation.
- Consumes: page identity, common header model, and child content.

- [ ] **Step 1: Write failing shell tests**

Assert exactly three navigation commands, simulation time with timezone, stale state labeling, and a full-screen icon button with accessible name.

- [ ] **Step 2: Run test and verify failure**

Run: `npm test -- --run src/components/AppShell.test.tsx`

- [ ] **Step 3: Implement shell and shared components**

Use compact typography, semantic colors, maximum 8px radii, stable dimensions, and no nested cards.

- [ ] **Step 4: Add reduced-motion and responsive CSS**

Keep 1920x1080 and 1440x810 in three columns; stack below the narrow breakpoint without clipping text.

- [ ] **Step 5: Run component tests and build**

Run: `npm test -- --run src/components/AppShell.test.tsx` and `npm run build`.

### Task 7: Implement 运行概览

**Files:**
- Create: `apps/web/src/features/overview/OverviewPage.tsx`
- Create: `apps/web/src/features/overview/useOverviewData.ts`
- Create: `apps/web/src/features/overview/charts.ts`
- Create: `apps/web/src/features/overview/OverviewPage.test.tsx`
- Modify: `apps/web/src/app/App.tsx`
- Modify: `apps/web/src/styles/global.css`

**Interfaces:**
- Produces: the complete overview page.
- Consumes: configuration, overview, display summary, benefit trend, benefit summary, energy flow, and latest plan APIs.

- [ ] **Step 1: Write failing ready/empty/error/stale page tests**

Assert the six KPI labels, simulated trend label, next-day plan empty copy, retry action, and stale overlay.

- [ ] **Step 2: Run test and verify failure**

Run: `npm test -- --run src/features/overview/OverviewPage.test.tsx`

- [ ] **Step 3: Implement data loader and page sections**

Fetch independent panels concurrently, preserve successful data when one optional panel fails, and render the central equipment scene with API power values.

- [ ] **Step 4: Implement the daily multi-series chart**

Show separate grid import/export lines and signed storage power with a synchronized tooltip.

- [ ] **Step 5: Run tests, typecheck, and build**

Run: `npm test -- --run`, `npm run typecheck`, and `npm run build`.

### Task 8: Implement 能源协同

**Files:**
- Create: `apps/web/src/features/coordination/CoordinationPage.tsx`
- Create: `apps/web/src/features/coordination/useCoordinationData.ts`
- Create: `apps/web/src/features/coordination/charts.ts`
- Create: `apps/web/src/features/coordination/CoordinationPage.test.tsx`
- Modify: `apps/web/src/app/App.tsx`
- Modify: `apps/web/src/styles/global.css`

**Interfaces:**
- Produces: the complete coordination page.
- Consumes: display summary and current plan data.

- [ ] **Step 1: Write failing page tests**

Assert six KPI labels, exact import/export separation, `截至当前仿真时刻`, unavailable peak-reduction behavior, and the four state variants.

- [ ] **Step 2: Run test and verify failure**

Run: `npm test -- --run src/features/coordination/CoordinationPage.test.tsx`

- [ ] **Step 3: Implement the three-column operating view**

Build PV summary, coordinated time-series chart, storage summary, and lower analysis band from backend values.

- [ ] **Step 4: Run tests, typecheck, and build**

Run: `npm test -- --run`, `npm run typecheck`, and `npm run build`.

### Task 9: Implement 智能策略

**Files:**
- Create: `apps/web/src/features/strategy/StrategyPage.tsx`
- Create: `apps/web/src/features/strategy/useStrategyData.ts`
- Create: `apps/web/src/features/strategy/StrategyPage.test.tsx`
- Modify: `apps/web/src/app/App.tsx`
- Modify: `apps/web/src/styles/global.css`

**Interfaces:**
- Produces: strategy selection, exact result comparison, timeline, and generation workflow.
- Consumes: recommendation, dispatch-plan list, forecast runs, tariff plan, park configuration, and optimization-run APIs.

- [ ] **Step 1: Write failing selection and state tests**

Assert four strategy buttons, recommendation reasons, no-result state, solving state, infeasible state, exact result comparison, and no automatic publication.

- [ ] **Step 2: Run test and verify failure**

Run: `npm test -- --run src/features/strategy/StrategyPage.test.tsx`

- [ ] **Step 3: Implement stored-result selection and comparison**

Group plans by `objective_profile`, select the latest version, and preserve the active valid result while another strategy solves.

- [ ] **Step 4: Implement `生成方案` using the existing optimization endpoint**

Build the request from backend configuration, paired forecasts, tariff, and current SOC. Do not call publish.

- [ ] **Step 5: Implement the 96-point action timeline**

Use presentation segmentation from Task 5 and solver reason codes.

- [ ] **Step 6: Run tests, typecheck, and build**

Run: `npm test -- --run`, `npm run typecheck`, and `npm run build`.

### Task 10: Documentation, Regression, and Visual Verification

**Files:**
- Modify: `docs/01-PRODUCT_MODULES_AND_PAGES.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`
- Modify: `README.md`
- Modify: `tests/web/` only if obsolete commands need compatibility shims

**Interfaces:**
- Produces: synchronized product documentation and verified deliverable.
- Consumes: completed backend and frontend.

- [ ] **Step 1: Update active frontend documentation and maintenance log**

Record the archived path, three routes, new API contracts, simulated-MILP benefit label, and removed display items.

- [ ] **Step 2: Run all automated checks**

Run:

```text
uv run pytest -q
uv run ruff check .
uv run mypy
uv run python scripts/check_clock_usage.py
npm test -- --run
npm run typecheck
npm run build
```

- [ ] **Step 3: Start API and frontend development servers**

Use the configured API port and frontend port `5173`. If occupied, use the next available port and report it.

- [ ] **Step 4: Verify desktop and narrow layouts in the browser**

Capture 1920x1080, 1440x810, and narrow screenshots for all three pages. Confirm nonblank charts, loaded equipment asset, no incoherent overlap, no desktop scrollbars, and readable narrow stacking.

- [ ] **Step 5: Verify interactions**

Check bottom navigation, full-screen command, retries, strategy selection, strategy generation, and that generated plans remain unpublished.

- [ ] **Step 6: Perform final diff and placeholder scan**

Check for unfinished placeholder markers, silent exception handling, hard-coded operational numbers, accidental legacy links, and direct system time use.
