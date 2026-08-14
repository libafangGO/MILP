# Three-Screen Energy Dashboard Rebuild Design

**Date:** 2026-08-11  
**Status:** Approved  
**Scope:** Replace the current primary frontend with three full-screen energy dashboards while preserving the old frontend in an archive directory.

## 1. Objective

Rebuild `apps/web` as a display-oriented frontend with exactly three primary pages:

1. 运行概览
2. 能源协同
3. 智能策略

The visual language follows the local iSolarCloud reference at `http://127.0.0.1:5196/`: a dark full-screen canvas, compact typography, a central energy-flow scene, dense side analytics, and fixed bottom navigation. Page content follows `energy_dashboard_wireframes.md`, with unsupported or out-of-scope items removed.

## 2. Migration Boundary

- Move the existing `apps/web` directory intact to `archive/frontend/apps-web-legacy-20260811`.
- Create a new `apps/web` project at the original path.
- Do not expose links to the legacy dashboard, dispatch, or forecast pages from the new frontend.
- Keep the archived project buildable as a historical reference.
- Reuse only approved visual assets and design ideas from `Smart Solar`; do not copy its hard-coded operational values.

## 3. Product Scope

### Included

- Three full-screen pages and bottom navigation.
- Live park, weather, telemetry, asset, forecast, dispatch, strategy, and benefit data from backend APIs.
- A 30-day benefit trend based only on persisted benefits produced by simulated MILP runs; the UI labels it `模拟统计`.
- Four backend strategy profiles:
  - `ECONOMIC_OPTIMAL` - 经济最优
  - `DEMAND_CAPACITY_CONTROL` - 需量与容量控制
  - `DEMAND_RESPONSE` - 需求响应
  - `COMPREHENSIVE_VALUE` - 综合价值
- Loading, empty, error, and stale states.
- Desktop layouts for 1920x1080 and 1440x810 plus a readable stacked narrow-screen layout.

### Excluded

- Alarm center and alarm counts.
- Emergency backup strategy.
- User-authored custom dispatch rules.
- Rolling optimization wording or behavior.
- Real equipment control.
- Frontend calculation of authoritative benefits, energy balance, or optimization results.
- Synthetic monthly benefit formulas or random frontend values.

## 4. Information Architecture

Use hash routes so the static frontend does not require server-side route fallback:

| Route | Page |
|---|---|
| `#/overview` | 运行概览 |
| `#/coordination` | 能源协同 |
| `#/strategy` | 智能策略 |

The shared shell contains:

- Brand mark and park name.
- Simulation timestamp and timezone.
- Weather summary.
- Data freshness and system status.
- Full-screen command.
- Six-item page-specific KPI strip.
- Bottom three-segment navigation.

## 5. Page Designs

### 5.1 运行概览

The KPI strip shows PV capacity, storage capacity, current load, current SOC, today's net benefit, and current strategy.

The main area uses three columns:

- Left: operational notes, today's benefit, and persisted 30-day simulated benefit bars.
- Center: the grid/load/PV/storage equipment scene with animated flow direction, current power, SOC, and charge/discharge status.
- Right: next-day strategy summary and today's energy totals.

A full-width chart below shows load, PV, grid import, grid export, and signed storage power on one time axis. If no next-day plan exists, the strategy panel shows an actionable empty state rather than fabricated results.

### 5.2 能源协同

The KPI strip shows today's PV generation, storage charge, storage discharge, grid import, park consumption, and PV self-use rate.

The main area uses three columns:

- Left: PV status, daily peak, peak time, utilization, and PV curve.
- Center: synchronized load, PV, storage, SOC, grid import, and grid export chart.
- Right: storage status, current SOC/power, daily charge/discharge, equivalent cycles, and SOC curve.

The lower analysis band shows PV allocation, storage contribution, and grid interaction. Peak reduction appears only when a compatible strategy and backend result exist. All cumulative energy and ratio values are calculated by the backend.

### 5.3 智能策略

The KPI strip shows active strategy, recommended strategy, expected net benefit, maximum grid import, terminal SOC, and equivalent cycles.

The left column contains four strategy selectors. The center explains the selected strategy's definition, applicable conditions, objective, and deterministic execution flow. The right column compares exact values from the selected plan and current plan; it does not use invented radar scores.

The bottom timeline groups the selected plan's 96 points into consecutive display segments using the signed storage-power convention. Selecting a strategy loads the latest stored result for that profile. If none exists, the page shows a clear empty result state and never fabricates a strategy outcome.

The backend recommendation rule is deterministic:

1. Recommend comprehensive value when capacity and demand-response constraints are active together.
2. Recommend demand response when only a valid DR task is configured.
3. Recommend demand/capacity control when forecast grid import approaches the configured capacity boundary.
4. Otherwise recommend economic optimal.

## 6. Backend Read Models

Add display-focused read models without changing optimization ownership.

### `GET /api/v1/parks/{park_id}/display-summary`

Query: `day` optional, defaulting to the simulation clock date.

Returns:

- Weather temperature, cloud cover, irradiance, and a deterministic Chinese weather label.
- Current telemetry and freshness.
- Daily energy totals in kWh.
- PV allocation in kWh.
- PV self-use rate and grid dependence rate.
- Peak PV and grid-import power with timestamps.
- Storage charge/discharge energy and equivalent cycles.
- Peak reduction when it can be derived from a stored plan snapshot.
- A 96-point telemetry series for the requested day.

The service uses `Clock`, the 15-minute `0.25 h` interval, and persisted telemetry. It never reads browser time.

### `GET /api/v1/benefits/trend`

Query: `park_id`, `days` with default and maximum `30`.

Returns one item per persisted MILP benefit date, deduplicated to the latest plan version for that date. No missing day is filled with an invented value. The response is explicitly marked `source="SIMULATION_MILP"` when the associated snapshot uses simulated inputs.

### `GET /api/v1/parks/{park_id}/strategy-recommendation`

Returns the recommended objective profile, deterministic reason codes, and the latest stored plan ID for each of the four profiles when available. It does not create or publish a plan.

### Existing Optimization Response

Expose `objective_profile` in optimization and dispatch-plan detail responses so the frontend can group plans by strategy without parsing snapshot payloads.

## 7. Frontend Architecture

The new frontend is organized by responsibility:

```text
apps/web/src/
  api/               generated OpenAPI types and typed client
  app/               app shell, routing, shared page loading
  components/        shell, KPI strip, panels, state views, charts
  features/overview/ overview page, loader, and view model
  features/coordination/ coordination page, loader, and view model
  features/strategy/ strategy page, loader, view model, and actions
  assets/            approved equipment-scene bitmap
  styles/            tokens, shell, responsive page styles
```

Data loaders call APIs and return explicit `loading`, `ready`, `empty`, `error`, or `stale` states. Presentation view models may format units, map reason codes to Chinese copy, and group consecutive timeline points. They may not calculate benefits, energy balances, or authoritative optimization values.

## 8. Visual System

- Base background: charcoal and neutral gray, with a restrained center lift.
- PV: warm yellow.
- Storage: green.
- Grid: blue.
- Active power flow: cyan.
- Load: neutral white/gray.
- Purple is limited to a secondary chart accent.
- Cards and panels use at most an 8px radius.
- No decorative orb or bokeh backgrounds.
- Charts use thin strokes, low-contrast grids, compact legends, and synchronized tooltips.
- Primary page headings remain compact; important numerical values use 20-30px type.
- Energy-flow animation stops when `prefers-reduced-motion` is enabled.

## 9. Error and State Handling

- Loading: stable skeleton dimensions with no layout shift.
- Empty: explain which plan or telemetry is missing and what operation creates it.
- Error: show the API message and a retry action.
- Stale: retain the last value, visibly dim the affected section, and show the delay duration.
- Strategy run: distinguish idle, solving, solved, infeasible, and failed states.
- A failed strategy run never replaces the previously displayed valid plan.

## 10. Verification

- Backend contract tests for all new read endpoints and `objective_profile` response fields.
- Unit tests for daily aggregation, latest-version benefit trend selection, weather labeling, recommendation rules, reason-code copy, and timeline segmentation.
- Frontend component tests for navigation and the four UI states.
- Existing Python and frontend regression suites.
- TypeScript typecheck and production build.
- Browser screenshots and canvas-pixel checks at 1920x1080, 1440x810, and a narrow viewport.
- Interaction checks for three-page navigation, full-screen control, strategy selection, and retry behavior.

## 11. Documentation and Compatibility

- Update `docs/01-PRODUCT_MODULES_AND_PAGES.md` to make the three-screen display frontend the active stage-one page structure.
- Update `docs/03-DOMAIN_AND_API_CONTRACTS.md` before implementing the new response fields and endpoints.
- Update `docs/08-BACKEND_API_DATA_TYPES.md` with the display read models.
- Record the migration and API changes in `docs/07-MAINTENANCE_LOG.md`.
- Existing plans, forecasts, telemetry, and benefit rows remain unchanged.
