# S1-04 Simulator Small Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the S1-04 scenario and simulator loop: built-in scenarios, deterministic weather/load/PV generation, scenario APIs, and telemetry persistence.

**Architecture:** The simulator remains a pure package that accepts a `Scenario`, date range, and default park capabilities, then returns domain `TelemetryPoint` values. The API owns persistence and exposes scenario management/run endpoints, reusing the existing telemetry repository for writes.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy 2.0, Pydantic domain models, pytest, SQLite test DB, PostgreSQL/TimescaleDB migration.

## Global Constraints

- Stage one only: one park, one total load, one PV, one storage system.
- Generated telemetry uses 15 minute intervals; one day has exactly 96 points.
- Timezone is `Asia/Shanghai`; storage uses UTC-normalized timestamps through existing repository helpers.
- Random data must come from fixed-seed `Scenario` generation and be reproducible for the same `(scenario_id, seed, version)`.
- PV must be caused by irradiance; load must respond to temperature and shift schedule.
- No direct `datetime.now()` / `Date.now()` / `time.time()` outside the Clock service.
- Do not implement forecasting, optimization, rolling dispatch, demand management, charging piles, V2G, HVAC as a modeled resource, or real device control.

---

### Task 1: Simulator Pure Generation

**Files:**
- Create: `apps/simulator/src/energy_simulator/generator.py`
- Modify: `apps/simulator/src/energy_simulator/__init__.py`
- Test: `tests/unit/test_simulator_generator.py`

**Interfaces:**
- Consumes: `energy_domain.scenario.Scenario`
- Produces: `generate_scenario_telemetry(scenario: Scenario, start: date, days: int = 1) -> SimulatedTelemetryBatch`
- Produces: `SimulatedTelemetryBatch.points: list[TelemetryPoint]`
- Produces: `SimulatedTelemetryBatch.fingerprint: str`

- [ ] Write failing tests for deterministic hashes, 96-point/day completeness per metric, night PV = 0, PV/irradiance correlation > 0.95, S02 load > S01, S04 PV ramp drop > 40%.
- [ ] Run the new test file and verify failure due missing generator.
- [ ] Implement deterministic weather, PV, and load generation with one RNG seeded from scenario id/seed/version.
- [ ] Run the simulator tests and verify they pass.

### Task 2: Scenario Persistence And Seed

**Files:**
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `migrations/versions/0001_initial.py`
- Create: `apps/api/src/energy_api/repositories/scenario_repository.py`
- Modify: `apps/api/src/energy_api/seed/default_park.py`
- Modify: `apps/api/src/energy_api/seed/seeder.py`
- Test: `tests/contract/test_scenario_contract.py`

**Interfaces:**
- Produces: `ScenarioRepository.list_scenarios() -> list[Scenario]`
- Produces: `ScenarioRepository.create_copy(source_id: str, new_id: str, name: str) -> Scenario`
- Produces: built-in rows `scn_S01` to `scn_S06`

- [ ] Write failing tests that bootstrap seed creates six built-ins and prevents mutation of built-in scenario ids.
- [ ] Run the scenario contract tests and verify failure due missing table/repository.
- [ ] Add scenario ORM, migration, repository, and seed data.
- [ ] Run the scenario contract tests and verify they pass.

### Task 3: Scenario API Run Loop

**Files:**
- Create: `apps/api/src/energy_api/modules/scenario/router.py`
- Create: `apps/api/src/energy_api/modules/scenario/__init__.py`
- Modify: `apps/api/src/energy_api/main.py`
- Modify: `apps/api/src/energy_api/repositories/telemetry_repository.py` if batch helpers are needed
- Test: `tests/contract/test_scenario_contract.py`

**Interfaces:**
- Produces: `GET /api/v1/scenarios`
- Produces: `POST /api/v1/scenarios`
- Produces: `POST /api/v1/scenarios/{id}:run`

- [ ] Write failing API tests for scenario listing, copying a scenario, and running one day into telemetry.
- [ ] Run the API tests and verify failure due missing routes.
- [ ] Implement routes using `ScenarioRepository`, `generate_scenario_telemetry`, and existing telemetry upsert.
- [ ] Run API tests and verify they pass.

### Task 4: Verification And Documentation

**Files:**
- Modify: `docs/07-MAINTENANCE_LOG.md`
- Modify: `README.md`

- [ ] Run `uv run pytest`.
- [ ] Run `uv run python scripts/check_clock_usage.py`.
- [ ] Run `uv run ruff check .`.
- [ ] Run `uv run mypy`.
- [ ] Run `npm run build` in `apps/web`.
- [ ] Update maintenance log and README to mark S1-04 small loop complete and list remaining S1-04 stretch items, if any.
