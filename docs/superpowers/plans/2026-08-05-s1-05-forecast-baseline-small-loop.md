# S1-05 Forecast Baseline Small Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the S1-05 baseline forecast loop from telemetry into persisted `ForecastRun` and `ForecastPoint` records.

**Architecture:** `apps/forecasting` exposes pure baseline functions. The API module reads telemetry, calls forecasting, persists forecast runs/points, and returns queryable forecast results.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy 2.0, Pydantic domain models, pytest, SQLite tests, PostgreSQL/TimescaleDB migration.

## Global Constraints

- Stage one forecasts only P50; `p10` and `p90` remain `None`.
- A forecast horizon is exactly 24 hours at 15 minute granularity, so each run has 96 points.
- Forecast output must be stored only in forecast tables, never in `telemetry`.
- Forecasting functions are pure and do not read the database, Clock, or API state.
- Load baseline uses historical telemetry from similar time points.
- PV baseline uses irradiance and temperature telemetry to apply a physical conversion.
- No GBDT, quantile forecasts, rolling optimization, or optimizer snapshot creation in S1-05.

---

### Task 1: Pure Forecasting Baselines

**Files:**
- Create: `apps/forecasting/src/energy_forecasting/baseline.py`
- Modify: `apps/forecasting/src/energy_forecasting/__init__.py`
- Test: `tests/unit/test_forecasting_baseline.py`

**Interfaces:**
- Produces: `forecast_load_same_time_average(run_id, history, horizon_start, horizon_end) -> BaselineForecast`
- Produces: `forecast_pv_physical(run_id, weather, horizon_start, horizon_end) -> BaselineForecast`
- Produces: `BaselineForecast.points`, `BaselineForecast.metrics`

- [ ] Write failing tests for 96 point load forecast, PV night zero, PV using irradiance/temperature, WAPE metric calculation.
- [ ] Run tests and verify failure due missing module.
- [ ] Implement minimal baseline functions.
- [ ] Run unit tests until green.

### Task 2: Forecast Persistence

**Files:**
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `migrations/versions/0001_initial.py`
- Create: `apps/api/src/energy_api/repositories/forecast_repository.py`
- Modify: `apps/api/src/energy_api/repositories/__init__.py`
- Test: `tests/contract/test_forecast_contract.py`

**Interfaces:**
- Produces: `ForecastRepository.create_run(run, points)`
- Produces: `ForecastRepository.get_run(run_id)`
- Produces: `ForecastRepository.list_runs(park_id)`

- [ ] Write failing tests for persisting one run and querying it back with 96 points.
- [ ] Run tests and verify failure due missing tables/repository.
- [ ] Implement ORM rows, migration, and repository mapping.
- [ ] Run contract tests until green.

### Task 3: Forecast API

**Files:**
- Create: `apps/api/src/energy_api/modules/forecast/router.py`
- Create: `apps/api/src/energy_api/modules/forecast/__init__.py`
- Modify: `apps/api/src/energy_api/main.py`
- Modify: `apps/api/pyproject.toml`
- Modify: `pyproject.toml`
- Test: `tests/contract/test_forecast_contract.py`

**Interfaces:**
- Produces: `POST /api/v1/forecasts/runs`
- Produces: `GET /api/v1/forecasts/runs/{id}`
- Produces: `GET /api/v1/forecasts/runs`

- [ ] Write failing API tests for creating load and PV forecasts after scenario telemetry exists.
- [ ] Run API tests and verify failure due missing routes.
- [ ] Implement API orchestration and route registration.
- [ ] Run API tests until green.

### Task 4: Verification And Documentation

**Files:**
- Modify: `README.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

- [ ] Run `uv run pytest -q`.
- [ ] Run `uv run python scripts/check_clock_usage.py`.
- [ ] Run `uv run ruff check .`.
- [ ] Run `uv run mypy`.
- [ ] Run `npm run build` in `apps/web`.
- [ ] Update README and maintenance log.
