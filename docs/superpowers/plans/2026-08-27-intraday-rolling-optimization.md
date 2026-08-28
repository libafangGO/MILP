# 日内滚动优化 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在冻结日前计划与现有执行控制器之间增加每 15 分钟运行一次的剩余日滚动 MILP，并保证预测无未来数据泄漏、运行可追溯、失败可回退。

**Architecture:** 日前 `DispatchPlan` 保持不可变；短期预测只消费截止时刻以前的实测前缀；滚动优化以当前 SOC、上一实际状态和剩余预测生成独立版本化提案，只把首点交给执行控制器。控制器继续承担最终物理/承诺边界，滚动失败时使用日前当前点回退。

**Tech Stack:** Python 3.12、Pydantic v2、FastAPI、SQLAlchemy 2、Alembic、Pyomo、HiGHS、PostgreSQL、React、TypeScript、pytest、Vitest。

**Spec:** `docs/superpowers/specs/2026-08-27-intraday-rolling-optimization-design.md`

## Global Constraints

- 本功能属于阶段二；代码实施前必须先更新 `AGENTS.md`、`docs/00`、`docs/03`、`docs/06` 和 `docs/07` 完成范围授权与契约变更。
- 储能功率始终为正值放电、负值充电；充放电变量仍分别使用非负 kW。
- 日前计划始终恰为 96 个 15 分钟点；滚动提案为当前点至第 95 点的 `1..96` 个点。
- `issue_time=tau_t` 时，短期预测只能读取 `ts < tau_t` 的实测；目标区间为 `[tau_t, 24:00)`。
- 已发布日前计划、日前快照、预测和历史滚动运行只增不改。
- 日前点功率是软参考；物理边界、期末 SOC 和显式执行承诺是硬约束。
- 日内 PCS 上限使用 `intraday_reserve_ratio`，不继承日前 `dispatch_reserve_ratio`；默认值为 0。
- 日前偏差惩罚是优化器权重，不进入财务收益。
- 算法层只接受不可变快照，不查询业务数据库或直接读取 Clock。
- 前端只展示 API 结果，不计算功率、SOC、边界、收益或原因。
- 当前工作区包含大量未提交改动。执行前先建立包含当前已确认代码的基线提交；在此之前不得从旧 HEAD 创建工作树，也不得清理或覆盖现有改动。

---

### Task 1: 完成阶段二范围授权与契约冻结

**Files:**
- Modify: `AGENTS.md`
- Modify: `docs/00-ENERGY_AI_PLATFORM_MASTER_SPEC.md`
- Modify: `docs/02-SYSTEM_ARCHITECTURE.md`
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `docs/06-DEVELOPMENT_RULES_AND_BOUNDARIES.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`
- Modify: `docs/08-BACKEND_API_DATA_TYPES.md`

**Interfaces:**
- Produces additive API contracts for `POST /workflows/intraday:run`, `GET /intraday-runs`, and `GET /intraday-runs/{id}`.
- Produces exact definitions for `IntradaySnapshotContent`, `IntradayOptimizationRun`, `IntradayDispatchProposalPoint`, `ForecastPurpose`, `StorageOperatingState`, and `IntradayRequestSource`.

- [ ] **Step 1: Update scope documents before code contracts**

Record that the repository has entered the phase-two intraday rolling optimization subproject while preserving the phase-one acceptance profile. Replace the unconditional rolling-optimization prohibition with a rule that only the approved design/spec may be implemented. Keep stochastic prediction, real-device control, multi-storage and other excluded items prohibited.

- [ ] **Step 2: Add exact domain and API contracts to `docs/03` and `docs/08`**

Document these invariants verbatim in the contracts:

```text
actual telemetry available to a run: ts < data_cutoff_time
proposal timestamps: issue_time <= ts < next local midnight
unique effective run key: (park_id, issue_time)
request source: INTRADAY_MILP | DAY_AHEAD_FALLBACK
storage state: CHARGE | DISCHARGE | IDLE
```

Document additive database compatibility and the fact that rolling points never use `dispatch_points`.

- [ ] **Step 3: Register the architecture decision in `docs/07`**

Record the hierarchy, anti-leak cutoff, immutable plan/proposal split, fallback policy, financial-accounting boundary and migration compatibility.

- [ ] **Step 4: Verify document consistency**

Run: `rg -n "滚动优化|INTRADAY|data_cutoff_time|IntradaySnapshotContent" AGENTS.md docs/00-ENERGY_AI_PLATFORM_MASTER_SPEC.md docs/02-SYSTEM_ARCHITECTURE.md docs/03-DOMAIN_AND_API_CONTRACTS.md docs/06-DEVELOPMENT_RULES_AND_BOUNDARIES.md docs/07-MAINTENANCE_LOG.md docs/08-BACKEND_API_DATA_TYPES.md`

Expected: the phase-two authorization, cutoff rule, immutable proposal rule and API names are present without a remaining unconditional prohibition that contradicts the approved subproject.

- [ ] **Step 5: Commit the contract-only change**

```bash
git add AGENTS.md docs/00-ENERGY_AI_PLATFORM_MASTER_SPEC.md docs/02-SYSTEM_ARCHITECTURE.md docs/03-DOMAIN_AND_API_CONTRACTS.md docs/06-DEVELOPMENT_RULES_AND_BOUNDARIES.md docs/07-MAINTENANCE_LOG.md docs/08-BACKEND_API_DATA_TYPES.md
git commit -m "[S2-INTRADAY] freeze rolling optimization contracts"
```

### Task 2: Add intraday domain models and append-only persistence

**Files:**
- Create: `packages/domain-models/src/energy_domain/intraday.py`
- Modify: `packages/domain-models/src/energy_domain/forecast.py`
- Modify: `packages/domain-models/src/energy_domain/__init__.py`
- Create: `migrations/versions/0011_intraday_rolling.py`
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `apps/api/src/energy_api/db/__init__.py`
- Test: `tests/unit/test_intraday_domain_models.py`
- Test: `tests/unit/test_database_schema.py`

**Interfaces:**
- Produces `IntradaySnapshotContent`, `IntradayOptimizationParameters`, `IntradayOptimizationRun`, `IntradayDispatchProposalPoint` and `IntradayDispatchProposal`.
- Produces `ForecastPurpose = DAY_AHEAD | INTRADAY` and `IntradayRequestSource = INTRADAY_MILP | DAY_AHEAD_FALLBACK`.
- Produces database rows `IntradayOptimizationRunRow` and `IntradayDispatchProposalPointRow`.
- Adds nullable forecast metadata: `purpose`, `data_cutoff_time`, `base_plan_id`.

- [ ] **Step 1: Write failing variable-horizon and cutoff tests**

```python
def test_intraday_snapshot_accepts_remaining_day_horizon() -> None:
    snapshot = make_intraday_snapshot(start_index=48)
    assert len(snapshot.timestamps) == 48
    assert snapshot.timestamps[0] == snapshot.issue_time


def test_intraday_snapshot_rejects_actual_at_or_after_cutoff() -> None:
    with pytest.raises(ValidationError, match="data_cutoff_time"):
        make_intraday_snapshot(start_index=48, actual_prefix_last_ts=slot(48))
```

- [ ] **Step 2: Run tests and verify failure**

Run: `uv run pytest tests/unit/test_intraday_domain_models.py tests/unit/test_database_schema.py -q`

Expected: FAIL because intraday models and tables do not exist.

- [ ] **Step 3: Implement the domain types**

Use the following public shape:

```python
class StorageOperatingState(StrEnum):
    CHARGE = "CHARGE"
    DISCHARGE = "DISCHARGE"
    IDLE = "IDLE"


class IntradayOptimizationParameters(BaseModel):
    parameter_version: str = "intraday-opt-v1"
    intraday_reserve_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    day_ahead_deviation_penalty_yuan_per_kwh: float = Field(default=0.01, ge=0.0)
    solver_time_limit_seconds: float = Field(default=30.0, gt=0.0)
    mip_gap: float = Field(default=0.0, ge=0.0, le=1.0)


class IntradaySnapshotContent(BaseModel):
    base_plan_id: str
    base_snapshot_checksum: str
    issue_time: datetime
    data_cutoff_time: datetime
    timestamps: list[datetime]
    load_forecast_run_id: str
    pv_forecast_run_id: str
    forecast_load_kw: list[float]
    forecast_pv_kw: list[float]
    tariff_price_yuan_per_kwh: list[float]
    day_ahead_storage_power_kw: list[float]
    day_ahead_soc_percent: list[float]
    current_soc_percent: float
    previous_storage_state: StorageOperatingState
    available_charge_kw: list[float]
    available_discharge_kw: list[float]
    realized_grid_import_peak_kw: float
    remaining_dr_energy_kwh: float
    storage_spec: StorageSpec
    grid_connection: GridConnection
    parameters: IntradayOptimizationParameters
    day_ahead_parameters: OptimizationParameters
    execution_commitments: ExecutionCommitments
```

Validators require timezone-aware aligned timestamps, `1..96` continuous points, equal series lengths, nonnegative forecasts/capabilities, `issue_time == data_cutoff_time == timestamps[0]`, and same local calendar day.

- [ ] **Step 4: Add the forward-compatible migration**

Migration `0011_intraday_rolling` uses `down_revision="0010_start_cost_breakdown"` and must:

- add nullable/defaulted metadata to `forecast_runs` without rewriting points;
- create `intraday_optimization_runs` with nullable `base_plan_id`, nullable `snapshot_id` and a unique constraint on `(park_id, issue_time)`; successful runs reference the existing immutable `snapshots` table;
- create `intraday_dispatch_proposal_points` keyed by `(run_id, ts)`;
- add indexes for `(park_id, issue_time)` and `base_plan_id`;
- avoid changes to `dispatch_plans`, `dispatch_points` and historical snapshot payloads.

- [ ] **Step 5: Run model and schema tests**

Run: `uv run pytest tests/unit/test_intraday_domain_models.py tests/unit/test_database_schema.py -q`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add packages/domain-models/src/energy_domain/intraday.py packages/domain-models/src/energy_domain/forecast.py packages/domain-models/src/energy_domain/__init__.py migrations/versions/0011_intraday_rolling.py apps/api/src/energy_api/db/models.py apps/api/src/energy_api/db/__init__.py tests/unit/test_intraday_domain_models.py tests/unit/test_database_schema.py
git commit -m "[S2-INTRADAY] add rolling run domain and persistence schema"
```

### Task 3: Implement causal short-term load and PV forecasting

**Files:**
- Create: `apps/forecasting/src/energy_forecasting/intraday.py`
- Modify: `apps/forecasting/src/energy_forecasting/__init__.py`
- Modify: `apps/api/src/energy_api/repositories/telemetry_repository.py`
- Modify: `apps/api/src/energy_api/repositories/forecast_repository.py`
- Test: `tests/unit/test_intraday_forecasting.py`
- Test: `tests/unit/test_telemetry_repository.py`
- Test: `tests/unit/test_forecast_repository.py`

**Interfaces:**
- Produces `IntradayForecastParameters`, `IntradayForecastBundle(load: BaselineForecast, pv: BaselineForecast)` and `forecast_intraday_remaining_day(base_timestamps: list[datetime], base_load_kw: list[float], base_pv_kw: list[float], completed_load: list[TelemetryPoint], completed_pv: list[TelemetryPoint], data_cutoff_time: datetime, parameters: IntradayForecastParameters) -> IntradayForecastBundle`.
- Produces `TelemetryRepository.query_completed_prefix(point_ids: list[str], start: datetime, cutoff: datetime, limit: int = 20_000) -> list[TelemetryPoint]` whose SQL boundary is strictly `< cutoff`.
- Persists ForecastRun metadata with `purpose="INTRADAY"`, `data_cutoff_time` and `base_plan_id`.

- [ ] **Step 1: Write the future-mutation anti-leak test**

```python
def test_intraday_forecast_rejects_points_at_or_after_cutoff() -> None:
    cutoff = slot(48)
    with pytest.raises(ValueError, match="earlier than data_cutoff_time"):
        forecast_intraday_remaining_day(
            base_load_kw=day_ahead_load,
            base_pv_kw=day_ahead_pv,
            timestamps=day_grid,
            completed_load=actual_load[:48] + [load_point(ts=cutoff, value=999_999.0)],
            completed_pv=actual_pv[:48],
            data_cutoff_time=cutoff,
            parameters=IntradayForecastParameters(),
        )
```

Pair this with a repository test proving `query_completed_prefix()` returns the same prefix after all rows at and after the cutoff are mutated. Task 7 and Task 11 repeat the invariant through the orchestration and full-day paths.

- [ ] **Step 2: Add boundary tests**

Cover 00:00 fallback to the full日前预测, 12:00 producing 48 points, 23:45 producing one point, nonnegative load/PV, PV night zero, and repository exclusion of `ts == cutoff`.

- [ ] **Step 3: Run tests and verify failure**

Run: `uv run pytest tests/unit/test_intraday_forecasting.py tests/unit/test_telemetry_repository.py tests/unit/test_forecast_repository.py -q`

Expected: FAIL because causal intraday forecasting does not exist.

- [ ] **Step 4: Implement deterministic residual correction**

Use a frozen parameter model:

```python
@dataclass(frozen=True)
class IntradayForecastParameters:
    load_lookback_points: int = 8
    load_ewma_alpha: float = 0.35
    load_decay_points: float = 16.0
    pv_lookback_points: int = 4
    pv_ewma_alpha: float = 0.50
    pv_decay_points: float = 8.0
    pv_reference_floor_kw: float = 20.0
    pv_ratio_min: float = 0.5
    pv_ratio_max: float = 1.5
    parameter_version: str = "intraday-forecast-v1"
```

For future offset `k`, use `load_da + residual_ewma * exp(-k/load_decay_points)` and `pv_da * (1 + (ratio_ewma - 1) * exp(-k/pv_decay_points))`. Clamp both to nonnegative values and preserve zero PV where the base prediction is zero.

- [ ] **Step 5: Persist only the remaining forecast points**

Do not modify `_horizon_points()` in the stage-one baseline. The new function returns `1..96` points and uses the existing `ForecastRepository.create_run()` with additive metadata.

- [ ] **Step 6: Run tests and commit**

Run: `uv run pytest tests/unit/test_intraday_forecasting.py tests/unit/test_telemetry_repository.py tests/unit/test_forecast_repository.py -q`

Expected: PASS.

```bash
git add apps/forecasting/src/energy_forecasting/intraday.py apps/forecasting/src/energy_forecasting/__init__.py apps/api/src/energy_api/repositories/telemetry_repository.py apps/api/src/energy_api/repositories/forecast_repository.py tests/unit/test_intraday_forecasting.py tests/unit/test_telemetry_repository.py tests/unit/test_forecast_repository.py
git commit -m "[S2-INTRADAY] add causal remaining-day forecasts"
```

### Task 4: Extract a horizon-aware MILP core without changing day-ahead results

**Files:**
- Create: `apps/optimizer/src/energy_optimizer/horizon_model.py`
- Modify: `apps/optimizer/src/energy_optimizer/model.py`
- Test: `tests/unit/test_optimizer_engine.py`
- Create: `tests/algorithm/test_day_ahead_horizon_parity.py`

**Interfaces:**
- Produces internal `DispatchHorizonInput` and `_build_horizon_model(input) -> pyo.ConcreteModel`.
- Keeps public `solve_dispatch(snapshot: SnapshotContent) -> OptimizationResult` unchanged.
- Supports a caller-provided previous state for first-point startup recognition.

- [ ] **Step 1: Freeze current day-ahead outputs in parity tests**

For flat price, clear peak/valley, initial SOC lower/upper bounds, reserve ratio, minimum power, each mode transition and DR/need-capacity profiles, serialize all 96 power/SOC/grid points and objective components before extraction.

```python
def test_day_ahead_public_solver_remains_96_point_equivalent() -> None:
    result = solve_dispatch(make_snapshot())
    assert len(result.plan.points) == 96
    assert serialize_numeric_plan(result) == expected_current_plan
```

- [ ] **Step 2: Run the parity suite before refactoring**

Run: `uv run pytest tests/unit/test_optimizer_engine.py tests/algorithm/test_day_ahead_horizon_parity.py -q`

Expected: PASS against the current solver and establish the baseline artifact.

- [ ] **Step 3: Extract only shared variable and constraint construction**

`DispatchHorizonInput` carries arbitrary-length series, initial SOC, previous storage state, terminal bounds, effective power limits and objective-profile inputs. Day-ahead adaptation sets previous state to `IDLE` and continues applying `dispatch_reserve_ratio` exactly as today.

The first-point startup equations become:

```python
previous_charge_on = int(input.previous_storage_state is StorageOperatingState.CHARGE)
previous_discharge_on = int(input.previous_storage_state is StorageOperatingState.DISCHARGE)
model.charge_start_initial = pyo.Constraint(
    expr=model.charge_start[0] == model.charge_on[0] - previous_charge_on
    if previous_charge_on == 0
    else model.charge_start[0] == 0
)
model.discharge_start_initial = pyo.Constraint(
    expr=model.discharge_start[0] == model.discharge_on[0] - previous_discharge_on
    if previous_discharge_on == 0
    else model.discharge_start[0] == 0
)
```

Use equivalent linear upper/lower constraints if direct equality would overconstrain a reverse transition. Do not change the day-ahead public models or financial calculation.

- [ ] **Step 4: Run the parity suite after extraction**

Run: `uv run pytest tests/unit/test_optimizer_engine.py tests/algorithm/test_day_ahead_horizon_parity.py -q`

Expected: PASS with identical serialized day-ahead results and objective values.

- [ ] **Step 5: Commit**

```bash
git add apps/optimizer/src/energy_optimizer/horizon_model.py apps/optimizer/src/energy_optimizer/model.py tests/unit/test_optimizer_engine.py tests/algorithm/test_day_ahead_horizon_parity.py
git commit -m "[S2-INTRADAY] extract horizon-aware MILP core"
```

### Task 5: Implement and independently validate the rolling MILP

**Files:**
- Create: `apps/optimizer/src/energy_optimizer/intraday.py`
- Create: `apps/optimizer/src/energy_optimizer/intraday_validator.py`
- Modify: `apps/optimizer/src/energy_optimizer/__init__.py`
- Test: `tests/unit/test_intraday_optimizer.py`
- Create: `tests/algorithm/test_intraday_golden_cases.py`

**Interfaces:**
- Produces `solve_intraday_dispatch(snapshot: IntradaySnapshotContent) -> IntradayOptimizationResult`.
- Produces `validate_intraday_proposal(snapshot, proposal) -> None` independent of model construction.

- [ ] **Step 1: Write 4–8 point golden tests**

Cover:

- current SOC changes the remaining optimal action;
- previous CHARGE followed by CHARGE does not add a new charge start;
- previous CHARGE followed by DISCHARGE adds one discharge start;
- `intraday_reserve_ratio=0` can use capacity reserved only for day-ahead;
- minimum dispatch power can force idle;
- hard terminal SOC uses the original day target, not current SOC;
- nonzero deviation penalty prefers the day-ahead trajectory when economic costs tie;
- realized demand peak and remaining DR energy affect only the remaining horizon.

- [ ] **Step 2: Run tests and verify failure**

Run: `uv run pytest tests/unit/test_intraday_optimizer.py tests/algorithm/test_intraday_golden_cases.py -q`

Expected: FAIL because the rolling solver does not exist.

- [ ] **Step 3: Build the remaining-day model**

Adapt `IntradaySnapshotContent` to `DispatchHorizonInput`, use rated capability multiplied by `(1 - intraday_reserve_ratio)`, and add absolute deviation variables:

```python
model.da_deviation_abs_kw = pyo.Var(model.t, domain=pyo.NonNegativeReals)
model.da_deviation_positive = pyo.Constraint(
    model.t,
    rule=lambda m, i: m.da_deviation_abs_kw[i]
    >= (m.discharge_kw[i] - m.charge_kw[i]) - snapshot.day_ahead_storage_power_kw[i],
)
model.da_deviation_negative = pyo.Constraint(
    model.t,
    rule=lambda m, i: m.da_deviation_abs_kw[i]
    >= snapshot.day_ahead_storage_power_kw[i] - (m.discharge_kw[i] - m.charge_kw[i]),
)
```

Add the configured deviation-energy penalty to the optimizer objective only. Keep it outside all `BenefitResult` calculations.

- [ ] **Step 4: Implement independent remaining-horizon validation**

The validator must recompute every equation from proposal values and snapshot inputs without importing `_build_horizon_model`. Use horizon-relative indexes while evaluating DR windows against absolute day indexes.

- [ ] **Step 5: Run optimizer tests and existing day-ahead tests**

Run: `uv run pytest tests/unit/test_intraday_optimizer.py tests/algorithm/test_intraday_golden_cases.py tests/unit/test_optimizer_engine.py -q`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add apps/optimizer/src/energy_optimizer/intraday.py apps/optimizer/src/energy_optimizer/intraday_validator.py apps/optimizer/src/energy_optimizer/__init__.py tests/unit/test_intraday_optimizer.py tests/algorithm/test_intraday_golden_cases.py
git commit -m "[S2-INTRADAY] solve and validate rolling dispatch"
```

### Task 6: Persist rolling snapshots, runs and proposals idempotently

**Files:**
- Create: `apps/api/src/energy_api/repositories/intraday_repository.py`
- Modify: `apps/api/src/energy_api/repositories/__init__.py`
- Test: `tests/unit/test_intraday_repository.py`

**Interfaces:**
- Produces `StoredIntradayOptimization`.
- Produces `create_success(snapshot: IntradaySnapshotContent, result: IntradayOptimizationResult) -> StoredIntradayOptimization` and `create_failure(park_id: str, issue_time: datetime, base_plan_id: str | None, snapshot: IntradaySnapshotContent | None, status: SolveStatus, reason: str) -> StoredIntradayOptimization`.
- Produces `get_run(run_id: str) -> StoredIntradayOptimization`, `get_by_effective_key(park_id: str, issue_time: datetime) -> StoredIntradayOptimization | None`, `list_runs(park_id: str, plan_date: date, base_plan_id: str | None) -> list[StoredIntradayOptimization]`, and `latest_success_before(base_plan_id: str, issue_time: datetime) -> StoredIntradayOptimization | None`.

- [ ] **Step 1: Write append-only and idempotency tests**

```python
def test_same_park_and_issue_time_returns_existing_run(session) -> None:
    first = repo.create_success(make_result(issue_time=slot(48)))
    repeated = repo.create_success(make_result(issue_time=slot(48)))
    assert repeated.run.id == first.run.id
    assert repo.count_points(first.run.id) == 48


def test_new_issue_time_creates_new_version_without_overwriting_previous(session) -> None:
    first = repo.create_success(make_result(issue_time=slot(48)))
    second = repo.create_success(make_result(issue_time=slot(49)))
    assert second.run.id != first.run.id
    assert repo.get_run(first.run.id).proposal == first.proposal
```

- [ ] **Step 2: Run tests and verify failure**

Run: `uv run pytest tests/unit/test_intraday_repository.py -q`

Expected: FAIL because no repository exists.

- [ ] **Step 3: Implement transactional persistence**

Insert snapshot, run and proposal points in one transaction after independent validation. On the unique-key race, roll back the attempted insert and return the existing effective run. Failure rows save the snapshot checksum, status and structured reason but no proposal points.

- [ ] **Step 4: Run tests and commit**

Run: `uv run pytest tests/unit/test_intraday_repository.py -q`

Expected: PASS.

```bash
git add apps/api/src/energy_api/repositories/intraday_repository.py apps/api/src/energy_api/repositories/__init__.py tests/unit/test_intraday_repository.py
git commit -m "[S2-INTRADAY] persist rolling proposals idempotently"
```

### Task 7: Build the one-tick rolling orchestration and fallback path

**Files:**
- Create: `apps/api/src/energy_api/services/intraday_orchestrator.py`
- Modify: `apps/api/src/energy_api/repositories/execution_repository.py`
- Modify: `apps/api/src/energy_api/repositories/optimization_repository.py`
- Test: `tests/unit/test_intraday_orchestrator.py`

**Interfaces:**
- Produces `run_intraday_tick(session, clock, park_id, base_plan_id=None) -> IntradayTickResult`.
- The result always contains `request_source`, `requested_storage_kw`, `base_plan_id`, `issue_time`, and either `intraday_run_id` or `fallback_reason`.

- [ ] **Step 1: Write the 12:00 causal orchestration test**

```python
def test_noon_tick_uses_completed_prefix_and_generates_48_points(
    session, fixed_clock, seeded_day
) -> None:
    fixed_clock.set(slot(48))
    result = run_intraday_tick(session, fixed_clock, seeded_day.park_id)
    assert result.request_source == "INTRADAY_MILP"
    assert result.issue_time == slot(48)
    assert len(repo.get_run(result.intraday_run_id).proposal.points) == 48
    assert telemetry_spy.maximum_requested_end == slot(48)
```

- [ ] **Step 2: Write fallback tests**

Cover missing base plan, stale/missing SOC, forecast input rejection, solver timeout, infeasible solve and validator rejection. Each case must return `DAY_AHEAD_FALLBACK` with a distinct reason and the current日前 power.

- [ ] **Step 3: Run tests and verify failure**

Run: `uv run pytest tests/unit/test_intraday_orchestrator.py -q`

Expected: FAIL because the orchestration service does not exist.

- [ ] **Step 4: Implement snapshot assembly**

The service must:

1. capture `issue_time = clock.now_interval()` once;
2. return an existing effective run when `(park_id, issue_time)` already exists;
3. resolve the published base plan for that local date, or persist a no-plan failure for the effective key;
4. derive current SOC and previous state only from execution evidence with `ts < issue_time`;
5. query telemetry with `end=issue_time`;
6. create and persist load/PV intraday ForecastRuns;
7. copy the remaining tariff, capabilities, day-ahead reference and hard commitments;
8. calculate realized demand peak and remaining DR energy from completed evidence;
9. freeze and checksum `IntradaySnapshotContent`;
10. solve, validate and persist the proposal;
11. return only the first proposal point as the execution request.

- [ ] **Step 5: Implement explicit fallback without swallowing errors**

Catch only known data-quality, infeasibility, timeout and validation errors. Save a failed intraday run and log a structured warning with `trace_id`, `base_plan_id`, `issue_time` and reason. Unexpected exceptions propagate to the platform error handler.

- [ ] **Step 6: Run tests and commit**

Run: `uv run pytest tests/unit/test_intraday_orchestrator.py -q`

Expected: PASS.

```bash
git add apps/api/src/energy_api/services/intraday_orchestrator.py apps/api/src/energy_api/repositories/execution_repository.py apps/api/src/energy_api/repositories/optimization_repository.py tests/unit/test_intraday_orchestrator.py
git commit -m "[S2-INTRADAY] orchestrate one rolling interval with fallback"
```

### Task 8: Pass the rolling first point through the existing execution controller

**Files:**
- Modify: `apps/api/src/energy_api/services/execution_controller.py`
- Modify: `apps/api/src/energy_api/services/execution_replay.py`
- Modify: `apps/api/src/energy_api/services/intraday_orchestrator.py`
- Modify: `apps/api/src/energy_api/repositories/execution_repository.py`
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `packages/domain-models/src/energy_domain/intraday.py`
- Create: `migrations/versions/0012_execution_request_source.py`
- Test: `tests/unit/test_execution_controller.py`
- Test: `tests/unit/test_execution_replay.py`
- Test: `tests/unit/test_execution_repository.py`

**Interfaces:**
- Extends the existing keyword-only `control_interval` signature with `requested_storage_kw: float | None = None`; all other current parameters and the `ExecutionControlPoint` return type remain compatible.
- Produces `control_execution_request(planned_storage_kw: float, requested_storage_kw: float, planned_grid_net_kw: float, planned_soc_percent: float, forecast_load_kw: float, forecast_pv_kw: float, energy_kwh: float, storage_spec: StorageSpec, available_charge_kw: float, available_discharge_kw: float, remaining_available_charge_kw: list[float], remaining_available_discharge_kw: list[float], commitments: ExecutionCommitments, interval_index: int) -> ExecutionControlPoint` as a semantic wrapper over the same controller core; forecast values are never stored in actual telemetry/evidence fields.
- Produces append-only `IntradayExecutionDecision` records for interval-start commands.
- Persists `intraday_run_id`, `request_source`, `requested_storage_kw`, and `request_execution_deviation_kw` on completed execution evidence.

- [ ] **Step 1: Write controller target-separation tests**

```python
def test_controller_projects_intraday_request_but_preserves_day_ahead_deviation() -> None:
    result = control_interval(
        planned_storage_kw=100.0,
        requested_storage_kw=400.0,
        **feasible_inputs,
    )
    assert result.executed_kw == pytest.approx(400.0)
    assert result.plan_storage_deviation_kw == pytest.approx(300.0)
    assert result.request_execution_deviation_kw == pytest.approx(0.0)
```

Also assert that omitting `requested_storage_kw` preserves all current execution-controller behavior.

- [ ] **Step 2: Run tests and verify failure**

Run: `uv run pytest tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py -q`

Expected: FAIL only for the new target-separation and persistence assertions.

- [ ] **Step 3: Change the controller projection target**

Set:

```python
request_kw = planned_storage_kw if requested_storage_kw is None else requested_storage_kw
executed_kw = _project(request_kw, lower, upper)
plan_storage_deviation_kw = executed_kw - planned_storage_kw
request_execution_deviation_kw = executed_kw - request_kw
```

Keep physical, commitment, terminal-SOC and `DEGRADED` priority rules unchanged.

- [ ] **Step 4: Separate interval-start decisions from completed actual evidence**

Migration `0012_execution_request_source` uses `down_revision="0011_intraday_rolling"` and creates `intraday_execution_decisions`, unique on `(base_plan_id, ts)`, with day-ahead power, rolling request, controller command, forecast load/PV used for commitment checks, start SOC, request source and run/fallback reference. The decision row never labels forecast load/PV as actual.

At the next tick, finalize the previous decision using only telemetry with the completed interval timestamp, then create/update its `ExecutionPoint` with actual load/PV evidence and the command as executed power under the current simulation assumption `P_actual = P_command`.

- [ ] **Step 5: Add nullable execution provenance columns**

Migration `0012_execution_request_source` adds nullable/defaulted columns without rewriting historical execution meaning. Legacy rows map to `DAY_AHEAD_FALLBACK` only when evidence proves plan-following; otherwise retain `LEGACY_UNKNOWN`.

- [ ] **Step 6: Run tests and commit**

Run: `uv run pytest tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py -q`

Expected: PASS, including all existing controller cases.

```bash
git add apps/api/src/energy_api/services/execution_controller.py apps/api/src/energy_api/services/execution_replay.py apps/api/src/energy_api/services/intraday_orchestrator.py apps/api/src/energy_api/repositories/execution_repository.py apps/api/src/energy_api/db/models.py packages/domain-models/src/energy_domain/intraday.py migrations/versions/0012_execution_request_source.py tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py
git commit -m "[S2-INTRADAY] route rolling requests through execution control"
```

### Task 9: Add APIs and simulation-clock triggering

**Files:**
- Create: `apps/api/src/energy_api/modules/intraday/__init__.py`
- Create: `apps/api/src/energy_api/modules/intraday/router.py`
- Create: `apps/api/src/energy_api/services/intraday_scheduler.py`
- Modify: `apps/api/src/energy_api/main.py`
- Modify: `apps/api/src/energy_api/modules/simulation/router.py`
- Modify: `packages/platform-core/src/energy_core/settings.py`
- Test: `tests/contract/test_intraday_contract.py`
- Test: `tests/contract/test_api_contract.py`
- Create: `tests/unit/test_intraday_scheduler.py`

**Interfaces:**
- `POST /api/v1/workflows/intraday:run`
- `POST /api/v1/workflows/intraday/run`
- `GET /api/v1/intraday-runs`
- `GET /api/v1/intraday-runs/{run_id}`
- Simulation `STEP/ADVANCE` invokes the same idempotent tick coordinator once for each crossed 15-minute boundary; each tick first finalizes the previous decision and then creates the next decision.
- REAL and accelerated simulation modes use a background coordinator that reads only the injected Clock to discover due boundaries.

- [ ] **Step 1: Complete API contract tests**

Test 00:00/12:00/23:45 point counts, timezone-aware fields, unique rerun behavior, status/fallback payloads, base-plan association and list ordering.

- [ ] **Step 2: Add crossed-boundary trigger tests**

```python
def test_advancing_45_minutes_runs_three_distinct_ticks(client, seeded_active_plan) -> None:
    response = client.post(
        "/api/v1/simulation/clock:control",
        json={"action": "ADVANCE", "minutes": 45},
    )
    assert response.status_code == 200
    assert intraday_repo.count_for_plan(seeded_active_plan.id) == 3
```

The coordinator receives explicit boundary timestamps derived from the injected Clock; it does not call system time.

- [ ] **Step 3: Run tests and verify failure**

Run: `uv run pytest tests/contract/test_intraday_contract.py tests/contract/test_api_contract.py -q`

Expected: FAIL because routes and trigger integration are missing.

- [ ] **Step 4: Implement routers and register them**

Use the common response envelope, existing dependency injection, dispatcher permission semantics and `Idempotency-Key`. List endpoints are read-only and paginated.

- [ ] **Step 5: Integrate manual simulation steps**

Capture the old simulation interval, mutate the Clock, enumerate crossed boundaries in ascending order, and invoke `run_intraday_tick()` for each active park/day. A duplicate manual POST at the same boundary returns the stored run because the repository key is unique.

- [ ] **Step 6: Add the Clock-driven background coordinator**

Add `intraday_rolling_enabled: bool = False` and a bounded polling interval setting. When enabled, `lifespan()` starts one coordinator task. The task uses `clock.now_interval()` as the only business time, queries the last processed boundary, and calls the same tick service for each due boundary in ascending order. `asyncio.sleep()` may yield the event loop between checks but must never be used to derive business timestamps. On shutdown, cancel and await the task cleanly.

Tests use `FixedClock` and explicit advancement; they assert one effective run per boundary, no run while disabled, catch-up ordering after multiple crossed intervals, and clean cancellation.

- [ ] **Step 7: Run tests and commit**

Run: `uv run pytest tests/contract/test_intraday_contract.py tests/contract/test_api_contract.py tests/unit/test_intraday_scheduler.py -q`

Expected: PASS.

```bash
git add apps/api/src/energy_api/modules/intraday apps/api/src/energy_api/services/intraday_scheduler.py apps/api/src/energy_api/main.py apps/api/src/energy_api/modules/simulation/router.py packages/platform-core/src/energy_core/settings.py tests/contract/test_intraday_contract.py tests/contract/test_api_contract.py tests/unit/test_intraday_scheduler.py
git commit -m "[S2-INTRADAY] expose and trigger rolling optimization"
```

### Task 10: Display day-ahead, rolling request and final execution separately

**Files:**
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`
- Modify: `apps/web/src/api/schema.ts`
- Modify: `apps/web/src/api/types.ts`
- Modify: `apps/web/src/api/client.ts`
- Modify: `apps/web/src/pages/StrategyPage.tsx`
- Modify: `apps/web/src/styles.css`
- Test: `tests/contract/test_business_api_contract.py`
- Test: `apps/web/src/api/client.test.ts`
- Create: `apps/web/src/intraday-dispatch.test.ts`

**Interfaces:**
- Strategy day view adds nullable `intraday_run_id`, `intraday_issue_time`, `intraday_data_cutoff_time`, `intraday_status`, `intraday_storage_power_kw[]`, `request_source[]` and `request_execution_deviation_kw[]`.

- [ ] **Step 1: Write failing backend and frontend contract tests**

Assert that a day without rolling runs returns null/empty optional fields, while a day with a successful noon run returns 48 future rolling values aligned to slots 48–95. Assert the browser does not fill the first 48 slots with fabricated values.

- [ ] **Step 2: Run tests and verify failure**

Run: `uv run pytest tests/contract/test_business_api_contract.py -q -k "intraday"`

Run: `npm --prefix apps/web exec vitest run src/api/client.test.ts src/intraday-dispatch.test.ts`

Expected: FAIL because the view contract and curve do not exist.

- [ ] **Step 3: Add read-only backend aggregation**

Resolve the latest successful rolling run at or before the requested cutoff and align its remaining points by timestamp. Never splice rolling values into the authoritative day-ahead or actual arrays.

- [ ] **Step 4: Regenerate API types and render the optional curve**

Show separate legend entries for “日前计划”“最新滚动提案”“实际执行”. The detail panel displays base plan/version, issue time, data cutoff, solver status, first-point request source and fallback/correction reason. Rendering code only formats backend values.

- [ ] **Step 5: Run tests and build**

Run: `uv run pytest tests/contract/test_business_api_contract.py -q -k "intraday"`

Run: `npm --prefix apps/web exec vitest run src/api/client.test.ts src/intraday-dispatch.test.ts`

Run: `npm --prefix apps/web run build`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add apps/api/src/energy_api/modules/dashboard/router.py apps/web/src/api/schema.ts apps/web/src/api/types.ts apps/web/src/api/client.ts apps/web/src/pages/StrategyPage.tsx apps/web/src/styles.css tests/contract/test_business_api_contract.py apps/web/src/api/client.test.ts apps/web/src/intraday-dispatch.test.ts
git commit -m "[S2-INTRADAY] show rolling dispatch provenance"
```

### Task 11: Add full-day causal integration, fallback and regression acceptance

**Files:**
- Create: `tests/integration/test_intraday_rolling_day.py`
- Modify: `scripts/run_stage1_acceptance.py`
- Create: `scripts/run_intraday_acceptance.py`
- Modify: `docs/07-MAINTENANCE_LOG.md`
- Modify: `docs/09-INTRADAY_EXECUTION_ADJUSTMENT_GUIDE_ZH.md`

**Interfaces:**
- Produces a deterministic 96-tick acceptance report with run IDs, forecast cutoffs, proposal/command sources, SOC bounds, fallback counts and final SOC.
- Keeps the existing stage-one acceptance command unchanged and passing.

- [ ] **Step 1: Write the end-to-end causal-day test**

The test pre-generates a complete actual day, exposes it to the repository, advances the injected simulation Clock one interval at a time and asserts each tick queried only the completed prefix. Repeat with every future actual point replaced by extreme values before each cutoff; the current tick forecast and request must remain unchanged.

- [ ] **Step 2: Add failure-injection acceptance cases**

At separate ticks inject forecast input missing, PCS derating, solver timeout and terminal-SOC/commitment conflict. Assert structured fallback or `DEGRADED` evidence, continued next-tick execution, no SOC violation and no overwritten日前/rolling records.

- [ ] **Step 3: Run focused integration tests**

Run: `uv run pytest tests/integration/test_intraday_rolling_day.py -q`

Expected: PASS for 96 idempotent interval transitions and all injected failures.

- [ ] **Step 4: Run complete backend verification**

Run: `uv run pytest tests/unit tests/algorithm tests/contract tests/integration -q`

Run: `uv run mypy packages apps`

Run: `uv run ruff check packages apps tests scripts`

Run: `uv run python scripts/run_stage1_acceptance.py`

Run: `uv run python scripts/run_intraday_acceptance.py`

Expected: every command exits 0; existing 96-point day-ahead outputs remain compatible; intraday report shows no future-data reads, duplicate effective runs or physical violations.

- [ ] **Step 5: Run frontend verification**

Run: `npm --prefix apps/web exec vitest run`

Run: `npm --prefix apps/web run build`

Expected: PASS.

- [ ] **Step 6: Run migration and diff checks**

Run: `uv run alembic upgrade head`

Run: `uv run alembic downgrade 0010_start_cost_breakdown`

Run: `uv run alembic upgrade head`

Run: `git diff --check`

Expected: migrations upgrade/downgrade cleanly without modifying existing dispatch data; diff check exits 0.

- [ ] **Step 7: Update final documentation and commit**

Record implemented APIs, cutoff semantics, solver/fallback behavior, performance, test counts, migration revisions and known non-goals in `docs/07`; update `docs/09` so it distinguishes deterministic execution correction from rolling MILP.

```bash
git add tests/integration/test_intraday_rolling_day.py scripts/run_stage1_acceptance.py scripts/run_intraday_acceptance.py docs/07-MAINTENANCE_LOG.md docs/09-INTRADAY_EXECUTION_ADJUSTMENT_GUIDE_ZH.md
git commit -m "[S2-INTRADAY] verify causal rolling dispatch end to end"
```

## Execution checkpoints

1. After Task 1: product/algorithm/backend/frontend review the phase-two contract before application code begins.
2. After Task 4: compare serialized day-ahead plans and stop if any existing numerical result changes unexpectedly.
3. After Task 5: algorithm review the 4–8 point golden cases and independent validator.
4. After Task 9: demonstrate 00:00, 12:00 and 23:45 manual ticks plus duplicate-trigger behavior through API.
5. After Task 11: review the full-day anti-leak report, fallback evidence and final SOC before enabling automatic ticks in the shared environment.
