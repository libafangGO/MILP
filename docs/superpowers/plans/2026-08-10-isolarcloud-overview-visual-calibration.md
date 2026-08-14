# iSolarCloud Overview Visual Calibration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Recalibrate the Overview dashboard and rebuild its central energy-flow scene to match the supplied iSolarCloud reference more closely.

**Architecture:** Keep React and ECharts. Store device and path state as typed prototype fixtures in `isolarModel.ts`; render a single coordinate-based flow scene from that model; use CSS for isometric equipment artwork and SVG only for the connecting flow network.

**Tech Stack:** React 18, TypeScript, Vite, Vitest, ECharts, CSS, Lucide icons.

## Global Constraints

- Overview remains a prototype with fixed local fixtures.
- No real device control, charging pile, V2G, or backend integration.
- No authoritative energy or benefit calculation in the frontend.
- PV at 0 W is inactive; Grid and ES are active suppliers to Load.
- The four page tabs remain Overview, PV, ES, and Strategy.

---

### Task 1: Protect energy-flow semantics

**Files:**
- Modify: `Smart Solar/src/viewModel.test.ts`
- Modify: `Smart Solar/src/isolarModel.ts`

**Interfaces:**
- Produces: `flowDevices`, `flowPaths`, and `getFlowPathState(id)`.
- Consumes: fixed Overview fixture values only.

- [x] Add a failing test that expects active path IDs `grid-bus`, `storage-bus`, and `bus-load`, with `pv-bus` inactive.
- [x] Run `npm test -- --run` from `Smart Solar` and confirm the new assertion fails because the flow model does not exist.
- [x] Add typed device and path fixtures plus `getFlowPathState`.
- [x] Run `npm test -- --run` and confirm all tests pass.

### Task 2: Rebuild the central flow scene

**Files:**
- Modify: `Smart Solar/src/App.tsx`
- Modify: `Smart Solar/src/styles.css`

**Interfaces:**
- Consumes: `flowDevices` and `flowPaths` from Task 1.
- Produces: four device illustrations, semantic SVG paths, active flow animation, and non-overlapping labels.

- [x] Replace generic Lucide equipment icons with a unified isometric equipment asset sharing one coordinate system.
- [x] Render path state from `flowPaths` using inactive and active CSS classes.
- [x] Add directional dash animation and moving particles only to active paths.
- [x] Position Grid, Load, PV, ES, and SOC labels against the reference composition.

### Task 3: Recalibrate the dashboard proportions

**Files:**
- Modify: `Smart Solar/src/styles.css`

**Interfaces:**
- Consumes: the existing Overview component structure.
- Produces: a compact target layout that fits the full dashboard above the bottom navigation.

- [x] Reduce header, heading, fault ring, KPI ribbon, chart, contribution row, and page switcher dimensions.
- [x] Change the three-column grid to use restrained side widths, larger column gaps, and a flexible center.
- [x] Add large-screen and compact-screen rules so 1280 px preview does not crop the right column.

### Task 4: Verify the complete result

**Files:**
- Verify: `Smart Solar/src/App.tsx`
- Verify: `Smart Solar/src/styles.css`
- Verify: `Smart Solar/src/isolarModel.ts`

**Interfaces:**
- Consumes: the completed Overview implementation.
- Produces: test, build, and visual evidence.

- [x] Run `npm test -- --run` and confirm zero failures.
- [x] Run `npm run build` and confirm a successful production build.
- [x] Open the local page, wait for charts, and inspect the four device models, active and inactive paths, sidebar fit, and tab interactions.
- [x] Search the modified source for prohibited unfinished markers and direct system-time calls.
