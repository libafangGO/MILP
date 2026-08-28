# 策略时点双层解释 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用户点击策略页任一可选 15 分钟时点后，能够同时看到该时点日前策略形成的原因、实际执行保持或偏离日前策略的原因，以及支撑结论的预测、实测、SOC、功率和约束证据。

**Architecture:** 以后端为唯一解释来源。日前解释从指定已发布计划及其冻结快照读取，执行解释从执行回放时固化的证据读取；后端使用确定性原因优先级和中文模板生成结构化结论，前端只负责时点选择、请求、缓存和展示。`strategy-day-view` 与解释接口都由显式 `plan_id` 对齐同一计划版本，避免“曲线属于 A 计划、解释属于 B 计划”。

**Tech Stack:** Python 3.12+、FastAPI、Pydantic v2、SQLAlchemy 2、Alembic、现有 MILP 优化结果与统一 Clock、pytest、React 18、TypeScript 5、ECharts 5、Vitest、Vite。

**Spec:** 本文“已确认设计基线”“接口契约”和“状态矩阵”章节。

## Global Constraints

- 只实现阶段一峰谷套利解释，不新增滚动优化、最大需量、需求响应、多储能、V2G 或真实设备控制能力。
- 储能功率继续遵守“正值放电、负值充电”；电网进口为正购电，出口为正上网；SOC 单位为 `%`。
- 计划功率、实际执行功率、SOC 和成本只能来自现有求解器、执行控制器和持久化数据。解释服务不得重算或改写权威数值。
- 不使用语言模型生成原因，不让前端推断原因。所有原因由后端原因码、优先级和固定中文模板确定性产生。
- 所有“当前时刻”和已执行/待执行判定必须使用统一 `Clock` 与 `PARK_TIMEZONE`，不得读取浏览器或操作系统本地时间。
- 一天保持 96 个可执行区间。图上可保留用于展示期末 SOC 的第 97 个 `24:00` 终点，但该点不可点击、不可作为解释接口参数。
- 已发布计划、预测和快照不可覆盖；接口必须回显 `plan_id`、计划版本和 `snapshot_id`，确保解释可追溯。
- 前端不得计算能量平衡、收益或原因。前端仅格式化后端返回的小数位和文案。
- 任何数据库新增字段先允许旧数据安全读取；旧执行记录没有证据时明确显示“缺少执行解释记录”，不得补造原因。
- 当前工作区已有未提交改动。实施每个任务前先检查目标文件差异，只暂存本任务文件，不回退或覆盖用户已有改动。

---

## 已确认设计基线

### 1. 用户操作

1. 用户在策略页面选择历史、今天或次日。
2. 用户点击负荷、光伏、电价、储能功率或 SOC 曲线中的一个 15 分钟时点。
3. 五张图同步显示同一根时点标线。
4. “调度计划”卡片下方的固定详情区显示该时点的双层解释，不使用悬浮提示承载完整解释，也不打开抽屉。
5. 再次点击其他图上的其他时点时，统一切换选中时点并更新详情。

### 2. 详情区结构

顶部结论使用一行概述，例如：

```text
06:15-06:30 | 日前计划放电 500 kW | 实际执行放电 320 kW | 较计划减少 180 kW
```

下方左右两栏：

- **日前策略**：预测负荷、预测光伏、电价、计划起止 SOC、计划储能功率、计划电网购售电、主原因和次要原因。
- **实际执行**：实测负荷、实测光伏、实际起止 SOC、实际储能功率、实际电网购售电、相对计划偏差、执行状态、主原因和次要原因。

原因必须包含数值证据，例如：

```text
高价时段优先放电：当前电价 1.264 元/kWh，计划放电 500 kW，以减少高价购电。
受 SOC 下限约束：区间起始 SOC 10.8%，可用放电上限 320 kW，因此实际放电较计划减少 180 kW。
```

### 3. 原因优先级

同一时点可能命中多个原因。后端按以下顺序选出一个主原因，其余作为次要原因：

1. 物理与安全约束：故障降额、可用功率、SOC 上下限。
2. 业务约束：电网进出口边界、已纳入计划快照的阶段一业务约束。
3. 期末 SOC 约束：为满足日末回到目标 SOC 而修正。
4. 计划跟随与经济性：高价放电、低价充电、吸收光伏富余、低价差待机、正常跟随日前计划。

本功能只解释现有决策，不改变控制器的功率裁剪优先级，不改变 MILP 目标函数。

### 4. 日期与执行状态

| 页面日期/时点 | 日前策略 | 实际执行 | 展示语义 |
|---|---|---|---|
| 历史日任一 15 分钟区间 | 有 | 有证据则展示 | 无证据时明确提示缺少记录 |
| 今天当前完成区间及之前 | 有 | 有证据则展示 | 使用 Clock 判定已完成区间 |
| 今天当前时刻之后 | 有 | 无 | 显示“尚未执行”，保留预测/计划解释 |
| 次日 00:00-24:00 | 有 | 无 | 全日均为预测/计划解释 |
| `24:00` 期末 SOC 展示点 | 仅展示 | 不适用 | 不可点击，不发请求 |

### 5. 执行证据可信度

执行记录增加明确来源，避免兼容性数据被解释成真实执行：

| `source` | 含义 | 是否允许展示实际执行原因 |
|---|---|---|
| `ACTUAL_EXECUTION_REPLAY` | 基于实测负荷、实测光伏和控制器边界完成的执行回放 | 是 |
| `PLAN_FOLLOW_COMPATIBILITY` | 为兼容旧流程而写入的“实际等于计划”记录 | 否，显示“暂无真实执行证据” |
| `LEGACY_UNKNOWN` | 迁移前旧记录，来源不可证明 | 否，显示“缺少执行解释记录” |

---

## 接口契约

### 1. 日视图计划对齐

扩展现有接口：

```http
GET /api/v1/parks/{park_id}/strategy-day-view?day=2026-08-20&plan_id={plan_id}
```

- `plan_id` 暂设为可选以兼容旧调用方；前端策略页必须传入当前展示计划的 ID。
- 传入 `plan_id` 时，后端校验计划属于 `park_id` 且 `plan_date == day`。
- 计划不存在返回 `404`；园区或日期不匹配返回 `422`。
- 响应新增 `plan_id`、`plan_version`、`snapshot_id`，便于前端和测试校验曲线来源。

### 2. 单时点解释接口

新增接口：

```http
GET /api/v1/parks/{park_id}/strategy-point-explanation
    ?day=2026-08-20
    &slot=06:15
    &plan_id={plan_id}
```

参数规则：

- `day` 是园区时区中的自然日。
- `slot` 仅接受 `00:00` 至 `23:45` 且分钟为 `00/15/30/45` 的区间起点。
- `24:00`、非 15 分钟边界和跨日字符串返回 `422`。
- `plan_id` 必填，必须与园区和日期匹配。
- `slot_end` 由后端按固定 15 分钟时间网格计算。

响应模型：

```python
class StrategyReasonEvidence(BaseModel):
    label: str
    value: float
    unit: Literal["kW", "%", "元/kWh"]


class StrategyReasonDetail(BaseModel):
    code: str
    title: str
    description: str
    priority: int
    evidence: list[StrategyReasonEvidence]


class StrategyDayAheadExplanation(BaseModel):
    available: Literal[True]
    action: Literal["CHARGE", "DISCHARGE", "IDLE"]
    forecast_load_kw: float
    forecast_pv_kw: float
    tariff_price_yuan_per_kwh: float
    storage_power_kw: float
    planned_soc_start_percent: float
    planned_soc_end_percent: float
    grid_import_kw: float
    grid_export_kw: float
    primary_reason: StrategyReasonDetail
    secondary_reasons: list[StrategyReasonDetail]


class StrategyExecutionExplanation(BaseModel):
    available: bool
    availability_reason: Literal[
        "PENDING",
        "NO_PERSISTED_EVIDENCE",
        "PLAN_FOLLOW_COMPATIBILITY",
    ] | None
    source: Literal[
        "ACTUAL_EXECUTION_REPLAY",
        "PLAN_FOLLOW_COMPATIBILITY",
        "LEGACY_UNKNOWN",
    ]
    action: Literal["CHARGE", "DISCHARGE", "IDLE"] | None
    actual_load_kw: float | None
    actual_pv_kw: float | None
    executed_storage_kw: float | None
    executed_soc_start_percent: float | None
    executed_soc_end_percent: float | None
    actual_grid_import_kw: float | None
    actual_grid_export_kw: float | None
    storage_deviation_kw: float | None
    grid_deviation_kw: float | None
    execution_mode: str | None
    status: str | None
    primary_reason: StrategyReasonDetail | None
    secondary_reasons: list[StrategyReasonDetail]


class StrategyPointExplanation(BaseModel):
    park_id: str
    plan_id: str
    plan_version: int
    snapshot_id: str
    day: date
    slot_start: datetime
    slot_end: datetime
    interval_index: int
    day_status: Literal["HISTORY", "TODAY", "FUTURE"]
    selection_state: Literal["EXECUTED", "PENDING"]
    day_ahead: StrategyDayAheadExplanation
    execution: StrategyExecutionExplanation
```

### 3. 持久化执行证据

`execution_points` 新增：

```text
evidence_source       VARCHAR(40) NOT NULL DEFAULT 'LEGACY_UNKNOWN'
evidence_payload      JSON NULL
execution_mode        VARCHAR(24) NULL
```

`evidence_payload` 使用领域模型校验，固定字段如下：

```python
class ExecutionEvidence(BaseModel):
    actual_load_kw: float
    actual_pv_kw: float
    planned_grid_import_kw: float
    planned_grid_export_kw: float
    actual_grid_import_kw: float
    actual_grid_export_kw: float
    requested_storage_kw: float
    available_charge_kw: float
    available_discharge_kw: float
    physical_min_kw: float
    physical_max_kw: float
    terminal_min_kw: float
    terminal_max_kw: float
    plan_storage_deviation_kw: float
    plan_grid_deviation_kw: float
    business_target_deviation_kw: float
```

迁移规则：

- 所有已有记录设置为 `LEGACY_UNKNOWN`，不猜测历史来源。
- `ExecutionRepository.upsert_from_plan()` 新写入 `PLAN_FOLLOW_COMPATIBILITY` 且 `evidence_payload = null`。
- 真实执行回放写入 `ACTUAL_EXECUTION_REPLAY` 和完整 `evidence_payload`。
- 回滚迁移只删除新增列，不触碰既有执行功率和 SOC。

### 4. 数据来源映射

| 展示字段 | 权威来源 |
|---|---|
| 预测负荷、预测光伏、电价、设备参数 | `StoredOptimization.snapshot_payload` 对应索引 |
| 日前储能功率、电网购售电、计划 SOC | `StoredOptimization.plan.points[interval_index]` |
| 实测负荷、实测光伏 | 执行回放输入固化到 `ExecutionEvidence` |
| 实际储能功率、实际 SOC、状态、原因码 | `ExecutionPointRow` |
| 实际电网购售电、请求功率、物理/期末边界 | `ExecutionEvidence` |
| 已执行/待执行 | 注入的统一 `Clock` 与园区 15 分钟时间网格 |

---

## 前端状态矩阵

| 状态 | 详情区行为 |
|---|---|
| 首次加载且尚未选点 | 自动选中 Clock 对应的最近已完成区间；未来日选中 `00:00` |
| 用户手动选点 | 保持手动选择，不被 15 分钟自动刷新抢回当前点 |
| 日期或计划切换 | 清除旧选择和旧缓存，按新日期初始化选点 |
| 解释加载中 | 保留详情区固定高度，显示局部加载态，曲线不闪烁 |
| 接口失败 | 显示“该时点解释加载失败”和重试按钮，不影响曲线使用 |
| 今日未来点/次日 | 日前栏正常，执行栏显示“尚未执行” |
| 历史执行证据缺失 | 日前栏正常，执行栏显示“缺少执行解释记录” |
| 兼容计划跟随记录 | 日前栏正常，执行栏显示“暂无真实执行证据” |
| `24:00` SOC 终点 | 不触发选择；保持上一个有效时点 |

---

## 文件映射

### 领域、数据和后端

- Create: `packages/domain-models/src/energy_domain/explanation.py`
- Modify: `packages/domain-models/src/energy_domain/__init__.py`
- Create: `migrations/versions/0007_execution_evidence.py`
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `apps/api/src/energy_api/repositories/execution_repository.py`
- Modify: `apps/api/src/energy_api/services/execution_controller.py`
- Modify: `apps/api/src/energy_api/services/execution_replay.py`
- Modify: `apps/api/src/energy_api/services/historical_execution_replay.py`
- Modify: `apps/api/src/energy_api/modules/workflow/router.py`
- Create: `apps/api/src/energy_api/modules/dashboard/strategy_explanation.py`
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`

### 前端

- Modify: `apps/web/src/api/schema.ts`
- Modify: `apps/web/src/api/types.ts`
- Modify: `apps/web/src/api/client.ts`
- Create: `apps/web/src/strategyPointSelection.ts`
- Create: `apps/web/src/hooks/useStrategyPointExplanation.ts`
- Create: `apps/web/src/components/StrategyPointExplanationPanel.tsx`
- Modify: `apps/web/src/pages/StrategyPage.tsx`
- Modify: `apps/web/src/styles.css`

### 测试和文档

- Create: `tests/unit/test_strategy_point_explanation.py`
- Modify: `tests/unit/test_execution_controller.py`
- Modify: `tests/unit/test_execution_replay.py`
- Modify: `tests/unit/test_execution_repository.py`
- Modify: `tests/unit/test_historical_execution_replay.py`
- Modify: `tests/contract/test_business_api_contract.py`
- Create: `apps/web/src/strategyPointSelection.test.ts`
- Create: `apps/web/src/strategy-point-explanation.test.ts`
- Modify: `docs/01-PRODUCT_MODULES_AND_PAGES.md`
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `docs/08-BACKEND_API_DATA_TYPES.md`
- Modify: `docs/09-INTRADAY_EXECUTION_ADJUSTMENT_GUIDE_ZH.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

---

## Task 1: 锁定契约、时点边界和计划一致性

**Files:**
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `tests/contract/test_business_api_contract.py`

- [ ] **Step 1: 在 `docs/03` 登记接口字段和语义**

写明以下不可歧义的规则：

```text
strategy-day-view 传 plan_id 时必须按该计划返回曲线。
strategy-point-explanation 的 plan_id 为必填。
slot 表示区间起点，仅允许 00:00-23:45 的 15 分钟边界。
24:00 仅用于期末 SOC 展示，不是第 97 个调度区间。
执行证据不足时必须返回 unavailable，不得使用计划值冒充实测值。
```

- [ ] **Step 2: 先写失败的契约测试**

至少增加这些测试：

```python
def test_strategy_day_view_uses_explicit_plan_id(client: TestClient) -> None:
    first_plan, second_plan = _create_two_plans_for_same_day(client)
    response = client.get(
        f"/api/v1/parks/{first_plan['park_id']}/strategy-day-view",
        params={"day": first_plan["plan_date"], "plan_id": first_plan["id"]},
    )
    assert response.status_code == 200
    assert response.json()["data"]["plan_id"] == first_plan["id"]
    assert response.json()["data"]["plan_id"] != second_plan["id"]


@pytest.mark.parametrize("slot", ["00:01", "06:10", "24:00", "bad-value"])
def test_strategy_point_explanation_rejects_invalid_slot(
    client: TestClient,
    slot: str,
) -> None:
    plan = _create_plan(client)
    response = client.get(
        f"/api/v1/parks/{plan['park_id']}/strategy-point-explanation",
        params={"day": plan["plan_date"], "slot": slot, "plan_id": plan["id"]},
    )
    assert response.status_code == 422
```

- [ ] **Step 3: 运行测试并确认按预期失败**

Run:

```powershell
uv run pytest tests/contract/test_business_api_contract.py -q -k "strategy_point_explanation or explicit_plan_id"
```

Expected: 新接口为 `404` 或响应缺少 `plan_id`，测试失败。

- [ ] **Step 4: 仅提交契约与测试**

```powershell
git add docs/03-DOMAIN_AND_API_CONTRACTS.md tests/contract/test_business_api_contract.py
git commit -m "test: define strategy point explanation contract"
```

---

## Task 2: 建立执行证据领域模型

**Files:**
- Create: `packages/domain-models/src/energy_domain/explanation.py`
- Modify: `packages/domain-models/src/energy_domain/__init__.py`
- Create: `tests/unit/test_strategy_point_explanation.py`

- [ ] **Step 1: 写领域校验失败测试**

覆盖来源枚举、非负可用功率、有限数值和边界顺序：

```python
def test_execution_evidence_rejects_reversed_physical_bounds() -> None:
    with pytest.raises(ValidationError, match="physical_min_kw"):
        ExecutionEvidence(
            actual_load_kw=1200.0,
            actual_pv_kw=300.0,
            planned_grid_import_kw=500.0,
            planned_grid_export_kw=0.0,
            actual_grid_import_kw=580.0,
            actual_grid_export_kw=0.0,
            requested_storage_kw=500.0,
            available_charge_kw=400.0,
            available_discharge_kw=400.0,
            physical_min_kw=200.0,
            physical_max_kw=-200.0,
            terminal_min_kw=-300.0,
            terminal_max_kw=300.0,
            plan_storage_deviation_kw=-80.0,
            plan_grid_deviation_kw=80.0,
            business_target_deviation_kw=0.0,
        )
```

- [ ] **Step 2: 实现领域模型并导出**

实现：

```python
class ExecutionEvidenceSource(StrEnum):
    ACTUAL_EXECUTION_REPLAY = "ACTUAL_EXECUTION_REPLAY"
    PLAN_FOLLOW_COMPATIBILITY = "PLAN_FOLLOW_COMPATIBILITY"
    LEGACY_UNKNOWN = "LEGACY_UNKNOWN"


class ExecutionEvidence(BaseModel):
    model_config = ConfigDict(frozen=True)

    actual_load_kw: float
    actual_pv_kw: float
    planned_grid_import_kw: float
    planned_grid_export_kw: float
    actual_grid_import_kw: float
    actual_grid_export_kw: float
    requested_storage_kw: float
    available_charge_kw: float = Field(ge=0)
    available_discharge_kw: float = Field(ge=0)
    physical_min_kw: float
    physical_max_kw: float
    terminal_min_kw: float
    terminal_max_kw: float
    plan_storage_deviation_kw: float
    plan_grid_deviation_kw: float
    business_target_deviation_kw: float
```

增加模型级校验，确保所有浮点值有限，且 `physical_min_kw <= physical_max_kw`、`terminal_min_kw <= terminal_max_kw`。

- [ ] **Step 3: 运行领域测试**

```powershell
uv run pytest tests/unit/test_strategy_point_explanation.py -q -k "execution_evidence"
```

Expected: PASS。

- [ ] **Step 4: 提交领域模型**

```powershell
git add packages/domain-models/src/energy_domain/explanation.py packages/domain-models/src/energy_domain/__init__.py tests/unit/test_strategy_point_explanation.py
git commit -m "feat: add structured execution evidence model"
```

---

## Task 3: 增加执行证据迁移和存储契约

**Files:**
- Create: `migrations/versions/0007_execution_evidence.py`
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `apps/api/src/energy_api/repositories/execution_repository.py`
- Modify: `tests/unit/test_execution_repository.py`

- [ ] **Step 1: 先写仓储失败测试**

覆盖三种来源和 JSON 往返：

```python
def test_execution_repository_round_trips_actual_replay_evidence(session: Session) -> None:
    evidence = _execution_evidence(actual_load_kw=1250.0, actual_pv_kw=280.0)
    record = _execution_record(
        evidence_source=ExecutionEvidenceSource.ACTUAL_EXECUTION_REPLAY,
        evidence=evidence,
        execution_mode="RECOVERY",
    )
    ExecutionRepository(session).upsert_records([record])

    saved = ExecutionRepository(session).list_for_plan(record.plan_id)

    assert saved[0].evidence_source is ExecutionEvidenceSource.ACTUAL_EXECUTION_REPLAY
    assert saved[0].evidence == evidence
    assert saved[0].execution_mode == "RECOVERY"


def test_plan_compatibility_rows_are_not_marked_as_actual_replay(session: Session) -> None:
    result = ExecutionRepository(session).upsert_from_plan(
        _dispatch_plan(),
        storage_spec=_storage_spec(),
        initial_soc_percent=50.0,
    )
    saved = ExecutionRepository(session).list_for_plan(result.plan_id)
    assert saved[0].evidence_source is ExecutionEvidenceSource.PLAN_FOLLOW_COMPATIBILITY
    assert saved[0].evidence is None
```

- [ ] **Step 2: 运行测试并确认失败**

```powershell
uv run pytest tests/unit/test_execution_repository.py -q -k "evidence or compatibility_rows"
```

Expected: `ExecutionPointRecord` 尚无证据字段，测试失败。

- [ ] **Step 3: 实现迁移、ORM 和仓储映射**

迁移元数据必须是：

```python
revision: str = "0007_execution_evidence"
down_revision: str | None = "0006_backfill_dr_reference_plans"
```

新增 ORM 字段和 `ExecutionPointRecord` 字段；写入时使用 `ExecutionEvidence.model_dump(mode="json")`，读取时用 `ExecutionEvidence.model_validate()`，禁止直接把任意字典传到上层。

- [ ] **Step 4: 验证迁移链和仓储**

```powershell
uv run alembic upgrade head
uv run alembic current
uv run pytest tests/unit/test_execution_repository.py -q
```

Expected: 当前 revision 为 `0007_execution_evidence`，仓储测试 PASS。

- [ ] **Step 5: 验证降级和重新升级**

仅在本地开发数据库执行：

```powershell
uv run alembic downgrade 0006_backfill_dr_reference_plans
uv run alembic upgrade head
```

Expected: 两条命令均成功，原有执行功率/SOC 列未发生变化。

- [ ] **Step 6: 提交迁移和仓储**

```powershell
git add migrations/versions/0007_execution_evidence.py apps/api/src/energy_api/db/models.py apps/api/src/energy_api/repositories/execution_repository.py tests/unit/test_execution_repository.py
git commit -m "feat: persist execution explanation evidence"
```

---

## Task 4: 从控制器和执行回放保留证据

**Files:**
- Modify: `apps/api/src/energy_api/services/execution_controller.py`
- Modify: `apps/api/src/energy_api/services/execution_replay.py`
- Modify: `tests/unit/test_execution_controller.py`
- Modify: `tests/unit/test_execution_replay.py`

- [ ] **Step 1: 写控制器证据测试**

测试只观察控制器已计算的中间边界，不改变功率结果：

```python
def test_controller_returns_bounds_used_for_soc_limited_execution() -> None:
    result = _run_controller(
        planned_kw=500.0,
        current_soc_percent=10.8,
        actual_load_kw=1200.0,
        actual_pv_kw=300.0,
    )
    assert result.executed_kw == pytest.approx(320.0)
    assert result.requested_storage_kw == pytest.approx(500.0)
    assert result.physical_max_kw == pytest.approx(320.0)
    assert "SOC_BOUND" in result.reason_codes
```

- [ ] **Step 2: 写回放证据测试**

```python
def test_replay_point_contains_actual_inputs_and_controller_bounds() -> None:
    point = _run_one_replay_point(actual_load_kw=1300.0, actual_pv_kw=250.0)
    assert point.actual_load_kw == pytest.approx(1300.0)
    assert point.actual_pv_kw == pytest.approx(250.0)
    assert point.actual_grid_import_kw >= 0.0
    assert point.physical_min_kw <= point.executed_kw <= point.physical_max_kw
```

- [ ] **Step 3: 运行测试并确认失败**

```powershell
uv run pytest tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py -q -k "bounds_used or actual_inputs"
```

Expected: 返回模型缺少新字段，测试失败。

- [ ] **Step 4: 扩展返回模型，不改控制逻辑**

`ExecutionControlPoint` 增加：

```text
requested_storage_kw
physical_min_kw
physical_max_kw
terminal_min_kw
terminal_max_kw
```

`ExecutionReplayPoint` 增加：

```text
actual_load_kw
actual_pv_kw
available_charge_kw
available_discharge_kw
requested_storage_kw
physical_min_kw
physical_max_kw
terminal_min_kw
terminal_max_kw
business_target_deviation_kw
execution_mode
```

这些字段必须直接取自当前控制过程已经计算的值，禁止为了生成解释再次运行一套功率决策。

- [ ] **Step 5: 运行控制器与回放完整测试**

```powershell
uv run pytest tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py -q
```

Expected: 原有功率、SOC、原因码断言不变，新证据断言 PASS。

- [ ] **Step 6: 提交证据采集**

```powershell
git add apps/api/src/energy_api/services/execution_controller.py apps/api/src/energy_api/services/execution_replay.py tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py
git commit -m "feat: expose deterministic execution evidence"
```

---

## Task 5: 打通实时工作流与历史回放的证据写入

**Files:**
- Modify: `apps/api/src/energy_api/modules/workflow/router.py`
- Modify: `apps/api/src/energy_api/services/historical_execution_replay.py`
- Modify: `tests/unit/test_historical_execution_replay.py`
- Modify: `tests/contract/test_day_ahead_workflow_contract.py`

- [ ] **Step 1: 写失败测试**

```python
def test_historical_replay_persists_actual_execution_evidence(session: Session) -> None:
    result = replay_historical_execution(_historical_request(), session=session)
    saved = ExecutionRepository(session).list_for_plan(result.plan_id)
    assert saved[0].evidence_source is ExecutionEvidenceSource.ACTUAL_EXECUTION_REPLAY
    assert saved[0].evidence is not None
    assert saved[0].evidence.actual_load_kw == pytest.approx(result.points[0].actual_load_kw)
```

契约测试还需断言日内工作流产生的执行点不是兼容记录。

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/test_historical_execution_replay.py tests/contract/test_day_ahead_workflow_contract.py -q -k "execution_evidence"
```

Expected: 回放字段尚未映射到仓储，测试失败。

- [ ] **Step 3: 在两个写入入口构造同一领域证据**

增加一个纯映射函数，避免实时和历史路径出现字段差异：

```python
def execution_record_from_replay_point(
    *,
    plan_id: str,
    asset_id: str,
    point: ExecutionReplayPoint,
) -> ExecutionPointRecord:
    return ExecutionPointRecord(
        plan_id=plan_id,
        asset_id=asset_id,
        ts=point.ts,
        planned_kw=point.planned_kw,
        actual_kw=point.executed_kw,
        planned_soc_percent=point.planned_soc_percent,
        actual_soc_percent=point.executed_soc_percent,
        status=point.status,
        reason_codes=point.reason_codes,
        commitment_deviation_kw=point.commitment_deviation_kw,
        terminal_soc_deviation_percent=point.terminal_soc_deviation_percent,
        evidence_source=ExecutionEvidenceSource.ACTUAL_EXECUTION_REPLAY,
        evidence=execution_evidence_from_replay_point(point),
        execution_mode=point.execution_mode,
    )


def execution_evidence_from_replay_point(
    point: ExecutionReplayPoint,
) -> ExecutionEvidence:
    return ExecutionEvidence(
        actual_load_kw=point.actual_load_kw,
        actual_pv_kw=point.actual_pv_kw,
        planned_grid_import_kw=point.planned_grid_import_kw,
        planned_grid_export_kw=point.planned_grid_export_kw,
        actual_grid_import_kw=point.actual_grid_import_kw,
        actual_grid_export_kw=point.actual_grid_export_kw,
        requested_storage_kw=point.requested_storage_kw,
        available_charge_kw=point.available_charge_kw,
        available_discharge_kw=point.available_discharge_kw,
        physical_min_kw=point.physical_min_kw,
        physical_max_kw=point.physical_max_kw,
        terminal_min_kw=point.terminal_min_kw,
        terminal_max_kw=point.terminal_max_kw,
        plan_storage_deviation_kw=point.plan_storage_deviation_kw,
        plan_grid_deviation_kw=point.plan_grid_deviation_kw,
        business_target_deviation_kw=point.business_target_deviation_kw,
    )
```

实现时必须像上面一样逐字段显式赋值，不接受 `point.__dict__` 之类的宽泛复制。

- [ ] **Step 4: 运行工作流回归**

```powershell
uv run pytest tests/unit/test_historical_execution_replay.py tests/contract/test_day_ahead_workflow_contract.py -q
```

Expected: PASS。

- [ ] **Step 5: 提交写入链路**

```powershell
git add apps/api/src/energy_api/modules/workflow/router.py apps/api/src/energy_api/services/historical_execution_replay.py tests/unit/test_historical_execution_replay.py tests/contract/test_day_ahead_workflow_contract.py
git commit -m "feat: persist evidence from execution replay workflows"
```

---

## Task 6: 实现确定性的日前与执行原因解释器

**Files:**
- Create: `apps/api/src/energy_api/modules/dashboard/strategy_explanation.py`
- Modify: `tests/unit/test_strategy_point_explanation.py`

- [ ] **Step 1: 写原因优先级和模板失败测试**

至少覆盖：低价充电、高价放电、光伏富余吸收、SOC 边界、期末 SOC 修正、正常跟随、计划偏离、未知旧原因码。

```python
def test_physical_constraint_is_primary_over_plan_deviation() -> None:
    explanation = explain_execution(
        _execution_input(reason_codes=["DAY_AHEAD_PLAN_DEVIATION", "SOC_BOUND"])
    )
    assert explanation.primary_reason.code == "SOC_BOUND"
    assert [item.code for item in explanation.secondary_reasons] == [
        "DAY_AHEAD_PLAN_DEVIATION"
    ]


def test_high_price_discharge_description_uses_backend_values() -> None:
    explanation = explain_day_ahead(
        _day_ahead_input(
            reason_codes=["HIGH_PRICE_DISCHARGE"],
            tariff_price_yuan_per_kwh=1.264,
            storage_power_kw=500.0,
        )
    )
    assert explanation.primary_reason.description == (
        "当前电价 1.264 元/kWh，计划放电 500 kW，以减少高价购电。"
    )
```

- [ ] **Step 2: 运行并确认失败**

```powershell
uv run pytest tests/unit/test_strategy_point_explanation.py -q -k "primary or description"
```

Expected: 解释模块尚不存在，测试失败。

- [ ] **Step 3: 实现纯函数解释器**

规则：

- 输入是指定计划点、冻结快照点和持久化执行证据。
- 输出是已排序的结构化 `StrategyReasonDetail`。
- 小数格式由后端模板固定：功率整数、电价 3 位、SOC 1 位。
- 阈值只能来自计划快照或现有领域规则，不引入页面常量。
- 未知旧原因码使用固定保守模板：`已记录原因码 {code}，当前版本没有更细的数值说明。`
- 任何已知阶段一原因码都必须有专用模板和测试。

建议用不可变映射表达优先级：

```python
REASON_PRIORITY: dict[str, int] = {
    "FAULT_DERATE": 10,
    "SOC_BOUND": 20,
    "CAPACITY_LIMIT": 30,
    "EXPORT_LIMIT": 40,
    "TERMINAL_SOC_GUARD": 50,
    "TERMINAL_SOC": 50,
    "DAY_AHEAD_PLAN_DEVIATION": 60,
    "HIGH_PRICE_DISCHARGE": 70,
    "LOW_PRICE_CHARGE": 70,
    "PV_SURPLUS_ABSORB": 70,
    "PLAN_FOLLOWED": 80,
    "NO_ACTION_LOW_SPREAD": 90,
}
```

- [ ] **Step 4: 增加数值一致性测试**

断言解释只引用输入数据，不改变符号：

```python
def test_charge_action_preserves_negative_storage_sign() -> None:
    result = explain_day_ahead(_day_ahead_input(storage_power_kw=-400.0))
    assert result.action == "CHARGE"
    assert result.storage_power_kw == pytest.approx(-400.0)
```

- [ ] **Step 5: 运行解释器完整测试**

```powershell
uv run pytest tests/unit/test_strategy_point_explanation.py -q
```

Expected: PASS。

- [ ] **Step 6: 提交解释器**

```powershell
git add apps/api/src/energy_api/modules/dashboard/strategy_explanation.py tests/unit/test_strategy_point_explanation.py
git commit -m "feat: add deterministic strategy reason renderer"
```

---

## Task 7: 实现计划对齐的日视图和单时点解释 API

**Files:**
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`
- Modify: `apps/api/src/energy_api/repositories/optimization_repository.py`
- Modify: `tests/contract/test_business_api_contract.py`

- [ ] **Step 1: 增加按 ID 读取已存优化结果的方法**

仓储方法返回现有 `StoredOptimization`，并验证 `park_id`、`plan_date`：

```python
def get_plan_for_day(
    self,
    *,
    plan_id: str,
    park_id: str,
    plan_date: date,
) -> StoredOptimization:
    stored = self.get_plan(plan_id)
    if stored.plan.park_id != park_id or stored.plan.plan_date != plan_date:
        raise ValidationError(
            "调度计划与请求的园区或日期不一致",
            plan_id=plan_id,
            park_id=park_id,
            plan_date=plan_date.isoformat(),
        )
    return stored
```

方法不得回退到“最新计划”；找不到或归属不符时返回明确领域错误，由路由映射为 `404/422`。

- [ ] **Step 2: 为 `strategy-day-view` 接入可选 `plan_id`**

在现有 `get_strategy_day_view` 参数列表增加
`plan_id: str | None = Query(default=None)`。存在 `plan_id` 时调用
`OptimizationRepository.get_plan_for_day()`；未传入时保留现有 `_latest_plan_or_none()`
兼容路径。

存在 `plan_id` 时只读取该计划，并在响应回显 `plan_id`、`plan_version`、`snapshot_id`。

- [ ] **Step 3: 实现时点解析纯函数**

```python
def _strategy_slot_index(slot: str) -> int:
    hour_text, minute_text = slot.split(":", maxsplit=1)
    hour = int(hour_text)
    minute = int(minute_text)
    if hour not in range(24) or minute not in {0, 15, 30, 45}:
        raise ValueError("slot must be a 15-minute interval start")
    return hour * 4 + minute // 15
```

路由将 `ValueError` 转成 `422`。测试同时验证 `00:00 -> 0`、`23:45 -> 95`。

- [ ] **Step 4: 实现解释接口**

执行顺序：

1. 读取 Clock，并换算园区日期状态。
2. 按 `plan_id + park_id + day` 读取计划和冻结快照。
3. 将 `slot` 转为 `interval_index`，读取同索引计划点和快照点。
4. 根据 Clock 判断 `selection_state`。
5. 仅在已执行且证据来源为 `ACTUAL_EXECUTION_REPLAY` 时生成执行解释。
6. 其他情况返回明确 `availability_reason`。
7. 返回计划、快照和时点标识。

- [ ] **Step 5: 补齐状态契约测试**

```python
def test_today_future_slot_returns_plan_and_pending_execution(client: TestClient) -> None:
    plan = _create_today_plan(client)
    response = _get_explanation_after_clock_cutoff(client, plan)
    data = response.json()["data"]
    assert data["selection_state"] == "PENDING"
    assert data["day_ahead"]["available"] is True
    assert data["execution"]["available"] is False
    assert data["execution"]["availability_reason"] == "PENDING"


def test_legacy_execution_row_does_not_fabricate_reason(client: TestClient) -> None:
    plan = _create_historical_plan_with_legacy_execution(client)
    data = _get_explanation(client, plan, slot="06:15").json()["data"]
    assert data["execution"]["available"] is False
    assert data["execution"]["availability_reason"] == "NO_PERSISTED_EVIDENCE"
    assert data["execution"]["primary_reason"] is None
```

- [ ] **Step 6: 运行后端定向测试**

```powershell
uv run pytest tests/unit/test_strategy_point_explanation.py tests/contract/test_business_api_contract.py -q -k "strategy_point_explanation or explicit_plan_id"
```

Expected: PASS。

- [ ] **Step 7: 提交 API**

```powershell
git add apps/api/src/energy_api/modules/dashboard/router.py apps/api/src/energy_api/repositories/optimization_repository.py tests/contract/test_business_api_contract.py
git commit -m "feat: expose plan-aligned strategy point explanations"
```

---

## Task 8: 更新前端类型、客户端、选择状态和请求缓存

**Files:**
- Modify: `apps/web/src/api/schema.ts`
- Modify: `apps/web/src/api/types.ts`
- Modify: `apps/web/src/api/client.ts`
- Create: `apps/web/src/strategyPointSelection.ts`
- Create: `apps/web/src/hooks/useStrategyPointExplanation.ts`
- Create: `apps/web/src/strategyPointSelection.test.ts`
- Modify: `apps/web/src/api/client.test.ts`

- [ ] **Step 1: 写前端失败测试**

选择逻辑必须处理 96/97 点、手动选择和日期切换：

```typescript
it("rejects the 24:00 terminal SOC point", () => {
  expect(selectableIntervalIndex(96)).toBeNull();
});

it("keeps manual selection during automatic clock refresh", () => {
  const state = reduceSelection(
    { mode: "MANUAL", intervalIndex: 25, contextKey: "plan-a|2026-08-20" },
    { type: "CLOCK_REFRESH", suggestedIndex: 26 },
  );
  expect(state.intervalIndex).toBe(25);
});

it("resets selection when plan context changes", () => {
  const state = reduceSelection(
    { mode: "MANUAL", intervalIndex: 25, contextKey: "plan-a|2026-08-20" },
    { type: "CONTEXT_CHANGED", contextKey: "plan-b|2026-08-20", initialIndex: 0 },
  );
  expect(state).toEqual({
    mode: "AUTO",
    intervalIndex: 0,
    contextKey: "plan-b|2026-08-20",
  });
});
```

- [ ] **Step 2: 运行并确认失败**

```powershell
Set-Location apps/web
npm test -- --run src/strategyPointSelection.test.ts src/api/client.test.ts
```

Expected: 新模块和客户端函数不存在，测试失败。

- [ ] **Step 3: 同步 OpenAPI 类型**

启动 API 后从 `/api/v1/openapi.json` 更新 `schema.ts`，在 `types.ts` 导出：

```text
StrategyPointExplanation
StrategyDayAheadExplanation
StrategyExecutionExplanation
StrategyReasonDetail
StrategyReasonEvidence
```

当前仓库尚无独立生成脚本；本任务按现有 `schema.ts` 结构同步，并由后端 OpenAPI 契约测试和 TypeScript 构建共同校验。不得保留与后端字段不一致的手写别名。

- [ ] **Step 4: 更新客户端请求**

```typescript
export function loadStrategyDayView(
  parkId: string,
  day: string,
  planId?: string,
): Promise<StrategyDayView> {
  const params = new URLSearchParams({ day });
  if (planId) params.set("plan_id", planId);
  return get(`/parks/${encodeURIComponent(parkId)}/strategy-day-view?${params}`);
}

export function loadStrategyPointExplanation(
  parkId: string,
  day: string,
  slot: string,
  planId: string,
): Promise<StrategyPointExplanation> {
  const params = new URLSearchParams({ day, slot, plan_id: planId });
  return get(
    `/parks/${encodeURIComponent(parkId)}/strategy-point-explanation?${params}`,
  );
}
```

- [ ] **Step 5: 实现选择 reducer 和请求 hook**

`useStrategyPointExplanation` 要求：

- 缓存键严格为 `${planId}|${day}|${slot}`。
- 相同键不重复请求。
- 切换日期或计划后不显示旧响应。
- 使用 `AbortController` 或请求序号忽略过期响应。
- 只轮询日视图；解释在选点变化或当前选点跨入已执行区间时重新获取。
- 失败状态保留重试函数。

- [ ] **Step 6: 运行前端纯逻辑测试**

```powershell
Set-Location apps/web
npm test -- --run src/strategyPointSelection.test.ts src/api/client.test.ts
```

Expected: PASS。

- [ ] **Step 7: 提交前端数据层**

```powershell
git add apps/web/src/api/schema.ts apps/web/src/api/types.ts apps/web/src/api/client.ts apps/web/src/api/client.test.ts apps/web/src/strategyPointSelection.ts apps/web/src/strategyPointSelection.test.ts apps/web/src/hooks/useStrategyPointExplanation.ts
git commit -m "feat: add strategy point selection data flow"
```

---

## Task 9: 接入多图联动和双层解释面板

**Files:**
- Create: `apps/web/src/components/StrategyPointExplanationPanel.tsx`
- Modify: `apps/web/src/pages/StrategyPage.tsx`
- Modify: `apps/web/src/styles.css`
- Create: `apps/web/src/strategy-point-explanation.test.ts`

- [ ] **Step 1: 写 UI 源码契约失败测试**

项目当前没有 React Testing Library，使用现有 Vitest 风格验证关键交互契约，不在本任务引入新的测试框架：

```typescript
it("passes the displayed plan id to the day view and explanation requests", () => {
  const source = readFileSync("src/pages/StrategyPage.tsx", "utf8");
  expect(source).toContain("loadStrategyDayView(data.park.id, selectedDate, plan.id)");
  expect(source).toContain("useStrategyPointExplanation");
});

it("replaces the first-correction-only summary with the selected point panel", () => {
  const source = readFileSync("src/pages/StrategyPage.tsx", "utf8");
  expect(source).not.toContain("executionCorrection =");
  expect(source).toContain("StrategyPointExplanationPanel");
});
```

- [ ] **Step 2: 运行并确认失败**

```powershell
Set-Location apps/web
npm test -- --run src/strategy-point-explanation.test.ts
```

Expected: 页面尚未接入，测试失败。

- [ ] **Step 3: 抽取并实现详情组件**

`StrategyPointExplanationPanel` 接收：

```typescript
interface StrategyPointExplanationPanelProps {
  explanation: StrategyPointExplanation | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}
```

组件规则：

- 顶部结论一行允许在窄屏自然换行，不截断关键数值。
- 双栏在桌面按 `1fr 1fr`；窄屏改为上下排列。
- 数值标签和单位由响应提供，功率显示整数、SOC 1 位、电价 3 位。
- 主原因视觉权重高于次要原因，但不使用大面积卡片嵌套。
- `PENDING`、`NO_PERSISTED_EVIDENCE`、`PLAN_FOLLOW_COMPATIBILITY` 使用不同且固定的中文文案。
- 使用 Lucide 的刷新图标按钮执行重试，提供 tooltip 和可访问名称。

- [ ] **Step 4: 为五张图接入统一点击事件和标线**

ECharts 点击只读取点索引：

```typescript
const chartEvents = {
  click: (params: { dataIndex?: number }) => {
    if (typeof params.dataIndex !== "number") return;
    const intervalIndex = selectableIntervalIndex(params.dataIndex);
    if (intervalIndex === null) return;
    selectInterval(intervalIndex);
  },
};
```

所有 option 构造函数接收 `selectedIntervalIndex`，在每条图的首个 series 上添加相同 `markLine`。`silent: true`，避免标线自身抢占点击事件。

- [ ] **Step 5: 替换旧“首个执行修正”区域**

删除：

```text
const executionCorrection = dayView?.storage.execution.find(
  (point) => point.reason_codes[0] !== "PLAN_FOLLOWED",
);
execution-correction 静态块
```

在现有“调度计划”卡片内部、调度摘要下方放置详情组件。不得改变此前已确认的策略页上下布局比例。

- [ ] **Step 6: 增加稳定尺寸和响应式样式**

关键约束：

```css
.strategy-point-explanation {
  min-height: 178px;
}

.strategy-point-columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 16px;
}

@media (max-width: 900px) {
  .strategy-point-columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
```

颜色沿用当前策略页的负荷、光伏、电价、储能色，避免新增单一色调主题。详情区不得挤压两张主调度图到不可读高度。

- [ ] **Step 7: 运行前端测试和构建**

```powershell
Set-Location apps/web
npm test -- --run
npm run build
```

Expected: Vitest PASS；TypeScript 和 Vite 构建 PASS。ECharts 大包提示可记录，但不得有构建错误。

- [ ] **Step 8: 提交 UI**

```powershell
git add apps/web/src/components/StrategyPointExplanationPanel.tsx apps/web/src/pages/StrategyPage.tsx apps/web/src/styles.css apps/web/src/strategy-point-explanation.test.ts
git commit -m "feat: show linked strategy point explanations"
```

---

## Task 10: 完成场景验收、文档登记和全量验证

**Files:**
- Modify: `docs/01-PRODUCT_MODULES_AND_PAGES.md`
- Modify: `docs/08-BACKEND_API_DATA_TYPES.md`
- Modify: `docs/09-INTRADAY_EXECUTION_ADJUSTMENT_GUIDE_ZH.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`
- Review: all files listed in this plan

- [ ] **Step 1: 更新用户界面与执行说明文档**

`docs/01` 记录点击联动、固定详情区、加载/空/错/延迟状态。

`docs/08` 记录 `strategy-day-view` 的计划追溯字段、单时点解释接口参数、
响应字段、三种不可用原因和 `422/404` 错误条件。

`docs/09` 记录：

- 日前原因来自已发布计划与冻结快照。
- 执行原因来自执行控制器证据，不是事后猜测。
- 三种 `evidence_source` 的可信语义。
- 原因优先级和数值格式。
- 96 个区间与 `24:00` 终点的区别。

- [ ] **Step 2: 运行后端定向回归**

```powershell
Set-Location D:\13.园区智慧能源预测与优化调度平台
uv run pytest tests/unit/test_strategy_point_explanation.py tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py tests/unit/test_historical_execution_replay.py tests/contract/test_day_ahead_workflow_contract.py tests/contract/test_business_api_contract.py -q
```

Expected: PASS。

- [ ] **Step 3: 运行全量质量检查**

```powershell
uv run pytest -q
uv run ruff check apps packages tests
uv run ruff format --check apps packages tests
uv run mypy
uv run python scripts/check_clock_usage.py
Set-Location apps/web
npm test -- --run
npm run build
```

Expected: 所有命令 PASS；时钟扫描不得出现业务代码直接读取系统时间。

- [ ] **Step 4: 在 5196 页面完成视觉与交互验收**

启动或复用 API，并在未占用端口启动前端：

```powershell
Set-Location D:\13.园区智慧能源预测与优化调度平台\apps\web
npm run dev -- --host 127.0.0.1 --port 5196
```

逐项确认：

1. 历史日点击 `06:15`，五图标线一致，日前与执行两栏都有对应数值。
2. 今天点击 Clock 当前完成区间，执行栏显示真实回放证据。
3. 今天点击当前时刻之后，日前栏正常，执行栏显示“尚未执行”。
4. 次日点击 `00:00` 和 `23:45`，均只显示计划解释。
5. 点击 SOC 曲线 `24:00` 终点不切换、不请求第 97 点。
6. 快速连续点击三个时点，最终详情只对应最后点击点，无旧响应覆盖。
7. 切换计划配置或重新生成计划后，曲线和详情 `plan_id` 一致。
8. 模拟接口失败后显示局部错误和重试，其他页面内容仍可操作。
9. 1920x1080 与窄屏下文字不重叠，详情面板不挤压主图。

- [ ] **Step 5: 检查契约覆盖和未完成标记**

```powershell
Set-Location D:\13.园区智慧能源预测与优化调度平台
$forbidden = @(('TO' + 'DO'), ('FIX' + 'ME'), 'except:\s*pass')
rg -n ($forbidden -join '|') apps packages tests docs/01-PRODUCT_MODULES_AND_PAGES.md docs/03-DOMAIN_AND_API_CONTRACTS.md docs/08-BACKEND_API_DATA_TYPES.md docs/09-INTRADAY_EXECUTION_ADJUSTMENT_GUIDE_ZH.md
git diff --check
git status --short
```

Expected: 新增代码没有未完成标记或静默异常；`git diff --check` 无输出；`git status` 中用户原有改动仍被保留。

- [ ] **Step 6: 在维护日志记录实际结果**

`docs/07-MAINTENANCE_LOG.md` 登记：

```text
变更日期、影响范围、接口路径、迁移 revision、原因优先级、三种证据来源、
已执行的测试命令与通过数量、5196 视觉验收结果、仍存在的真实数据缺口。
```

不得写入未实际执行的测试结果。

- [ ] **Step 7: 提交文档和最终验收记录**

```powershell
git add docs/01-PRODUCT_MODULES_AND_PAGES.md docs/08-BACKEND_API_DATA_TYPES.md docs/09-INTRADAY_EXECUTION_ADJUSTMENT_GUIDE_ZH.md docs/07-MAINTENANCE_LOG.md
git commit -m "docs: document strategy point explanation workflow"
```

---

## Definition of Done

- [ ] 点击任一有效 15 分钟点，所有相关图同步选中同一时点。
- [ ] 日前解释与当前显示的 `plan_id`、计划版本、冻结快照完全一致。
- [ ] 实际解释只在存在 `ACTUAL_EXECUTION_REPLAY` 证据时展示。
- [ ] 今天未来时点和次日时点正常展示计划解释，并明确标识尚未执行。
- [ ] 历史缺失证据和兼容计划跟随记录均不会生成伪实际原因。
- [ ] `24:00` 只作为期末 SOC 展示点，不能触发解释请求。
- [ ] 原因主次顺序稳定；相同输入产生完全相同的文案和数值。
- [ ] 前端不计算权威功率、SOC、收益、能量平衡或原因。
- [ ] 控制器与 MILP 的原有功率输出、约束和期末 SOC 行为没有变化。
- [ ] API 契约、OpenAPI/TypeScript 类型、契约测试和文档同步。
- [ ] 数据库迁移可升级、可降级，旧记录可读且不会被误标为真实执行。
- [ ] 后端全量测试、Ruff、格式检查、mypy、Clock 红线检查、前端测试和构建全部通过。
- [ ] 5196 页面在桌面和窄屏完成视觉、点击、快速切换和错误态验收。

## 非目标

- 不解释或预测未来的实际偏差。
- 不让用户通过解释面板修改计划或控制功率。
- 不为旧记录回填无法证明的实测证据。
- 不新增自然语言自由问答或大模型解释。
- 不改变当前优化目标函数、设备约束、收益口径和执行控制优先级。
- 不把实验性的阶段二/三能力扩展到阶段一主流程。
