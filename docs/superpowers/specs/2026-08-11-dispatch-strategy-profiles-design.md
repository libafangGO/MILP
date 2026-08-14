# Dispatch Strategy Profiles Design

## Scope

Backend-only strategy switch for the current MILP optimizer. The frontend can keep using the same optimization APIs and choose an `objective_profile` plus optional parameters.

## Strategy Profiles

| Profile | Meaning | MILP behavior |
|---|---|---|
| `ECONOMIC_OPTIMAL` | Direct economic optimum | Uses energy purchase cost, export revenue, and storage degradation cost |
| `DEMAND_CAPACITY_CONTROL` | Demand and capacity control | Adds grid import cap and optional peak-demand cost |
| `DEMAND_RESPONSE` | Demand response | Adds DR variable, DR window, DR energy target, and DR execution cost |
| `COMPREHENSIVE_VALUE` | Comprehensive value | Combines energy cost, demand/capacity, DR, export, degradation, and curtailment feasibility |

## Data Contract

- Request parameters are carried in `OptimizationParameters`.
- Dispatch points expose `pv_curtail_kw` and `dr_kw`.
- Benefit results expose `dr_execution_cost_yuan`.
- All authority numbers remain produced by the optimizer backend.

## Stage Boundary

These profiles are marked as optional experimental strategy switching from `docs/dynamic-dispatch-experiments`. Stage-one acceptance still uses `STAGE_1_ARBITRAGE` as the primary closed loop.
