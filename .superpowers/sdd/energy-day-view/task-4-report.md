# Task 4 Report: Frontend Energy Page Timeline Selection

## Changed Files

- `apps/web/src/api/client.ts`
- `apps/web/src/hooks/useEnergyDayView.ts`
- `apps/web/src/pages/EnergyPage.tsx`
- `apps/web/src/styles.css`
- `apps/web/src/overview-panel-contract.test.ts`
- `.superpowers/sdd/energy-day-view/task-4-report.md`

## Summary

- Added `loadEnergyDayView(parkId, day, slot?)` to consume the read-only energy day view API.
- Added `useEnergyDayView.ts` with `day`, `selectedSlotStart`, and `hasManualSelection` state.
- The hook requests backend default selection without a `slot` unless the user has manually selected a chart point.
- Automatic refresh is limited to today's non-manual selection and runs on a 15-minute interval.
- Reworked `EnergyPage` so charts use `EnergyDayView.timeline` and cards, Sankey, PV, and storage panels use `EnergyDayView.snapshot`.
- Added date input, previous/today/next controls, source labels, unavailable snapshot handling, and click-to-select chart points.
- Kept chart tooltip numeric formatting integer-based for power/SOC timeline tooltips.

## Tests

- PASS: `npm --prefix apps/web exec vitest run -- src/overview-panel-contract.test.ts`
  - 8 tests passed.
- PASS: `npm --prefix apps/web run build`
  - TypeScript and Vite production build passed.
  - Vite emitted the existing large chunk warning for the ECharts bundle.
- OBSERVED FAILURE: `npm --prefix apps/web exec vitest run`
  - 20 tests passed.
  - 2 suites failed before running tests because existing suite imports cannot resolve:
    - `tests/web/dispatch-view-model.test.ts` -> `../../apps/web/src/dispatch/viewModel`
    - `tests/web/forecast-scenario-view-model.test.ts` -> `../../apps/web/src/forecast/viewModel`
  - These modules were not part of Task 4 and were not modified.

## Commit

- `feat: add energy page timeline selection`
