# S1-12 Acceptance Runner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a deterministic Stage-1 acceptance runner that executes key scenarios and writes a JSON report.

**Architecture:** Create a script that initializes an isolated database, seeds default data, calls the existing workflow service through FastAPI TestClient, validates daily outputs, and writes a JSON report. Keep report evaluation in pure functions with tests.

**Tech Stack:** Python, FastAPI TestClient, SQLite, existing API app and workflow route.

## Global Constraints

- No direct system time calls in business logic.
- Dispatch values must come from MILP workflow output.
- Report validation may check counts/status/positive benefit but must not recompute dispatch or authoritative benefits.
- Default run must include S01 seven-day continuous validation and S02-S06 one-day validations.

---

### Task 1: Report Evaluation Tests

**Files:**
- Create: `tests/unit/test_acceptance_report.py`

**Steps:**
- [x] Write failing tests for daily result pass/fail.
- [x] Write failing tests for scenario and overall report pass/fail.
- [x] Verify tests fail before implementation.

### Task 2: Acceptance Runner

**Files:**
- Create: `scripts/run_stage1_acceptance.py`

**Steps:**
- [x] Add report dataclasses and pure evaluation helpers.
- [x] Add CLI args.
- [x] Initialize isolated database and seed default park.
- [x] Run workflow via TestClient for S01-S06.
- [x] Write JSON report.

### Task 3: Docs And Verification

**Files:**
- Modify: `README.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Steps:**
- [x] Document acceptance command.
- [x] Register S1-12 status and change log.
- [x] Run script and full regression.

## Self-Review

- No placeholders.
- Report does not recalculate authoritative benefits.
- S01 covers seven continuous days.
- S02-S06 are included as acceptance scenarios.
