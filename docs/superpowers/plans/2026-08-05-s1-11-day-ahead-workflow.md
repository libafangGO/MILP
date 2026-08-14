# S1-11 Day-Ahead Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a synchronous day-ahead workflow API that runs scenario generation, load/PV forecasts, optimization, and simulation publish for one plan date.

**Architecture:** Add a focused workflow service in the API layer that orchestrates existing repositories and algorithm packages. Add a small router under `/workflows`; do not introduce queues or background schedulers yet.

**Tech Stack:** FastAPI, SQLAlchemy repositories, `energy_simulator`, `energy_forecasting`, `energy_optimizer`, existing `Clock`.

## Global Constraints

- Stage one only: one park, one storage asset, one day-ahead 96-point plan.
- No direct system time calls; use injected `Clock`.
- Scenario data must come from seeded Scenario generator.
- Forecast values must be written to forecast tables, not telemetry.
- Dispatch values must come from MILP optimizer.
- Publish means simulation status only; no real control channel.

---

### Task 1: Contract Test

**Files:**
- Create: `tests/contract/test_day_ahead_workflow_contract.py`

**Steps:**
- [x] Write failing test for explicit plan date day-ahead workflow.
- [x] Write failing test for default plan date from simulation clock.
- [x] Run tests and verify they fail with 404.

### Task 2: Workflow Service And Router

**Files:**
- Create: `apps/api/src/energy_api/modules/workflow/router.py`
- Modify: `apps/api/src/energy_api/main.py`

**Steps:**
- [x] Add request/response models.
- [x] Implement scenario generation, load forecast, PV forecast, optimization, publish.
- [x] Register router in the FastAPI app.
- [x] Run workflow contract tests and verify they pass.

### Task 3: Docs And Verification

**Files:**
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `README.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Steps:**
- [x] Register `/workflows/day-ahead:run` in API contract.
- [x] Update README interface list and S1-11 status.
- [x] Update maintenance log with change record.
- [x] Run full verification.

## Self-Review

- No placeholders.
- No direct system time.
- No frontend or LLM numeric decision.
- Re-running creates a new plan version instead of overwriting.
