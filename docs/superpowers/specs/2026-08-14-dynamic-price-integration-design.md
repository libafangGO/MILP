# Dynamic Price Integration Design

## Goal

Replace the current fixed TOU-style demo tariff used by the Germany/Europe simulation views and MILP snapshots with a 96-point dynamic price curve, while keeping the existing tariff plan as a compatibility fallback.

## Current State

- The backend currently exposes `tariff_eu_de_lu_demo_2026` as a fixed time-of-use tariff.
- The overview page "节点电价" chart expands `tariff.periods` into a stepped 96-point curve.
- MILP snapshots currently receive `tariff_price_yuan_per_kwh` from the effective tariff plan.
- CityLearn data under `data/external/citylearn/baeda_3dem/pricing.csv` contains hourly electricity pricing columns, including `Electricity Pricing [$/kWh]`.

## Proposed Data Source

Use `data/external/citylearn/baeda_3dem/pricing.csv` as the first dynamic price provider:

- Source column: `Electricity Pricing [$/kWh]`
- Normalize hourly values to 15-minute points by expanding each hourly value into four 15-minute intervals.
- Map the dataset cyclically or by business date using the same deterministic approach already used by the CityLearn telemetry provider.
- Keep the project display unit as `元/kWh` for now, using the same numeric scale as imported data unless a separate exchange-rate rule is later approved.

## Backend Design

Add a dynamic price provider/adaptor that returns a 96-point price curve for a requested date:

- Input: `plan_date`
- Output: `list[float]` with exactly 96 points
- Fallback: effective `TariffPlan.price_at()` when the dynamic price file is unavailable

Use the dynamic curve in:

- Day-ahead workflow snapshot creation
- Direct optimization run snapshot creation if no explicit override is supplied
- A read API for frontend display, such as `/api/v1/tariffs/dynamic?park_id=...&day=YYYY-MM-DD`

Do not remove the existing tariff plan table or current tariff endpoints. They remain useful for compatibility, fallback, and future manually configured tariff plans.

## Frontend Design

Update the overview page tariff chart:

- Replace the stepped fixed TOU curve with the dynamic 96-point price curve for the selected/current display day.
- Keep the chart title as "节点电价" or rename to "动态电价"; this is a UI copy choice.
- Show the dynamic source in the note, for example `CityLearn dynamic price`.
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

- Dynamic price provider returns exactly 96 non-negative points for normal days and DST transition dates.
- Overview tariff chart uses the dynamic price API, not `tariff.periods`.
- MILP snapshots persist the dynamic 96-point price vector.
- Stored dispatch plans remain 96 points.
- Backend tests cover dynamic price fallback and CityLearn-backed price loading.
- Frontend build passes.

## Deferred Decisions

- Whether to convert `$/kWh` to `元/kWh` using a fixed exchange rate.
- Whether to later replace CityLearn pricing with ENTSO-E or EPEX day-ahead price data.
- Whether "实时价格" should be modeled as intraday prices for rolling optimization in later phases.
