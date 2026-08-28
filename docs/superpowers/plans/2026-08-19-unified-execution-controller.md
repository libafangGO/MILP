# 统一日内执行修正模型 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将日内执行修正改造成基于统一可行域、执行承诺和词典序降级的确定性控制器，并将日末 SOC 目标改为相对日初 SOC `±5` 个百分点。

**Architecture:** 日前优化快照持久化结构化 `ExecutionCommitments` 和独立 DR 基线。执行控制器在每个 15 分钟时段构造物理、Commitment、Terminal SOC 三个区间；完整交集非空时投影 `P_plan`，交集为空时按“业务承诺缺口、终端 SOC 偏差、计划偏差”的词典序选点。重放与页面只消费快照和执行结果，不依赖策略名称分支。

**Tech Stack:** Pydantic v2、FastAPI、SQLAlchemy 2、Alembic、Pyomo、React、TypeScript、pytest、Vitest。

**Spec:** `docs/superpowers/specs/2026-08-19-unified-execution-controller-design.md`

## Global Constraints

- 储能功率正值放电、负值充电；所有时段为 96 个、15 分钟间隔。
- 物理 SOC 和功率边界绝不放宽；已发布计划、预测与快照不可覆盖。
- 终端 SOC 目标区间固定为日初 SOC `±5` 个百分点。
- 执行控制器不得按策略名称分支；策略差异必须由快照中的 `ExecutionCommitments` 表达。
- DR 基线只能来自外部确认基线或显式无 DR 的参考计划，禁止默认为最终含 DR 的 `Grid_plan`。
- 所有新 API 字段先更新 `docs/03-DOMAIN_AND_API_CONTRACTS.md`、再更新 OpenAPI/schema 和契约测试、最后实现服务代码。
- 在当前脏工作区中只修改本计划列出的文件及其必需测试，不提交、覆盖或清理其他改动。

---

### Task 1: 定义执行承诺、DR 基线与 ±5% 终端 SOC 契约

**Files:**
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `packages/domain-models/src/energy_domain/optimization.py`
- Modify: `packages/domain-models/src/energy_domain/__init__.py`
- Modify: `apps/api/src/energy_api/modules/optimization/router.py`
- Modify: `apps/web/src/api/schema.ts`
- Modify: `apps/web/src/api/types.ts`
- Test: `tests/contract/test_optimization_contract.py`
- Test: `tests/unit/test_optimization_parameters.py`

**Interfaces:**
- Produces `DrBaselineSource = EXTERNAL | REFERENCE_PLAN`.
- Produces `DemandResponseCommitment(start_time, end_time, baseline_grid_import_kw[96], required_reduction_kw, baseline_source, reference_plan_id | None)`.
- Produces `ExecutionCommitments(grid_import_cap_kw, demand_response, reserve_soc_percent, terminal_soc_target_percent, terminal_soc_tolerance_percent=5.0)`.
- `SnapshotContent.execution_commitments` is immutable and has 96-point DR baseline data when DR is configured.

- [ ] **Step 1: 写入失败的领域模型测试**

```python
def test_execution_commitments_reject_reference_baseline_without_plan_id() -> None:
    with pytest.raises(ValidationError, match="reference_plan_id"):
        DemandResponseCommitment(
            start_time="18:00",
            end_time="19:00",
            baseline_grid_import_kw=[3000.0] * 96,
            required_reduction_kw=500.0,
            baseline_source=DrBaselineSource.REFERENCE_PLAN,
        )


def test_optimization_parameters_default_terminal_soc_tolerance_is_five_percent() -> None:
    assert OptimizationParameters().terminal_soc_tolerance_percent == 5.0
```

- [ ] **Step 2: 运行领域测试确认失败**

Run: `uv run pytest tests/unit/test_optimization_parameters.py -q`

Expected: FAIL，因为执行承诺模型不存在且默认容差仍为 `1.0`。

- [ ] **Step 3: 更新文档与领域模型**

在 `optimization.py` 中新增模型和校验：DR 基线长度恰为 96；开始时间早于结束时间；削减功率大于 0；`EXTERNAL` 不携带参考计划 ID；`REFERENCE_PLAN` 必须携带参考计划 ID。将 `OptimizationParameters.terminal_soc_tolerance_percent` 默认值改为 `5.0`，并在 `SnapshotContent` 中加入：

```python
execution_commitments: ExecutionCommitments = Field(
    default_factory=ExecutionCommitments
)
```

在 `docs/03` 定义基线来源、不可使用最终含 DR 计划的规则、终端 SOC `±5` 单位和快照不可变语义；在优化请求中新增 DR 基线来源与外部基线/参考计划标识，禁止服务端回退到最终计划网购电功率。

- [ ] **Step 4: 补齐请求解析、Web schema 与导出类型**

`CreateOptimizationRunRequest` 接受 DR 基线来源和所需值：`EXTERNAL` 必须接收完整 96 点外部基线；`REFERENCE_PLAN` 必须接收一个已保存且显式无 DR 的参考计划 ID。解析结果写入 `SnapshotContent.execution_commitments`。更新 `schema.ts` 和 `types.ts`，使前端不能构造缺失来源的 DR 请求。

- [ ] **Step 5: 增加 API 契约测试**

```python
def test_demand_response_requires_independent_baseline(client: TestClient, seed_telemetry) -> None:
    load_id, pv_id = _prepare_forecasts(client, seed_telemetry)
    response = client.post(
        "/api/v1/optimization/runs",
        json={**dr_payload(load_id, pv_id), "dr_baseline_source": "REFERENCE_PLAN"},
    )
    assert response.status_code == 422
    assert "reference_plan_id" in response.json()["error"]["message"]
```

- [ ] **Step 6: 运行契约与领域测试确认通过**

Run: `uv run pytest tests/unit/test_optimization_parameters.py tests/contract/test_optimization_contract.py -q`

Expected: PASS。

### Task 2: 持久化参考计划与执行承诺快照

**Files:**
- Create: `migrations/versions/0004_execution_commitments.py`
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `apps/api/src/energy_api/repositories/optimization_repository.py`
- Modify: `apps/api/src/energy_api/modules/optimization/router.py`
- Test: `tests/unit/test_optimization_repository.py`
- Test: `tests/contract/test_optimization_contract.py`

**Interfaces:**
- Produces append-only `dispatch_plan_references` or an equivalent explicit `is_dr_reference` plan attribute; only plans without DR commitments are eligible reference plans.
- `StoredOptimization.snapshot_payload["execution_commitments"]` contains the fully resolved immutable commitment object.

- [ ] **Step 1: 写入失败的快照持久化测试**

```python
def test_snapshot_persists_resolved_external_dr_baseline(client: TestClient, seed_telemetry) -> None:
    result = create_dr_run_with_external_baseline(client, seed_telemetry)
    with session_scope() as session:
        stored = OptimizationRepository(session).get_plan(result["plan_id"])
    commitments = stored.snapshot_payload["execution_commitments"]
    assert commitments["demand_response"]["baseline_source"] == "EXTERNAL"
    assert commitments["demand_response"]["baseline_grid_import_kw"][72] == 3200.0
```

- [ ] **Step 2: 运行测试确认失败**

Run: `uv run pytest tests/contract/test_optimization_contract.py -q -k "baseline"

Expected: FAIL，因为当前快照没有 `execution_commitments`。

- [ ] **Step 3: 实现迁移与仓储读取**

新增用于标识无 DR 参考计划的持久化字段或引用表；不得修改既有计划记录。仓储查询参考计划时验证：园区、计划日期、96 点完整性、计划已持久化、快照中没有 DR 承诺。参考计划仅提供基线序列，不会被覆盖或重算。

- [ ] **Step 4: 在创建优化快照时解析承诺**

实现：

```python
def _execution_commitments_from_request(
    payload: CreateOptimizationRunRequest,
    *,
    reference_plan: DispatchPlan | None,
) -> ExecutionCommitments:
    ...
```

外部基线直接冻结请求序列；参考计划基线复制参考计划的 `grid_import_kw`，且只允许无 DR 参考计划。将返回值传给 `SnapshotContent`，不从本次最终计划结果读取基线。

- [ ] **Step 5: 运行快照回归测试确认通过**

Run: `uv run pytest tests/unit/test_optimization_repository.py tests/contract/test_optimization_contract.py -q -k "baseline or snapshot"

Expected: PASS。

### Task 3: 用区间求交与词典序降级重构纯执行控制器

**Files:**
- Modify: `apps/api/src/energy_api/services/execution_controller.py`
- Test: `tests/unit/test_execution_controller.py`

**Interfaces:**
- Replaces `ExecutionPolicy` with `ExecutionCommitments`（或让 `ExecutionPolicy` 仅封装该领域对象）。
- `control_interval(...) -> ExecutionControlPoint` exposes `commitment_deviation_kw` and `terminal_soc_deviation_percent` in addition to existing outputs.
- Produces `_terminal_power_bounds(...) -> tuple[float, float]` returning `[p_terminal_min, p_terminal_max]`.

- [ ] **Step 1: 写入 `p_terminal_min` 失败测试**

```python
def test_controller_requires_discharge_when_terminal_soc_would_end_above_upper_tolerance() -> None:
    result = control_interval(
        planned_storage_kw=-400.0,
        actual_load_kw=800.0,
        actual_pv_kw=0.0,
        energy_kwh=storage.energy_at(88.0),
        remaining_available_charge_kw=[0.0] * 4,
        remaining_available_discharge_kw=[1000.0] * 4,
        commitments=ExecutionCommitments(
            terminal_soc_target_percent=50.0,
            terminal_soc_tolerance_percent=5.0,
        ),
        **controller_inputs,
    )
    assert result.executed_kw > 0.0
    assert "TERMINAL_SOC_GUARD" in result.reason_codes
```

- [ ] **Step 2: 写入 Commitment/SOC 冲突的失败测试**

```python
def test_degraded_result_minimizes_commitment_gap_before_terminal_soc_gap() -> None:
    result = control_interval(
        planned_storage_kw=0.0,
        actual_load_kw=4000.0,
        actual_pv_kw=0.0,
        commitments=ExecutionCommitments(
            grid_import_cap_kw=2500.0,
            terminal_soc_target_percent=50.0,
            terminal_soc_tolerance_percent=5.0,
        ),
        **terminal_conflict_inputs,
    )
    assert result.status == "DEGRADED"
    assert result.commitment_deviation_kw == pytest.approx(0.0)
    assert result.terminal_soc_deviation_percent > 0.0
    assert "COMMITMENT_TERMINAL_SOC_CONFLICT" in result.reason_codes
```

- [ ] **Step 3: 运行控制器测试确认失败**

Run: `uv run pytest tests/unit/test_execution_controller.py -q`

Expected: FAIL，因为当前控制器只有单侧 `p_terminal_max`，且顺序修正会让后续终端保护覆盖 Commitment 修正。

- [ ] **Step 4: 实现三层区间与正常投影**

实现以下纯函数，避免控制流按策略名分支：

```python
def _physical_power_bounds(...) -> tuple[float, float]: ...
def _commitment_min_power(...) -> tuple[float, list[str]]: ...
def _terminal_power_bounds(...) -> tuple[float, float]: ...
def _project(value: float, lower: float, upper: float) -> float: ...
```

完整交集非空时返回 `_project(planned_storage_kw, lower, upper)`；原因码只反映实际生效的限制。

- [ ] **Step 5: 实现词典序 `DEGRADED` 选点**

在 `F_physical` 上使用确定性候选区间和如下比较键：

```python
(
    commitment_shortfall_kw(candidate),
    terminal_soc_interval_deviation_percent(candidate),
    abs(candidate - planned_storage_kw),
)
```

候选由物理边界、Commitment 下界、Terminal 两边界及 `P_plan` 组成；按键排序选择最小值。记录所有非零缺口及相应原因码，禁止用“最后一次修正”隐式决定结果。

- [ ] **Step 6: 运行控制器测试确认通过**

Run: `uv run pytest tests/unit/test_execution_controller.py -q`

Expected: PASS，涵盖物理边界、购电上限、独立 DR、双侧 terminal、综合承诺和词典序降级。

### Task 4: 将快照承诺接入 96 点重放与工作流

**Files:**
- Modify: `apps/api/src/energy_api/services/execution_replay.py`
- Modify: `apps/api/src/energy_api/modules/workflow/router.py`
- Modify: `apps/api/src/energy_api/repositories/execution_repository.py`
- Modify: `apps/api/src/energy_api/db/models.py`
- Create: `migrations/versions/0005_execution_point_explanations.py`
- Test: `tests/unit/test_execution_replay.py`
- Test: `tests/contract/test_day_ahead_workflow_contract.py`

**Interfaces:**
- `replay_execution(..., commitments: ExecutionCommitments)` resolves DR activity by timestamp and uses the snapshot's 96-point baseline.
- `ExecutionReplayPoint` and `ExecutionPointRecord` persist commitment deviation, terminal-SOC deviation and JSON reason codes.

- [ ] **Step 1: 写入失败的 96 点重放测试**

```python
def test_replay_uses_snapshot_commitments_and_keeps_terminal_soc_within_five_percent() -> None:
    replay = replay_execution(
        plan,
        storage_spec=storage,
        initial_soc_percent=50.0,
        actual_load_kw=[2200.0] * 96,
        actual_pv_kw=[0.0] * 96,
        available_charge_kw=[1000.0] * 96,
        available_discharge_kw=[1000.0] * 96,
        commitments=snapshot.execution_commitments,
    )
    assert 45.0 <= replay.final_soc_percent <= 55.0
    assert any("DR_COMMITMENT_CORRECTION" in point.reason_codes for point in replay.points)
```

- [ ] **Step 2: 运行重放测试确认失败**

Run: `uv run pytest tests/unit/test_execution_replay.py -q`

Expected: FAIL，因为重放当前只接收单个 `ExecutionPolicy`，且执行点未持久化承诺/终端偏差。

- [ ] **Step 3: 迁移执行点解释字段并更新仓储**

为 `execution_points` 增加不可为空且有默认值的字段：`reason_codes` JSON、`commitment_deviation_kw`、`terminal_soc_deviation_percent`；对历史记录使用空数组和 `0.0` 回填。更新 `ExecutionPointRecord`、upsert 和读取映射，不修改计划或快照。

- [ ] **Step 4: 以快照为唯一输入重放**

删除工作流请求中仅用于临时覆盖的 `execution_grid_import_cap_kw`；工作流从 `StoredOptimization.snapshot_payload` 还原 `SnapshotContent`，将其中的承诺传入 `replay_execution`。把剩余充电和放电能力均传给控制器，确保双侧 terminal 区间正确。

- [ ] **Step 5: 运行重放与工作流测试确认通过**

Run: `uv run pytest tests/unit/test_execution_replay.py tests/contract/test_day_ahead_workflow_contract.py -q`

Expected: PASS。

### Task 5: 展示修正原因并完成回归验证

**Files:**
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`
- Modify: `apps/web/src/api/schema.ts`
- Modify: `apps/web/src/api/types.ts`
- Modify: `apps/web/src/pages/StrategyPage.tsx`
- Modify: `apps/web/src/styles.css`
- Test: `tests/contract/test_business_api_contract.py`
- Test: `apps/web/src/viewModel.test.ts`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Interfaces:**
- Strategy day view exposes actual execution status, reason codes, commitment deviation and terminal-SOC deviation for each executed interval.
- Page formats values returned by the API and does not recompute controller decisions or benefits.

- [ ] **Step 1: 写入失败的策略日视图契约测试**

```python
def test_strategy_day_view_exposes_execution_correction_explanation(client: TestClient) -> None:
    view = client.get(
        "/api/v1/parks/park_demo_001/strategy-day-view",
        params={"day": "2026-08-05"},
    ).json()["data"]
    point = view["storage"]["execution"][0]
    assert {"status", "reason_codes", "commitment_deviation_kw", "terminal_soc_deviation_percent"} <= point.keys()
```

- [ ] **Step 2: 运行契约测试确认失败**

Run: `uv run pytest tests/contract/test_business_api_contract.py -q -k "execution_correction"

Expected: FAIL，因为当前策略日视图只返回曲线，不返回执行修正解释字段。

- [ ] **Step 3: 实现 API 映射与页面只读解释**

在业务路由中从执行点持久化记录组装解释数据；更新 TypeScript schema/type。策略页增加紧凑的“执行修正”摘要，仅展示当前/选中时段的计划功率、执行功率、激活原因码和缺口。页面不得计算执行功率、SOC 或收益。

- [ ] **Step 4: 运行前端与契约测试确认通过**

Run: `uv run pytest tests/contract/test_business_api_contract.py -q -k "execution_correction"`

Run: `npm --prefix apps/web exec vitest run src/viewModel.test.ts`

Expected: PASS。

- [ ] **Step 5: 记录维护日志与完成全量验证**

在 `docs/07-MAINTENANCE_LOG.md` 记录：终端 SOC 从 `±1%` 变更到 `±5%`、独立 DR 基线、词典序降级语义、历史计划不自动重跑。

Run: `uv run pytest tests/unit/test_optimization_parameters.py tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py tests/contract/test_optimization_contract.py tests/contract/test_day_ahead_workflow_contract.py tests/contract/test_business_api_contract.py -q`

Run: `uv run ruff check packages/domain-models/src/energy_domain/optimization.py apps/api/src/energy_api/services/execution_controller.py apps/api/src/energy_api/services/execution_replay.py apps/api/src/energy_api/modules/optimization/router.py apps/api/src/energy_api/modules/workflow/router.py`

Run: `npm --prefix apps/web run build`

Run: `git diff --check`

Expected: 所有计划范围内的命令退出码为 0。若全库测试扫描到归档或临时目录中的既有失败，单独报告，不将其归因于本改造。
