# S1-11 Continuous Execution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the day-ahead workflow to run multiple simulation days and persist minimum execution points for daily review.

**Architecture:** Add an execution repository and ORM/migration table. Keep execution deterministic by copying published plan points into execution points with `ON_TRACK` status. Add a review router that reads published plans, execution points, and existing benefit results.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, existing workflow router and repositories.

## Global Constraints

- Stage one only: one park, one storage asset, day-level review.
- No direct system time calls; use injected `Clock`.
- Execution points must come from published MILP plan points.
- Benefits must come from existing `BenefitResult`, not a new frontend or review calculation.
- No real control channel, deviation injection, rolling optimization, weekly/monthly review, or stage-two APIs.

---

### Task 1: Contract Tests

**Files:**
- Modify: `tests/contract/test_day_ahead_workflow_contract.py`
- Create: `tests/contract/test_daily_review_contract.py`

**Steps:**
- [x] Add failing test for `run_days=7`.
- [x] Add failing test for daily review returning 96 execution points and benefit summary.
- [x] Run tests and verify failure.

### Task 2: Execution Persistence

**Files:**
- Modify: `apps/api/src/energy_api/db/models.py`
- Create: `apps/api/src/energy_api/repositories/execution_repository.py`
- Modify: `migrations/versions/0001_initial.py`

**Steps:**
- [x] Add `ExecutionPointRow`.
- [x] Add repository upsert/list methods.
- [x] Update migration.

### Task 3: Workflow And Review API

**Files:**
- Modify: `apps/api/src/energy_api/modules/workflow/router.py`
- Create: `apps/api/src/energy_api/modules/review/router.py`
- Modify: `apps/api/src/energy_api/main.py`

**Steps:**
- [x] Add `run_days` request field and multi-day response list.
- [x] Generate execution points after publish.
- [x] Add daily review response model and route.
- [x] Run contract tests and verify pass.

### Task 4: Docs And Verification

**Files:**
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `README.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Steps:**
- [x] Register review API and S1-11 enhanced status.
- [x] Run full verification.

## Self-Review

- No placeholders.
- Execution points are copied from published solver output.
- Re-running is idempotent for execution points and versioned for plans.
