# Dynamic Price Integration Design

## Goal

Replace the current fixed TOU-style demo tariff used by the Germany/Europe simulation views and MILP snapshots with a 96-point dynamic price curve.

## Current State

- The backend currently exposes `tariff_eu_de_lu_demo_2026` as a fixed time-of-use tariff.
- The overview page "节点电价" chart expands `tariff.periods` into a stepped 96-point curve.
- MILP snapshots currently receive `tariff_price_yuan_per_kwh` from the effective tariff plan.
- CityLearn data under `data/external/citylearn/baeda_3dem/pricing.csv` contains a short repeated hourly pricing curve and is no longer sufficient for strategy comparison.
- ENTSO-E DE_LU day-ahead prices are available through `entsoe-py` for the required source window.

## Proposed Data Source

Use ENTSO-E DE_LU day-ahead prices as the dynamic price provider:

- Source window: `2025-10-11` through `2026-07-31`.
- Runtime cache: `data/external/entsoe/de_lu_day_ahead_2025-10-11_2026-07-31.csv`.
- Mapping rule: target `2026-01-01` uses source `2025-10-11`; each later target day uses the next source day.
- Unit: `EUR/kWh`, converted from ENTSO-E `EUR/MWh` by dividing by 1000. Existing transitional fields still contain `yuan` in their names until the broader contract rename happens.
- DST handling: if a source day contains 92 or 100 quarter-hour points, resample by order to exactly 96 points before returning data to the API or MILP.

## Backend Design

Add a dynamic price provider/adaptor that returns a 96-point price curve for a requested date:

- Input: `plan_date`
- Output: `list[float]` with exactly 96 points
- Missing cache is a configuration error; the backend should not silently fall back to the old CityLearn pricing path.

Use the dynamic curve in:

- Day-ahead workflow snapshot creation
- Direct optimization run snapshot creation if no explicit override is supplied
- A read API for frontend display, such as `/api/v1/tariffs/dynamic?park_id=...&day=YYYY-MM-DD`

Do not remove the existing tariff plan table or current tariff endpoints. They remain useful for compatibility, export price configuration, and future manually configured tariff plans.

## Frontend Design

Update the overview page tariff chart:

- Replace the stepped fixed TOU curve with the dynamic 96-point price curve for the selected/current display day.
- Keep the chart title as "节点电价" or rename to "动态电价"; this is a UI copy choice.
- Show the dynamic source in the note, for example `ENTSOE DE_LU shifted day-ahead`.
- Keep the same visual style: one line with filled area, `元/kWh` unit, 96 points on the x-axis.

Update strategy page price input display:

- The "预测与电价" panel should show the same dynamic price curve used by the MILP snapshot for the selected strategy date.
- Avoid mixing fixed TOU display with dynamic MILP inputs.

## MILP Impact

After this change, all newly generated MILP results will respond to dynamic prices rather than fixed peak/flat/valley periods.

Existing stored plans remain historically valid under their original snapshot payloads. To make historical charts and strategy comparisons consistent under dynamic pricing, rerun affected MILP plans after the integration is implemented.

Recommended rerun scopes:

- Short verification: `2026-01-01` to current simulation date + 1 day
- Full consistency: all of 2026, all four strategies

## Validation

Required checks before marking the change complete:

- Dynamic price provider returns exactly 96 points for normal days and DST transition dates.
- Overview tariff chart uses the dynamic price API, not `tariff.periods`.
- MILP snapshots persist the dynamic 96-point price vector.
- Stored dispatch plans remain 96 points.
- Backend tests cover shifted ENTSO-E price loading and DST normalization.
- Frontend build passes.

## Deferred Decisions

- Whether to rename transitional `yuan` fields to `eur` in a future API version.
- Whether "实时价格" should be modeled as intraday prices for rolling optimization in later phases.
