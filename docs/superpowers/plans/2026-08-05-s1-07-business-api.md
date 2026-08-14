# S1-07 Business API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the S1-07 business API loop from forecasts to optimization runs, dispatch plans, benefit summaries, and dashboard aggregation endpoints.

**Architecture:** Keep the API as the existing FastAPI modular monolith. Add persistence tables and repositories for snapshots, optimization runs, dispatch plans, dispatch points, and benefits. The API layer assembles immutable `SnapshotContent`, calls the pure S1-06 optimizer, validates before persistence, and exposes read-only aggregation endpoints for the frontend.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Pydantic, SQLite tests, Alembic, Pyomo + HiGHS via `energy-optimizer`.

## Global Constraints

- Stage one only: no demand charge, rolling optimization, quantile forecasts, multi-storage, HVAC, production load, demand response, charging piles, or V2G.
- Dispatch numbers must come from the MILP solver, never from language model or frontend calculations.
- Time grid is 15 minutes and one day is exactly 96 points.
- All timestamps are timezone-aware; API uses ISO 8601 with offset, storage uses UTC.
- `storage.power` is positive for discharge and negative for charge; stored variables are `charge_kw >= 0` and `discharge_kw >= 0`.
- Published plans, forecast results, and model versions are append-only; recalculation creates a new version.
- No direct `datetime.now()`, `Date.now()`, or `time.time()` in business or algorithm code.
- Tests must be written and observed failing before implementation.

---

### Task 1: Persistence Models And Repository

**Files:**
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `migrations/versions/0001_initial.py`
- Create: `apps/api/src/energy_api/repositories/optimization_repository.py`
- Test: `tests/unit/test_optimization_repository.py`

**Interfaces:**
- Produces: `OptimizationRepository.create_success(result, snapshot_id, snapshot_checksum, snapshot_payload, sim_time) -> StoredOptimization`
- Produces: `OptimizationRepository.get_run(run_id) -> StoredOptimizationRun`
- Produces: `OptimizationRepository.get_plan(plan_id) -> StoredDispatchPlan`
- Produces: `OptimizationRepository.list_plans(park_id, plan_date | None) -> list[StoredDispatchPlanSummary]`
- Produces: `OptimizationRepository.publish_plan(plan_id) -> StoredDispatchPlan`

- [ ] **Step 1: Write failing repository test**

```python
def test_repository_persists_plan_points_and_benefit(seeded_session: Session) -> None:
    snapshot = make_optimizer_snapshot()
    result = solve_dispatch(snapshot)
    repo = OptimizationRepository(seeded_session)

    stored = repo.create_success(
        result=result,
        snapshot_id="snap_test_001",
        snapshot_checksum="checksum_001",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
    )

    fetched = repo.get_plan(stored.plan.id)
    assert fetched.plan.id == stored.plan.id
    assert len(fetched.points) == 96
    assert fetched.benefit.net_benefit_yuan == pytest.approx(result.benefit.net_benefit_yuan)
```

- [ ] **Step 2: Run test to verify RED**

Run: `uv run pytest tests/unit/test_optimization_repository.py -q`

Expected: import or attribute failure because `OptimizationRepository` does not exist.

- [ ] **Step 3: Add ORM tables**

Add `SnapshotRow`, `OptimizationRunRow`, `DispatchPlanRow`, `DispatchPointRow`, and `BenefitResultRow` to `models.py`.

- [ ] **Step 4: Update initial migration**

Add matching tables to `0001_initial.py`, with `dispatch_points` primary key `(plan_id, ts)` and indexes on plan date and run id.

- [ ] **Step 5: Implement repository conversions**

Convert rows to existing domain models: `OptimizationRun`, `DispatchPlan`, `DispatchPoint`, `BenefitResult`.

- [ ] **Step 6: Run repository tests**

Run: `uv run pytest tests/unit/test_optimization_repository.py -q`

Expected: pass.

---

### Task 2: Optimization API Create And Read

**Files:**
- Create: `apps/api/src/energy_api/modules/optimization/router.py`
- Create: `apps/api/src/energy_api/modules/optimization/__init__.py`
- Modify: `apps/api/src/energy_api/main.py`
- Modify: `apps/api/pyproject.toml`
- Test: `tests/contract/test_optimization_contract.py`

**Interfaces:**
- Consumes: `OptimizationRepository`
- Consumes: `ForecastRepository.get_run_with_points`
- Consumes: `TariffRepository.get_plan`
- Consumes: `ParkRepository.get_storage_spec`
- Produces: route `POST /api/v1/optimization/runs`
- Produces: route `GET /api/v1/optimization/runs/{run_id}`
- Produces: route `GET /api/v1/dispatch-plans/{plan_id}`
- Produces: route `GET /api/v1/dispatch-plans`

- [ ] **Step 1: Write failing contract test**

```python
def test_create_optimization_run_returns_persisted_96_point_plan(client: TestClient) -> None:
    seed_history_and_future(client)
    load_run_id = create_load_forecast(client)
    pv_run_id = create_pv_forecast(client)

    response = client.post(
        "/api/v1/optimization/runs",
        json={
            "park_id": "park_demo_001",
            "mode": "DAY_AHEAD",
            "start_time": "2026-08-05T00:00:00+08:00",
            "interval_minutes": 15,
            "forecast_run_ids": {"load": load_run_id, "pv": pv_run_id},
            "tariff_plan_id": "tariff_demo_2026",
            "objective_profile": "STAGE_1_ARBITRAGE",
            "parameter_version": "opt-param-v1",
            "initial_soc_percent": 50.0,
            "terminal_soc_policy": "EQUAL_INITIAL",
            "terminal_soc_tolerance_percent": 1.0,
        },
    )

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["status"] == "OPTIMAL"
    assert len(data["points"]) == 96
    assert data["summary"]["net_benefit_yuan"] >= 0
```

- [ ] **Step 2: Run test to verify RED**

Run: `uv run pytest tests/contract/test_optimization_contract.py -q`

Expected: `404 Not Found` for `/optimization/runs`.

- [ ] **Step 3: Implement request/response models**

Use local Pydantic models in the router. Preserve contract field names from `docs/03`.

- [ ] **Step 4: Implement snapshot assembly**

Validate matching park, matching timestamps, and 96 points before calling `solve_dispatch()`.

- [ ] **Step 5: Persist and return result**

Call repository `create_success()` and return the stored run, plan, benefit, and points.

- [ ] **Step 6: Register router and dependency**

Add `energy-optimizer` to `apps/api/pyproject.toml` and include the router in `create_app()`.

- [ ] **Step 7: Run contract tests**

Run: `uv run pytest tests/contract/test_optimization_contract.py -q`

Expected: pass.

---

### Task 3: Publish And Recalculate

**Files:**
- Modify: `apps/api/src/energy_api/modules/optimization/router.py`
- Modify: `apps/api/src/energy_api/repositories/optimization_repository.py`
- Test: `tests/contract/test_optimization_contract.py`

**Interfaces:**
- Produces: route `POST /api/v1/dispatch-plans/{plan_id}:publish`
- Produces: route `POST /api/v1/dispatch-plans/{plan_id}:recalculate`

- [ ] **Step 1: Write failing publish test**

```python
def test_publish_plan_changes_status_without_changing_points(client: TestClient) -> None:
    created = create_optimization_run(client)
    plan_before = client.get(f"/api/v1/dispatch-plans/{created['plan_id']}").json()["data"]

    response = client.post(f"/api/v1/dispatch-plans/{created['plan_id']}:publish")

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "PUBLISHED_SIMULATION"
    plan_after = client.get(f"/api/v1/dispatch-plans/{created['plan_id']}").json()["data"]
    assert plan_after["points"] == plan_before["points"]
```

- [ ] **Step 2: Write failing recalculation test**

```python
def test_recalculate_creates_new_version_and_keeps_original(client: TestClient) -> None:
    created = create_optimization_run(client)

    response = client.post(
        f"/api/v1/dispatch-plans/{created['plan_id']}:recalculate",
        json={"terminal_soc_tolerance_percent": 1.0},
    )

    assert response.status_code == 201
    recalculated = response.json()["data"]
    assert recalculated["plan_id"] != created["plan_id"]
    assert recalculated["version"] == created["version"] + 1
    original = client.get(f"/api/v1/dispatch-plans/{created['plan_id']}").json()["data"]
    assert original["version"] == created["version"]
```

- [ ] **Step 3: Run tests to verify RED**

Run: `uv run pytest tests/contract/test_optimization_contract.py -q`

Expected: publish and recalculate endpoints missing.

- [ ] **Step 4: Implement publish**

Allow `VALIDATED` and already `PUBLISHED_SIMULATION`. Reject `FAILED` with `422`.

- [ ] **Step 5: Implement recalculation**

Read snapshot JSON, rebuild `SnapshotContent`, apply allowed parameter overrides, solve again, and persist with next version.

- [ ] **Step 6: Run contract tests**

Run: `uv run pytest tests/contract/test_optimization_contract.py -q`

Expected: pass.

---

### Task 4: Dashboard Aggregation APIs

**Files:**
- Create: `apps/api/src/energy_api/modules/dashboard/router.py`
- Create: `apps/api/src/energy_api/modules/dashboard/__init__.py`
- Create: `apps/api/src/energy_api/modules/assets/router.py`
- Create: `apps/api/src/energy_api/modules/assets/__init__.py`
- Modify: `apps/api/src/energy_api/main.py`
- Modify: `apps/api/src/energy_api/repositories/park_repository.py`
- Modify: `apps/api/src/energy_api/repositories/optimization_repository.py`
- Test: `tests/contract/test_business_api_contract.py`

**Interfaces:**
- Produces: route `GET /api/v1/benefits/summary`
- Produces: route `GET /api/v1/parks/{park_id}/overview`
- Produces: route `GET /api/v1/parks/{park_id}/energy-flow`
- Produces: route `GET /api/v1/assets`
- Produces: route `PUT /api/v1/assets/{asset_id}/availability`

- [ ] **Step 1: Write failing benefits test**

```python
def test_benefits_summary_returns_latest_plan_benefit(client: TestClient) -> None:
    created = create_optimization_run(client)

    response = client.get("/api/v1/benefits/summary", params={"park_id": "park_demo_001"})

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["plan_id"] == created["plan_id"]
    assert data["net_benefit_yuan"] == created["summary"]["net_benefit_yuan"]
```

- [ ] **Step 2: Write failing overview and energy-flow tests**

```python
def test_overview_and_energy_flow_return_current_state(client: TestClient) -> None:
    run_scenario_for_day(client)
    create_optimization_run(client)

    overview = client.get("/api/v1/parks/park_demo_001/overview")
    flow = client.get("/api/v1/parks/park_demo_001/energy-flow")

    assert overview.status_code == 200
    assert "load_kw" in overview.json()["data"]
    assert "risk_notes" in overview.json()["data"]
    assert flow.status_code == 200
    assert len(flow.json()["data"]["branches"]) >= 3
```

- [ ] **Step 3: Write failing assets tests**

```python
def test_assets_list_and_availability_update(client: TestClient) -> None:
    listed = client.get("/api/v1/assets", params={"park_id": "park_demo_001"})
    assert listed.status_code == 200
    storage = next(asset for asset in listed.json()["data"]["items"] if asset["type"] == "STORAGE")

    updated = client.put(
        f"/api/v1/assets/{storage['id']}/availability",
        json={"status": "DERATED", "max_charge_kw": 1200.0, "max_discharge_kw": 1100.0},
    )

    assert updated.status_code == 200
    assert updated.json()["data"]["status"] == "DERATED"
    assert updated.json()["data"]["storage_spec"]["max_charge_kw"] == 1200.0
```

- [ ] **Step 4: Run tests to verify RED**

Run: `uv run pytest tests/contract/test_business_api_contract.py -q`

Expected: endpoints missing.

- [ ] **Step 5: Implement read-only aggregations**

Use stored telemetry, latest dispatch plan, and latest benefit. Do not compute authoritative benefit in the frontend or dashboard router.

- [ ] **Step 6: Implement asset availability update**

Update asset status and storage spec available power fields for future optimization. Do not update historical plans.

- [ ] **Step 7: Run contract tests**

Run: `uv run pytest tests/contract/test_business_api_contract.py -q`

Expected: pass.

---

### Task 5: Verification And Documentation

**Files:**
- Modify: `README.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`
- Optional Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md` only if examples need clarification without changing field names

**Interfaces:**
- Produces: updated project status and S1-07 change record.

- [ ] **Step 1: Run focused contract tests**

Run: `uv run pytest tests/contract/test_optimization_contract.py tests/contract/test_business_api_contract.py -q`

Expected: pass.

- [ ] **Step 2: Run full backend suite**

Run: `uv run pytest -q`

Expected: pass.

- [ ] **Step 3: Run static checks**

Run:

```powershell
uv run ruff check .
uv run mypy
uv run python scripts/check_clock_usage.py
```

Expected: all pass.

- [ ] **Step 4: Run frontend build**

Run: `npm run build` in `apps/web`

Expected: pass.

- [ ] **Step 5: Update docs**

Mark S1-07 as business API small-loop complete. Mention remaining limits: no async orchestration, no real control channel, no stage-two monthly benefits.

- [ ] **Step 6: Final review**

Check no direct system time, no telemetry pollution from forecasts or dispatch plans, no historical plan overwrite, no stage-two API additions.

## Self-Review

- Spec coverage: optimization create/read, publish, recalculate, benefits, overview, energy-flow, assets, persistence, and tests are covered.
- Placeholder scan: no placeholder terms remain as implementation requirements.
- Type consistency: repository and route names are consistent across tasks.
