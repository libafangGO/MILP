# Smart Solar UI Replica Design

## Goal

Build an independent, interactive Smart Solar frontend prototype under `Smart Solar` that recreates the 19 provided screenshots as a component-based multi-page dark monitoring dashboard.

## Scope

The implementation is limited to `Smart Solar`. It must not modify `apps/web`, backend services, platform contracts, optimizer code, data models, or any files outside the new Smart Solar prototype and its local documentation.

The prototype uses fixed frontend sample data that visually matches the screenshots. It does not call backend APIs, connect to real devices, calculate authoritative energy benefits, calculate dispatch plans, or change any project-wide energy-domain contract.

## Source Screenshots

The screenshots in `Smart Solar/UI` are the visual source of truth:

| Screenshot | Prototype Area |
|---|---|
| `2.png`, `3.png` | Overview |
| `4.png`, `5.png` | Summary Readings |
| `6.png`, `8.png`, `9.png`, `13.png` | Reports & Analytics |
| `10.png`, `11.png` | Asset Tables |
| `12.png` | Energy Consumption |
| `14.png`, `15.png` | CO2 Savings |
| `16.png`, `17.png`, `18.png`, `19.png` | PV Inverter Management |
| `20.png` | BESS Management |
| `21.png` | Meter Management |

The goal is a close component recreation, not a screenshot background overlay.

## Architecture

Create a standalone React + Vite + TypeScript app in `Smart Solar`. The app uses client-side routing/state to switch between pages and page variants. Shared layout components provide the dark shell, left icon navigation, top toolbar, cards, tables, chart frames, filter panels, and guide popovers.

Page-specific modules assemble those shared components with deterministic mock data. The code should be organized so a future developer can replace mock data with real API adapters without rewriting presentation components.

## Technology

- React 18
- Vite
- TypeScript with strict mode
- ECharts for charts
- Lucide React for icons
- Plain CSS modules or global CSS files inside the Smart Solar project
- Vitest for lightweight view-model and interaction tests

## Page Design

### Overview

Recreate the monitoring homepage shown in `2.png` and `3.png`: left product navigation, top toolbar, platform card, current metric cards, central energy network visual, daily power bars, daily power generation summary, energy comparison, and power generation trend chart.

Interactions:

- Left navigation opens other prototype pages.
- Search input accepts text and keeps visible state.
- Guide popover supports back, next, and close.
- Chart hover displays tooltips.
- Metric cards highlight on hover.

### Summary Readings

Recreate the performance snapshot in `4.png` and the scrolled/expanded reading layout in `5.png`: configurable filters, summary cards, battery SOC, generation report bars, meter readings, and dashed threshold lines.

Interactions:

- Data-range and device filters update selected states.
- The guide popover can move through steps.
- Meter groups can be expanded or collapsed.

### Reports & Analytics

Recreate `6.png`, `8.png`, `9.png`, and `13.png`: left configurable tree, report checklist, comparative analysis line chart, chart mode controls, zoom slider, and export/share controls.

Interactions:

- Report tree items can be checked and unchecked.
- Chart view buttons switch active mode.
- Zoom range slider changes visual range state.
- Guide popover supports multiple placements matching the screenshot sequence.

### Asset Tables

Recreate `10.png` and `11.png`: analytics table groups for consumption, meter readings, and PV inverter readings, plus filters for data range and device type.

Interactions:

- Time range pills switch active state.
- Device type selector filters visible table sections.
- Table rows highlight on hover.

### Energy Consumption

Recreate `12.png`: high-level consumption KPI cards and a large line chart with time range controls.

Interactions:

- Time grain buttons switch selected state.
- Chart hover shows consumption values.
- The guide step can be advanced and closed.

### CO2 Savings

Recreate `14.png` and `15.png`: carbon-intensity cards, energy comparison, projection trend, income-generated chart, and Sankey-style energy source breakdown.

Interactions:

- Time range buttons update active state.
- Chart hover tooltips appear.
- Guide popover supports the screenshot step.

### PV Inverter Management

Recreate `16.png`, `17.png`, `18.png`, and `19.png`: product cards, operating status, metrics list, performance overview line chart, DC string performance bars, system efficiency, and operating status legend.

Interactions:

- Product tabs switch between inverter variants shown in screenshots.
- Metric tabs switch active chart labels.
- Add Product button opens a lightweight modal.
- Guide popover supports voltage/current/power guidance steps.

### BESS Management

Recreate `20.png`: battery product card, performance chart with battery power and state of charge, status filters, and Add Product action.

Interactions:

- Status filter chips update active state.
- Chart hover shows SOC and power values.
- Add Product opens the shared modal.

### Meter Management

Recreate `21.png`: meter product card and voltage/power performance chart.

Interactions:

- Status filter chips update active state.
- Chart hover shows voltage and power values.
- Add Product opens the shared modal.

## Shared Components

- `AppShell`: full-screen dark layout with sidebar, topbar, content region, and responsive constraints.
- `Sidebar`: icon navigation with active indicator and compact labels.
- `Topbar`: title context, search input, status icons, and user avatar.
- `Panel`: dark card container with small title and optional actions.
- `MetricCard`: KPI value, unit, delta, color accent, and hover state.
- `GuidePopover`: white onboarding tooltip with step count, back, next, and close controls.
- `ChartPanel`: ECharts wrapper with consistent dark theme and tooltip styling.
- `FilterPanel`: compact checkbox/tree/filter controls.
- `DataTable`: dense dark table with grouped headers and hover states.
- `ProductCard`: device summary card for inverter, BESS, and meter pages.
- `AddProductModal`: non-persistent prototype modal.

## Data Model

Use local TypeScript data modules:

- `pages`: route id, label, screenshot references, and default guide step.
- `metrics`: KPI labels, values, units, deltas, colors.
- `series`: deterministic chart arrays for bars, lines, SOC, generation, CO2, PV strings, BESS, and meter data.
- `assets`: PV inverter, BESS, meter, meter-building, and platform asset summaries.
- `guides`: page-specific guide copy, placement, and current step metadata.

All values are display fixtures. They must be named as display data, not as authoritative optimization results.

## Responsiveness

The primary target is the screenshot aspect ratio of 2560 x 1347. The app should scale cleanly at desktop widths down to 1440 px. At narrower widths, content may stack vertically while preserving sidebar navigation and avoiding text overlap.

## Quality Bar

- The app builds successfully with `npm run build`.
- Core view-model helpers are covered by Vitest.
- The local dev server can run from `Smart Solar`.
- No files outside `Smart Solar` and approved docs are modified.
- No `TODO`, `FIXME`, or silent placeholder behavior is introduced.
- The UI does not show charging piles, V2G, real-device control, or platform dispatch instructions.

## Out Of Scope

- Backend API integration.
- Authentication.
- Real telemetry ingestion.
- Real device control.
- Energy optimization, SOC calculation, tariff calculation, or authoritative benefit calculation.
- Editing global platform contracts.
- Modifying the existing `apps/web` frontend.
