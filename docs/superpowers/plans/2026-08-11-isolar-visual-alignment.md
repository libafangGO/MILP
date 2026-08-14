# iSolar Visual Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restyle the active three-screen energy frontend so it is immediately recognizable as the same visual system as the local iSolar reference while preserving routes, business structure, API data, and solver-owned numbers.

**Architecture:** Keep the existing React page and data hierarchy. Replace the shared shell, panel primitives, chart theme, energy-flow presentation, and CSS composition from the bottom up so all three pages inherit one visual language; page components change only where required to expose the reference-style structure.

**Tech Stack:** React 18, TypeScript, Vite, ECharts, Lucide, Vitest, Testing Library, CSS

## Global Constraints

- Preserve `#/overview`, `#/coordination`, and `#/strategy` and all current API calls.
- Do not calculate authoritative benefits, energy balance, SOC, or dispatch values in the frontend.
- Preserve storage sign convention: positive discharge, negative charge.
- Do not copy any hard-coded operational value from `Smart Solar`.
- Preserve loading, error, empty, stale, reduced-motion, and narrow-screen behavior.
- Keep panels at 8 px radius or less; do not introduce decorative orbs or bokeh.
- The repository has no initial commit; do not create a partial root commit during this plan.

---

## File Map

- Modify `apps/web/src/components/AppShell.tsx`: reference-style header and bottom capsule navigation.
- Modify `apps/web/src/components/DashboardUi.tsx`: unframed section primitive and translucent KPI ribbons.
- Modify `apps/web/src/components/Charts.tsx`: shared iSolar ECharts theme and per-chart series styling.
- Modify `apps/web/src/components/EnergyFlowScene.tsx`: anchored labels and SVG animated paths.
- Modify `apps/web/src/features/overview/OverviewPage.tsx`: open three-zone overview composition.
- Modify `apps/web/src/features/coordination/CoordinationPage.tsx`: open PV/center/storage composition.
- Modify `apps/web/src/features/strategy/StrategyPage.tsx`: translucent selectors, open solver metrics, floating timeline.
- Modify `apps/web/src/styles/global.css`: shared visual tokens, canvas, responsive layout, reduced motion.
- Create `apps/web/src/components/visualContract.test.tsx`: shared-shell and visual-structure regression tests.
- Modify `docs/07-MAINTENANCE_LOG.md`: record the visual alignment decision and verification.

---

### Task 1: Shared Shell And Visual Contract

**Files:**
- Create: `apps/web/src/components/visualContract.test.tsx`
- Modify: `apps/web/src/components/AppShell.tsx`
- Modify: `apps/web/src/components/DashboardUi.tsx`
- Modify: `apps/web/src/styles/global.css`

**Interfaces:**
- Consumes: `AppShell` props and existing `DashboardData` unchanged.
- Produces: `.isolar-canvas`, `.title-plate`, `.kpi-ribbon`, `.visual-block`, and `.bottom-capsule` shared visual contracts.

- [x] **Step 1: Write the failing visual-structure test**

Render `AppShell` with a typed fixture and assert one `.title-plate`, one `.bottom-capsule`, exactly three navigation links, and no `.bottom-nav`. Render `KpiStrip` with six items and assert two `.kpi-ribbon` groups containing three items each.

- [x] **Step 2: Run the test and verify the old structure fails**

Run: `npm test -- --run src/components/visualContract.test.tsx`  
Expected: FAIL because the new class contracts do not exist.

- [x] **Step 3: Implement the reference-style shell**

Change the header to a 50 px three-column layout, place park name and platform copy in `.title-plate`, retain time/weather/full-screen/refresh actions, and replace the full-width icon navigation with a centered text-only `.bottom-capsule`. Split six KPIs into two translucent three-item ribbons while preserving labels and values.

- [x] **Step 4: Replace global framing tokens**

Define the layered charcoal canvas, edge shading, translucent ribbon surfaces, open `.visual-block` sections, compact headings, small metric text, silver active navigation, and focus-visible treatment. Add `prefers-reduced-motion` rules for all animated paths.

- [x] **Step 5: Run the focused test**

Run: `npm test -- --run src/components/visualContract.test.tsx`  
Expected: PASS.

---

### Task 2: Chart Theme And Energy Flow Scene

**Files:**
- Modify: `apps/web/src/components/Charts.tsx`
- Modify: `apps/web/src/components/EnergyFlowScene.tsx`
- Modify: `apps/web/src/components/visualContract.test.tsx`
- Modify: `apps/web/src/styles/global.css`

**Interfaces:**
- Consumes: `DisplaySummary`, `BenefitTrend`, `OptimizationDetail`, and `DashboardData` unchanged.
- Produces: transparent iSolar chart options and `.flow-guide` / `.flow-energy` SVG paths driven by backend power direction.

- [x] **Step 1: Extend the failing test for energy-flow structure**

Render `EnergyFlowScene` with the typed fixture and assert four `.power-label` elements, at least four `.flow-guide` paths, and active paths containing `.flow-energy`; assert node-card class `.scene-node` is absent.

- [x] **Step 2: Run the focused test and verify failure**

Run: `npm test -- --run src/components/visualContract.test.tsx`  
Expected: FAIL on the missing SVG and anchored-label contracts.

- [x] **Step 3: Implement SVG flow presentation**

Replace bordered device nodes with anchored labels and fine guide lines. Draw grid, PV, storage, and load SVG routes, activating cyan dash motion only for branches whose backend power is above the display threshold. Keep charge/discharge direction derived from the existing energy-flow response.

- [x] **Step 4: Apply one chart theme**

Use transparent charts; purple `#a56be8`, green `#20d16f`, blue `#4a83ff`, cyan `#64fff2`; 1.2-1.6 px lines; 8-10 px labels; dashed `rgba(255,255,255,.08)` grids; bottom legends; light tooltip surfaces; restrained area fills for primary PV/storage curves. Do not alter data arrays, units, or axis meaning.

- [x] **Step 5: Run focused tests and typecheck**

Run: `npm test -- --run src/components/visualContract.test.tsx src/features/shared/viewModel.test.ts`  
Run: `npm run typecheck`  
Expected: PASS.

---

### Task 3: Align All Three Page Compositions

**Files:**
- Modify: `apps/web/src/features/overview/OverviewPage.tsx`
- Modify: `apps/web/src/features/coordination/CoordinationPage.tsx`
- Modify: `apps/web/src/features/strategy/StrategyPage.tsx`
- Modify: `apps/web/src/styles/global.css`

**Interfaces:**
- Consumes: shared `.visual-block`, `.kpi-ribbon`, chart components, and unchanged page props.
- Produces: reference-style open desktop composition and stacked narrow layout for all routes.

- [x] **Step 1: Convert overview to open composition**

Place benefit blocks in the left zone, KPI ribbons and dominant energy scene in the center, strategy and energy totals in the right zone, and the power chart across the lower center/right. Remove visible outer card grids while retaining every existing value and link.

- [x] **Step 2: Convert coordination to open composition**

Place PV summary/allocation left, synchronized power/SOC chart center, storage/grid summary right, and render the three lower analyses as open blocks with compact contribution rows.

- [x] **Step 3: Convert strategy to open composition**

Use translucent selector rows at left, description plus dominant solver chart at center, exact outcome metrics at right, and a floating segmented timeline above the bottom capsule. Preserve selection and empty-result behavior.

- [x] **Step 4: Implement responsive hierarchy**

At desktop retain three zones and central emphasis. At medium width reduce gaps and scene scale. At `760px` and below stack in business order, keep the capsule fixed, enable vertical scrolling, and prevent horizontal overflow. Ensure all long Chinese labels wrap without resizing controls.

- [x] **Step 5: Run all frontend tests and build**

Run: `npm test -- --run`  
Run: `npm run typecheck`  
Run: `npm run build`  
Expected: all commands exit 0.

---

### Task 4: Browser Comparison And Documentation

**Files:**
- Modify: `apps/web/src/styles/global.css` only for defects found during comparison.
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Interfaces:**
- Consumes: running reference at `http://127.0.0.1:5196/` and active frontend at `http://127.0.0.1:5173/`.
- Produces: visually verified three-screen frontend with unchanged backend behavior.

- [x] **Step 1: Compare reference and overview at one desktop viewport**

Capture both at 1280 x 720 and compare background lift, title plate, open sections, KPI material, central focus, chart density, and capsule navigation. Revise CSS until the active page reads as the same design family.

- [x] **Step 2: Verify coordination and strategy interactions**

Navigate through all three capsule items, select `需量与容量控制`, and verify the selected description and empty-result state update without console errors.

- [x] **Step 3: Verify chart pixels and overflow**

Check every visible ECharts canvas has non-zero entropy and channel deviation. At desktop require document `scrollHeight === innerHeight`; at 390 x 844 require `scrollWidth <= innerWidth` and all content reachable by vertical scrolling.

- [x] **Step 4: Verify reduced motion**

Emulate or inspect `prefers-reduced-motion: reduce` and confirm `.flow-energy` has `animation: none`.

- [x] **Step 5: Record maintenance entry**

Document the shell, chart theme, energy-flow presentation, responsive verification, and explicit statement that APIs and numerical ownership did not change.

- [x] **Step 6: Run final verification**

Run: `npm test -- --run && npm run typecheck && npm run build` from `apps/web`.  
Run: `uv run pytest -q && uv run mypy && uv run ruff check apps packages tests` from repository root.  
Expected: all commands exit 0; only the known Starlette deprecation and Vite chunk-size warnings may remain.
