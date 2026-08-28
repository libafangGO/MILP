# 储能日前 PCS 裕度、三态运行与启动成本 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不改动现有园区功率平衡、SOC、购售电、需量控制和 DR 主体逻辑的前提下，为日前储能模型增加 PCS 连续功率裕度、三态最低调度功率和可核算的充放电启动成本。

**Architecture:** 新参数进入 `OptimizationParameters` 并随不可变 Snapshot 冻结；MILP 仅替换储能功率边界、储能状态和启动识别部分，其余约束保持原表达式。独立校验器按快照重新计算有效功率边界与最低功率，收益模块使用求解器导出的启动计数核算人民币启动成本，并通过现有持久化和明细 API 输出。

**Tech Stack:** Python 3.12、Pydantic、Pyomo、HiGHS、FastAPI、SQLAlchemy、Alembic、Pytest、TypeScript。

**Spec:** `docs/superpowers/plans/2026-08-26-day-ahead-pcs-three-state-start-cost.md`（本文件“方案评估与已确认设计”章节），契约基线为 `docs/03-DOMAIN_AND_API_CONTRACTS.md`。

## Global Constraints

- 时间粒度固定为 15 分钟、一天 96 点，储能功率仍为正值放电、负值充电。
- 不改动园区功率平衡、SOC 演化、购售电互斥、并网限制、需量控制、DR、弃光和期末 SOC 主体逻辑。
- `dispatch_reserve_ratio=0`、`min_charge_kw=0`、`min_discharge_kw=0`、两类启动成本均为 0 时，权威功率、SOC 和收益应与当前零切换成本模型保持一致。
- 不引入固定 `0.85` 连续功率比例，也不实现反转专用惩罚、最小持续时间、SOC 降额、分段效率、ramp 或日内滚动优化。
- 所有新参数必须进入不可变 Snapshot 和 checksum；已发布计划与历史 Snapshot 不覆盖、不重算。
- `*_yuan_*` 字段一律表示真实人民币成本；本次不新增只影响求解器而不进入财务收益的平滑权重。
- 独立校验器不得复用 Pyomo 约束表达式。
- 当前工作区已有大量未提交改动；执行时只修改本计划列出的文件，并在每次提交前检查差异，避免覆盖用户现有变更。

---

## 方案评估与已确认设计

### 1. 结论

原方案方向正确，可以增量实现，但必须补足以下四项，否则启动次数、收益和兼容性会出现歧义：

1. `charge_start`、`discharge_start` 必须为 Binary，且同时设置下界和上界，保证成本为 0 时启动变量仍精确等于“本时段已开、上时段未开”，不能只写 `start >= on[t] - on[t-1]`。
2. 当 `min_charge_kw` 或 `min_discharge_kw` 为 0 时，`*_on` 表示已提交的运行方向，允许该状态下功率为 0；模型可能保持同一方向在线以避免再次启动。若业务要求功率为 0 必须显示 idle，应把相应最低调度功率配置为正值。本次不偷偷加入 epsilon、待机成本或最小持续时间。
3. 启动次数必须从 MILP 的启动变量导出，不能只根据清洗后的 `charge_kw/discharge_kw` 反推；否则最低功率为 0 时财务启动成本可能与目标函数不一致。
4. 当前 `storage_switch_cost_yuan_per_transition` 名称和单位已明确为人民币。新模型继续兼容该字段，但把它作为缺省的充电启动单价和放电启动单价；新建快照使用 `opt-param-v3` 标记语义变化。

### 2. 参数与有效边界

在 `OptimizationParameters` 新增：

```python
dispatch_reserve_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
min_charge_kw: float = Field(default=0.0, ge=0.0)
min_discharge_kw: float = Field(default=0.0, ge=0.0)
charge_start_cost_yuan_per_start: float | None = Field(default=None, ge=0.0)
discharge_start_cost_yuan_per_start: float | None = Field(default=None, ge=0.0)
storage_switch_cost_yuan_per_transition: float = Field(default=25.0, ge=0.0)
parameter_version: str = "opt-param-v3"
```

有效启动单价采用以下优先级：

```python
effective_charge_start_cost = (
    charge_start_cost_yuan_per_start
    if charge_start_cost_yuan_per_start is not None
    else storage_switch_cost_yuan_per_transition
)
effective_discharge_start_cost = (
    discharge_start_cost_yuan_per_start
    if discharge_start_cost_yuan_per_start is not None
    else storage_switch_cost_yuan_per_transition
)
```

日前有效功率边界为：

```text
P_da_charge_max    = max_charge_kw    × (1 - dispatch_reserve_ratio)
P_da_discharge_max = max_discharge_kw × (1 - dispatch_reserve_ratio)
charge_limit[t]    = min(P_da_charge_max,    available_charge_kw[t])
discharge_limit[t] = min(P_da_discharge_max, available_discharge_kw[t])
```

Snapshot 构造时拒绝 `min_charge_kw > P_da_charge_max` 或 `min_discharge_kw > P_da_discharge_max`。单个时段的 `available_*[t] < min_*` 不作为输入错误，该时段对应运行状态会被约束为 0，从而自动待机；若需量或并网硬约束又要求该时段必须动作，则由求解器返回不可行。

### 3. 三态与精确启动识别

每个时段新增五个 Binary：

```text
charge_on[t] + discharge_on[t] + idle_on[t] = 1

min_charge_kw × charge_on[t] <= charge_kw[t]
charge_kw[t] <= charge_limit[t] × charge_on[t]

min_discharge_kw × discharge_on[t] <= discharge_kw[t]
discharge_kw[t] <= discharge_limit[t] × discharge_on[t]
```

对 `t > 0`，两类启动变量分别采用完整线性化：

```text
charge_start[t] >= charge_on[t] - charge_on[t-1]
charge_start[t] <= charge_on[t]
charge_start[t] <= 1 - charge_on[t-1]

discharge_start[t] >= discharge_on[t] - discharge_on[t-1]
discharge_start[t] <= discharge_on[t]
discharge_start[t] <= 1 - discharge_on[t-1]
```

对 `t = 0`，前态固定为 idle：

```text
charge_start[0] = charge_on[0]
discharge_start[0] = discharge_on[0]
```

因此进入 idle 不计启动成本；`charge → discharge` 只记一次放电启动，`discharge → charge` 只记一次充电启动。本次不增加额外反转成本。

### 4. 财务勾稽

本次把所有启动单价视为真实人民币成本，不新增“仅优化器平滑权重”。收益关系调整为：

```text
optimized_cost = energy_cost - export_revenue + dr_execution_cost
gross_benefit  = baseline_cost - optimized_cost
start_cost     = charge_start_count × charge_start_cost
               + discharge_start_count × discharge_start_cost
net_benefit    = gross_benefit - degradation_cost - start_cost
```

`BenefitResult` 新增分方向启动次数、分方向启动成本和总启动成本。`optimized_cost_yuan` 继续保持现有电能与 DR 成本口径，启动成本与衰减成本一样在净收益层扣除，避免改变现有毛收益含义。

### 5. 兼容性边界

- 旧请求仅提供 `storage_switch_cost_yuan_per_transition` 时，该值同时映射为两类启动单价。
- 新分方向字段优先于旧统一字段；只提供其中一个分方向字段时，另一方向仍回退到旧字段。
- 新请求和自动日前工作流写入 `parameter_version="opt-param-v3"`。
- 历史计划、收益结果和 Snapshot 保持原值；数据库新增列以 0 回填，不重新求解历史日期。
- 新旧模型的二进制状态不要求一致；兼容性比较只检查零新增参数时的功率、SOC、成本和净收益。

---

## 文件责任映射

| 文件 | 责任 |
|---|---|
| `packages/domain-models/src/energy_domain/optimization.py` | 新优化参数、有效启动单价、Snapshot 跨字段校验 |
| `packages/domain-models/src/energy_domain/benefit.py` | 启动次数/成本字段与收益勾稽 |
| `apps/optimizer/src/energy_optimizer/model.py` | 有效功率边界、三态、精确启动识别、目标函数与启动计数提取 |
| `apps/optimizer/src/energy_optimizer/validator.py` | 独立复算功率裕度、互斥和最低调度功率 |
| `apps/optimizer/src/energy_optimizer/benefit.py` | 人民币启动成本核算 |
| `apps/api/src/energy_api/modules/optimization/router.py` | 新请求参数、Snapshot 传递和优化明细输出 |
| `apps/api/src/energy_api/modules/workflow/router.py` | 自动日前工作流写入 `opt-param-v3` |
| `apps/api/src/energy_api/modules/review/router.py` | 日复盘收益明细输出 |
| `apps/api/src/energy_api/modules/dashboard/router.py` | 收益明细接口输出 |
| `apps/api/src/energy_api/db/models.py` | 启动统计持久化列 |
| `apps/api/src/energy_api/repositories/optimization_repository.py` | 启动统计读写映射 |
| `migrations/versions/0010_storage_start_cost_breakdown.py` | 追加式数据库迁移，旧记录回填 0 |
| `apps/web/src/api/schema.ts` | 同步 OpenAPI TypeScript 类型，不新增页面控制逻辑 |
| `apps/web/src/pages/StrategyPage.tsx` | 策略页创建请求使用 `opt-param-v3`，不新增表单 |
| `docs/03-DOMAIN_AND_API_CONTRACTS.md` | 权威字段、方程和收益勾稽 |
| `docs/08-BACKEND_API_DATA_TYPES.md` | API 请求与收益响应字段说明 |
| `docs/07-MAINTENANCE_LOG.md` | 变更决策、影响面和验证证据 |

---

### Task 1: 先锁定参数与收益契约

**Files:**
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `docs/08-BACKEND_API_DATA_TYPES.md`
- Modify: `packages/domain-models/src/energy_domain/optimization.py`
- Modify: `packages/domain-models/src/energy_domain/benefit.py`
- Modify: `tests/unit/test_optimization_parameters.py`
- Modify: `tests/unit/test_domain_models.py`

**Interfaces:**
- Produces: `OptimizationParameters.effective_charge_start_cost_yuan_per_start: float`。
- Produces: `OptimizationParameters.effective_discharge_start_cost_yuan_per_start: float`。
- Produces: `BenefitResult.charge_start_count`、`discharge_start_count`、`charge_start_cost_yuan`、`discharge_start_cost_yuan`、`storage_start_cost_yuan`。
- Consumes: 现有 `storage_switch_cost_yuan_per_transition` 作为兼容回退值。

- [ ] **Step 1: 更新权威契约**

在 `docs/03` 的优化请求、MILP 方程和 BenefitResult 勾稽中写入本计划“参数与有效边界”“三态与精确启动识别”“财务勾稽”的精确字段和公式；在 `docs/08` 同步请求/响应字段及单位。

- [ ] **Step 2: 写参数校验和回退逻辑的失败测试**

```python
def test_day_ahead_storage_parameters_default_to_legacy_behavior() -> None:
    params = OptimizationParameters()
    assert params.dispatch_reserve_ratio == 0.0
    assert params.min_charge_kw == 0.0
    assert params.min_discharge_kw == 0.0
    assert params.effective_charge_start_cost_yuan_per_start == 25.0
    assert params.effective_discharge_start_cost_yuan_per_start == 25.0


def test_directional_start_cost_overrides_legacy_cost_independently() -> None:
    params = OptimizationParameters(
        storage_switch_cost_yuan_per_transition=25.0,
        charge_start_cost_yuan_per_start=3.0,
    )
    assert params.effective_charge_start_cost_yuan_per_start == 3.0
    assert params.effective_discharge_start_cost_yuan_per_start == 25.0
```

再覆盖 reserve 小于 0、大于 1，以及三个功率/成本字段为负时 Pydantic 拒绝输入。

- [ ] **Step 3: 运行测试并确认新字段尚不存在**

Run: `uv run pytest tests/unit/test_optimization_parameters.py tests/unit/test_domain_models.py -q`

Expected: FAIL，错误指向新增参数、有效成本属性或 BenefitResult 字段尚未定义。

- [ ] **Step 4: 实现最小领域模型变更**

按本计划字段定义扩展 `OptimizationParameters`，并把新建参数对象的默认版本更新为 `opt-param-v3`；使用只读 property 实现旧字段回退。扩展 `BenefitResult` 并增加两条勾稽：总启动成本等于分方向之和，净收益等于毛收益减衰减和总启动成本。

```python
expected_start_cost = self.charge_start_cost_yuan + self.discharge_start_cost_yuan
expected_net = (
    self.gross_benefit_yuan
    - self.degradation_cost_yuan
    - self.storage_start_cost_yuan
)
```

- [ ] **Step 5: 增加 Snapshot 跨字段校验**

```python
da_charge_max = self.storage_spec.max_charge_kw * (
    1.0 - self.parameters.dispatch_reserve_ratio
)
da_discharge_max = self.storage_spec.max_discharge_kw * (
    1.0 - self.parameters.dispatch_reserve_ratio
)
if self.parameters.min_charge_kw > da_charge_max:
    raise ValueError("min_charge_kw 不得超过 PCS 日前充电上限")
if self.parameters.min_discharge_kw > da_discharge_max:
    raise ValueError("min_discharge_kw 不得超过 PCS 日前放电上限")
```

- [ ] **Step 6: 运行领域测试**

Run: `uv run pytest tests/unit/test_optimization_parameters.py tests/unit/test_domain_models.py -q`

Expected: PASS。

- [ ] **Step 7: 提交契约变更**

```powershell
git add docs/03-DOMAIN_AND_API_CONTRACTS.md docs/08-BACKEND_API_DATA_TYPES.md packages/domain-models/src/energy_domain/optimization.py packages/domain-models/src/energy_domain/benefit.py tests/unit/test_optimization_parameters.py tests/unit/test_domain_models.py
git commit -m "[S1-06] 定义日前储能三态与启动成本契约"
```

### Task 2: 用有效功率边界替换现有额定功率边界

**Files:**
- Modify: `apps/optimizer/src/energy_optimizer/model.py`
- Modify: `tests/unit/test_optimizer_engine.py`

**Interfaces:**
- Produces: `_storage_power_limits_kw(snapshot: SnapshotContent) -> tuple[list[float], list[float]]`。
- Consumes: `dispatch_reserve_ratio`、设备额定充放电功率和 96 点 `available_*_kw`。

- [ ] **Step 1: 扩展测试快照工厂参数**

为 `make_snapshot()` 增加 `dispatch_reserve_ratio`、`min_charge_kw`、`min_discharge_kw`、两类分方向启动成本和可选的 96 点 available 数组，默认值均保持现有测试行为。

- [ ] **Step 2: 写 reserve 和 available 共同限幅的失败测试**

```python
def test_dispatch_reserve_reduces_day_ahead_charge_limit() -> None:
    snapshot = make_snapshot(
        prices=[0.1] + [1.5] + [0.6] * 94,
        max_charge_kw=100.0,
        max_discharge_kw=100.0,
        dispatch_reserve_ratio=0.2,
    )
    result = solve_dispatch(snapshot)
    assert result.plan.points[0].charge_kw == pytest.approx(80.0, abs=1e-6)


def test_available_power_remains_tighter_than_reserved_rating() -> None:
    available_charge_kw = [50.0] + [100.0] * 95
    snapshot = make_snapshot(
        prices=[0.1] + [1.5] + [0.6] * 94,
        max_charge_kw=100.0,
        dispatch_reserve_ratio=0.2,
        available_charge_kw=available_charge_kw,
    )
    result = solve_dispatch(snapshot)
    assert result.plan.points[0].charge_kw == pytest.approx(50.0, abs=1e-6)
```

放电方向增加同构测试，确保公式不是只作用于充电。

- [ ] **Step 3: 运行聚焦测试并确认失败**

Run: `uv run pytest tests/unit/test_optimizer_engine.py -q -k "dispatch_reserve or available_power"`

Expected: FAIL，现有模型仍使用额定功率与 available 的直接最小值。

- [ ] **Step 4: 实现共享的模型内功率边界 helper**

```python
def _storage_power_limits_kw(snapshot: SnapshotContent) -> tuple[list[float], list[float]]:
    ratio = snapshot.parameters.dispatch_reserve_ratio
    da_charge_max = snapshot.storage_spec.max_charge_kw * (1.0 - ratio)
    da_discharge_max = snapshot.storage_spec.max_discharge_kw * (1.0 - ratio)
    return (
        [min(da_charge_max, value) for value in snapshot.available_charge_kw],
        [min(da_discharge_max, value) for value in snapshot.available_discharge_kw],
    )
```

`_build_model()` 只替换原有 `charge_limits_kw/discharge_limits_kw` 计算，暂不改其他约束。

- [ ] **Step 5: 运行边界和现有黄金样例**

Run: `uv run pytest tests/unit/test_optimizer_engine.py -q -k "dispatch_reserve or available_power or golden_two_slot or zero_power"`

Expected: PASS。

- [ ] **Step 6: 提交 PCS 裕度变更**

```powershell
git add apps/optimizer/src/energy_optimizer/model.py tests/unit/test_optimizer_engine.py
git commit -m "[S1-06] 增加日前 PCS 连续功率裕度"
```

### Task 3: 将单一 storage_mode 替换为三态和精确启动变量

**Files:**
- Modify: `apps/optimizer/src/energy_optimizer/model.py`
- Modify: `tests/unit/test_optimizer_engine.py`

**Interfaces:**
- Removes internal variables: `storage_mode[t]`、`storage_switch[t]` 及其 up/down 约束。
- Produces internal Binary variables: `charge_on[t]`、`discharge_on[t]`、`idle_on[t]`、`charge_start[t]`、`discharge_start[t]`。
- Produces: `_extract_storage_start_counts(model) -> tuple[int, int]`。

- [ ] **Step 1: 写六种状态转换的白盒失败测试**

构建平电价、零最低功率快照，调用 `_build_model()` 后固定前 8 个时段状态，其余时段固定 idle：

```python
states = [
    (0, 0, 1),  # idle
    (1, 0, 0),  # idle -> charge
    (0, 0, 1),  # charge -> idle
    (0, 1, 0),  # idle -> discharge
    (0, 0, 1),  # discharge -> idle
    (1, 0, 0),  # idle -> charge
    (0, 1, 0),  # charge -> discharge
    (1, 0, 0),  # discharge -> charge
]
expected_charge_start = [0, 1, 0, 0, 0, 1, 0, 1]
expected_discharge_start = [0, 0, 0, 1, 0, 0, 1, 0]
```

另加 `t=0` 固定 charge 和固定 discharge 的两个参数化用例，断言前态 idle 时分别记一次启动。

- [ ] **Step 2: 运行转换测试并确认失败**

Run: `uv run pytest tests/unit/test_optimizer_engine.py -q -k "storage_state_transition or initial_storage_start"`

Expected: FAIL，三态和分方向启动变量尚未定义。

- [ ] **Step 3: 定义三态与最低功率约束**

```python
model.charge_on = pyo.Var(model.t, domain=pyo.Binary)
model.discharge_on = pyo.Var(model.t, domain=pyo.Binary)
model.idle_on = pyo.Var(model.t, domain=pyo.Binary)
model.charge_start = pyo.Var(model.t, domain=pyo.Binary)
model.discharge_start = pyo.Var(model.t, domain=pyo.Binary)

model.storage_state = pyo.Constraint(
    model.t,
    rule=lambda m, t: m.charge_on[t] + m.discharge_on[t] + m.idle_on[t] == 1,
)
model.charge_minimum = pyo.Constraint(
    model.t,
    rule=lambda m, t: m.charge_kw[t] >= params.min_charge_kw * m.charge_on[t],
)
model.charge_maximum = pyo.Constraint(
    model.t,
    rule=lambda m, t: m.charge_kw[t] <= charge_limits_kw[t] * m.charge_on[t],
)
```

放电方向使用同构约束。删除旧 `storage_mode/storage_switch` 定义和约束，不改 `grid_mode`。

- [ ] **Step 4: 实现启动变量完整线性化**

对 `t=0` 使用等式；对 `t>0` 每个方向分别增加 lower、current upper 和 previous upper 三组约束。启动变量保留 Binary，即使启动成本为 0 也能由状态唯一确定。

- [ ] **Step 5: 替换目标函数启动项**

```python
start_cost = (
    params.effective_charge_start_cost_yuan_per_start
    * sum(model.charge_start[t] for t in model.t)
    + params.effective_discharge_start_cost_yuan_per_start
    * sum(model.discharge_start[t] for t in model.t)
)
```

删除旧 `storage_switch` 目标项；电费、上网收益、衰减、需量和 DR 项保持原样。

- [ ] **Step 6: 实现求解器启动计数提取**

```python
def _extract_storage_start_counts(model: pyo.ConcreteModel) -> tuple[int, int]:
    charge_count = sum(round(float(pyo.value(model.charge_start[t]))) for t in model.t)
    discharge_count = sum(round(float(pyo.value(model.discharge_start[t]))) for t in model.t)
    return charge_count, discharge_count
```

只使用 Binary 求解值，不根据清洗后的功率推导。

- [ ] **Step 7: 运行状态转换、黄金样例和切换回归**

Run: `uv run pytest tests/unit/test_optimizer_engine.py -q -k "storage_state_transition or initial_storage_start or golden_two_slot or switch"`

Expected: PASS；旧“切换惩罚减少反转”测试改写为“启动成本减少重复启动”，不再断言旧 `storage_switch` 语义。

- [ ] **Step 8: 提交三态模型**

```powershell
git add apps/optimizer/src/energy_optimizer/model.py tests/unit/test_optimizer_engine.py
git commit -m "[S1-06] 将日前储能切换逻辑改为三态启动模型"
```

### Task 4: 独立校验 reserve、互斥和最低调度功率

**Files:**
- Modify: `apps/optimizer/src/energy_optimizer/validator.py`
- Modify: `tests/unit/test_optimizer_engine.py`

**Interfaces:**
- Consumes: Snapshot 中的额定功率、`dispatch_reserve_ratio`、96 点 available 和最低调度功率。
- Preserves: 原功率平衡、SOC、购售电、并网、需量、DR、弃光和期末 SOC 校验。

- [ ] **Step 1: 写非法计划失败测试**

基于合法求解结果深拷贝计划并直接篡改单点，分别断言校验器拒绝：

```python
with pytest.raises(DispatchValidationError, match="日前充电功率上限"):
    validate_dispatch_plan(snapshot, reserve_violating_plan)

with pytest.raises(DispatchValidationError, match="违反充放互斥"):
    validate_dispatch_plan(snapshot, simultaneous_plan)

with pytest.raises(DispatchValidationError, match="低于最小充电功率"):
    validate_dispatch_plan(snapshot, below_min_charge_plan)

with pytest.raises(DispatchValidationError, match="低于最小放电功率"):
    validate_dispatch_plan(snapshot, below_min_discharge_plan)
```

把新检查放在功率平衡和 SOC 之前，使每个伪造计划稳定命中目标错误。

- [ ] **Step 2: 写 available 低于最低功率时自动 idle 的黑盒测试**

设置某个低价时段 `available_charge_kw=10`、`min_charge_kw=20`，断言该时段 `charge_kw=0`。再设置 `DEMAND_CAPACITY_CONTROL`、`grid_import_cap_kw` 强制放电，同时令所有 `available_discharge_kw=10 < min_discharge_kw=20`，断言 `solve_dispatch()` 抛出 `InfeasibleError`。

- [ ] **Step 3: 运行测试并确认校验缺口**

Run: `uv run pytest tests/unit/test_optimizer_engine.py -q -k "validator_rejects_day_ahead or below_minimum or unavailable_minimum"`

Expected: FAIL，现有校验器尚未应用 reserve 和最低功率。

- [ ] **Step 4: 在校验器中独立复算边界**

```python
da_charge_max = spec.max_charge_kw * (1.0 - params.dispatch_reserve_ratio)
da_discharge_max = spec.max_discharge_kw * (1.0 - params.dispatch_reserve_ratio)
charge_limit_kw = min(da_charge_max, snapshot.available_charge_kw[index])
discharge_limit_kw = min(da_discharge_max, snapshot.available_discharge_kw[index])
```

当功率大于数值 tolerance 时才应用最低功率检查；比较下界时使用 `point.charge_kw + tolerance < min_charge_kw`，避免把求解器残差误判为非法。

- [ ] **Step 5: 保留并运行全部原校验测试**

Run: `uv run pytest tests/unit/test_optimizer_engine.py -q`

Expected: PASS，包括原功率平衡、SOC、并网、期末 SOC、需量和 DR 用例。

- [ ] **Step 6: 提交独立校验器变更**

```powershell
git add apps/optimizer/src/energy_optimizer/validator.py tests/unit/test_optimizer_engine.py
git commit -m "[S1-06] 独立校验日前功率裕度与最低调度功率"
```

### Task 5: 核算并输出人民币启动成本

**Files:**
- Modify: `apps/optimizer/src/energy_optimizer/model.py`
- Modify: `apps/optimizer/src/energy_optimizer/benefit.py`
- Modify: `tests/unit/test_optimizer_engine.py`
- Modify: `tests/unit/test_domain_models.py`

**Interfaces:**
- Changes: `calculate_dispatch_benefit(snapshot, plan, *, charge_start_count, discharge_start_count) -> BenefitResult`。
- Consumes: `_extract_storage_start_counts()` 的求解器结果与两类有效启动单价。
- Produces: 可勾稽的分方向启动统计和总启动成本。

- [ ] **Step 1: 写启动成本收益勾稽失败测试**

```python
def test_benefit_deducts_real_start_cost_from_net_benefit() -> None:
    snapshot = make_snapshot(
        charge_start_cost_yuan_per_start=3.0,
        discharge_start_cost_yuan_per_start=5.0,
        storage_switch_cost_yuan_per_transition=0.0,
    )
    result = solve_dispatch(snapshot)
    assert result.benefit.storage_start_cost_yuan == pytest.approx(
        result.benefit.charge_start_count * 3.0
        + result.benefit.discharge_start_count * 5.0
    )
    assert result.benefit.net_benefit_yuan == pytest.approx(
        result.benefit.gross_benefit_yuan
        - result.benefit.degradation_cost_yuan
        - result.benefit.storage_start_cost_yuan
    )
```

增加旧统一字段分别产生充电和放电启动成本的兼容测试，以及构造错误总启动成本/净收益时 `BenefitResult` 拒绝的领域测试。

- [ ] **Step 2: 运行收益测试并确认失败**

Run: `uv run pytest tests/unit/test_optimizer_engine.py tests/unit/test_domain_models.py -q -k "start_cost or benefit_reconciliation"`

Expected: FAIL，收益函数尚未接收启动计数。

- [ ] **Step 3: 实现启动成本核算**

```python
charge_start_cost_yuan = (
    charge_start_count * snapshot.parameters.effective_charge_start_cost_yuan_per_start
)
discharge_start_cost_yuan = (
    discharge_start_count * snapshot.parameters.effective_discharge_start_cost_yuan_per_start
)
storage_start_cost_yuan = charge_start_cost_yuan + discharge_start_cost_yuan
net_benefit_yuan = (
    gross_benefit_yuan - degradation_cost_yuan - storage_start_cost_yuan
)
```

`optimized_cost_yuan` 和 `gross_benefit_yuan` 公式保持不变。更新 `calculation_note`，明确净收益同时扣除吞吐衰减和启停成本。

- [ ] **Step 4: 从 solve_dispatch 传入模型启动计数**

在 `_extract_plan()` 后调用 `_extract_storage_start_counts()`，再把两个计数作为必填关键字参数传给 `calculate_dispatch_benefit()`。更新唯一的独立测试调用点，禁止给计数设置会静默漏算的默认值。

- [ ] **Step 5: 让单点边际收益扣除对应启动成本**

`_extract_plan()` 读取本时段 `charge_start/discharge_start` 的 Binary 值并传给 `_marginal_benefit()`；该时段边际收益减去对应人民币启动成本。原电能、衰减和 DR 计算不变。

- [ ] **Step 6: 运行收益与完整优化器测试**

Run: `uv run pytest tests/unit/test_optimizer_engine.py tests/unit/test_domain_models.py -q`

Expected: PASS，收益各分项严格勾稽。

- [ ] **Step 7: 提交收益核算变更**

```powershell
git add apps/optimizer/src/energy_optimizer/model.py apps/optimizer/src/energy_optimizer/benefit.py tests/unit/test_optimizer_engine.py tests/unit/test_domain_models.py
git commit -m "[S1-06] 将储能启动成本计入净收益"
```

### Task 6: 持久化启动统计并扩展明细 API

**Files:**
- Create: `migrations/versions/0010_storage_start_cost_breakdown.py`
- Modify: `apps/api/src/energy_api/db/models.py`
- Modify: `apps/api/src/energy_api/repositories/optimization_repository.py`
- Modify: `apps/api/src/energy_api/modules/optimization/router.py`
- Modify: `apps/api/src/energy_api/modules/workflow/router.py`
- Modify: `apps/api/src/energy_api/modules/review/router.py`
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`
- Modify: `apps/web/src/api/schema.ts`
- Modify: `apps/web/src/pages/StrategyPage.tsx`
- Modify: `tests/unit/test_database_schema.py`
- Modify: `tests/unit/test_optimization_repository.py`
- Modify: `tests/contract/test_optimization_contract.py`
- Modify: `tests/contract/test_daily_review_contract.py`
- Modify: `tests/contract/test_business_api_contract.py`

**Interfaces:**
- Request fields: `dispatch_reserve_ratio`、`min_charge_kw`、`min_discharge_kw`、`charge_start_cost_yuan_per_start`、`discharge_start_cost_yuan_per_start`。
- Response fields: 两类启动次数、两类启动成本和 `storage_start_cost_yuan`。
- Persistence: `benefit_results` 新增五个非空、默认 0 的列。

- [ ] **Step 1: 写 API 和仓储失败测试**

优化创建契约传入：

```json
{
  "parameter_version": "opt-param-v3",
  "dispatch_reserve_ratio": 0.1,
  "min_charge_kw": 20.0,
  "min_discharge_kw": 25.0,
  "charge_start_cost_yuan_per_start": 3.0,
  "discharge_start_cost_yuan_per_start": 5.0
}
```

断言冻结 Snapshot 精确保留参数；创建、重新读取优化结果、日复盘和收益明细接口均返回五个启动统计字段，且总成本和净收益勾稽。

- [ ] **Step 2: 运行契约与仓储测试并确认失败**

Run: `uv run pytest tests/unit/test_database_schema.py tests/unit/test_optimization_repository.py tests/contract/test_optimization_contract.py tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py -q`

Expected: FAIL，新请求字段、数据库列和响应字段尚不存在。

- [ ] **Step 3: 增加追加式数据库迁移**

迁移以 `0009_dashboard_materialized_snapshots` 为 `down_revision`，向 `benefit_results` 增加：

```python
sa.Column("charge_start_count", sa.Integer(), nullable=False, server_default="0")
sa.Column("discharge_start_count", sa.Integer(), nullable=False, server_default="0")
sa.Column("charge_start_cost_yuan", sa.Float(), nullable=False, server_default="0")
sa.Column("discharge_start_cost_yuan", sa.Float(), nullable=False, server_default="0")
sa.Column("storage_start_cost_yuan", sa.Float(), nullable=False, server_default="0")
```

升级不修改历史收益；降级仅删除这五列。

- [ ] **Step 4: 完成 ORM 与仓储双向映射**

在 `BenefitResultRow`、`_to_benefit()` 和 `create_success()` 中逐字段读写，禁止依赖默认值掩盖映射遗漏。

- [ ] **Step 5: 扩展优化请求和 Snapshot 构造**

在 `CreateOptimizationRunRequest` 增加新参数并传给 `OptimizationParameters`。请求默认 `parameter_version` 更新为 `opt-param-v3`；自动日前 workflow 与策略页创建请求的固定版本同步更新为 v3。旧 `storage_switch_cost_yuan_per_transition` 字段继续接受。

- [ ] **Step 6: 扩展详细收益响应**

更新 optimization、review、dashboard 中已有的详细 Benefit response model 和转换函数。workflow 顶层仍只返回 `net_benefit_yuan`，不扩张工作流摘要职责。

- [ ] **Step 7: 同步 TypeScript OpenAPI 类型**

在 `apps/web/src/api/schema.ts` 增加请求可选字段和收益响应必填字段；不添加策略页表单和前端收益计算。

- [ ] **Step 8: 运行迁移、仓储与契约测试**

Run: `uv run alembic upgrade head`

Run: `uv run pytest tests/unit/test_database_schema.py tests/unit/test_optimization_repository.py tests/contract/test_optimization_contract.py tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py -q`

Expected: migration 到 `0010_storage_start_cost_breakdown`，所有测试 PASS。

- [ ] **Step 9: 提交持久化和 API 变更**

```powershell
git add migrations/versions/0010_storage_start_cost_breakdown.py apps/api/src/energy_api/db/models.py apps/api/src/energy_api/repositories/optimization_repository.py apps/api/src/energy_api/modules/optimization/router.py apps/api/src/energy_api/modules/review/router.py apps/api/src/energy_api/modules/dashboard/router.py apps/api/src/energy_api/modules/workflow/router.py apps/web/src/api/schema.ts apps/web/src/pages/StrategyPage.tsx tests/unit/test_database_schema.py tests/unit/test_optimization_repository.py tests/contract/test_optimization_contract.py tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py
git commit -m "[S1-06] 持久化并输出储能启动成本"
```

### Task 7: 兼容性、回归和交付验证

**Files:**
- Modify: `tests/unit/test_optimizer_engine.py`
- Modify: `tests/contract/test_day_ahead_workflow_contract.py`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Interfaces:**
- Verifies: 零新增参数时经济调度能力不退化。
- Verifies: 现有需量、DR、功率平衡、SOC、购售电和期末 SOC 逻辑不变。

- [ ] **Step 1: 增加零参数兼容性测试**

用当前黄金场景显式设置：

```python
dispatch_reserve_ratio=0.0
min_charge_kw=0.0
min_discharge_kw=0.0
storage_switch_cost_yuan_per_transition=0.0
charge_start_cost_yuan_per_start=0.0
discharge_start_cost_yuan_per_start=0.0
```

断言第 0 点充电 100 kW、第 1 点放电 90.25 kW、期末 SOC 50%，并断言 gross/net benefit 与原零切换成本黄金值一致。二进制状态和零成本启动次数不作为兼容性断言对象。

- [ ] **Step 2: 运行算法必测场景**

Run: `uv run pytest tests/unit/test_optimizer_engine.py -q`

Expected: PASS，包含平电价、峰谷套利、SOC 上下限、零功率、衰减成本、光伏富余、并网限制、需量、DR、reserve、最低功率、状态转换和非法计划校验。

- [ ] **Step 3: 运行相关后端回归**

Run: `uv run pytest tests/unit/test_domain_models.py tests/unit/test_optimization_parameters.py tests/unit/test_optimization_repository.py tests/contract/test_optimization_contract.py tests/contract/test_day_ahead_workflow_contract.py tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py -q`

Expected: PASS。

- [ ] **Step 4: 检查 96 点求解性能和可复现性**

保留现有 10 秒性能断言；对同一 `opt-param-v3` Snapshot 连续求解两次，逐点比较 charge、discharge、SOC、grid import/export、启动统计和收益，使用现有数值容差。

- [ ] **Step 5: 运行静态检查和前端类型构建**

Run: `uv run ruff check packages/domain-models/src/energy_domain/optimization.py packages/domain-models/src/energy_domain/benefit.py apps/optimizer/src/energy_optimizer/model.py apps/optimizer/src/energy_optimizer/benefit.py apps/optimizer/src/energy_optimizer/validator.py apps/api/src/energy_api/modules/optimization/router.py apps/api/src/energy_api/modules/review/router.py apps/api/src/energy_api/modules/dashboard/router.py apps/api/src/energy_api/repositories/optimization_repository.py tests/unit/test_optimizer_engine.py tests/unit/test_domain_models.py tests/unit/test_optimization_parameters.py tests/unit/test_optimization_repository.py tests/contract/test_optimization_contract.py tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py`

Run: `uv run mypy packages apps`

Run: `npm --prefix apps/web run build`

Expected: 全部 PASS。

- [ ] **Step 6: 登记维护记录**

在 `docs/07-MAINTENANCE_LOG.md` 记录参数语义、v3 版本、旧字段回退规则、收益勾稽变化、历史数据不重算，以及实际执行过的验证命令与结果。

- [ ] **Step 7: 最终差异审查**

Run: `git diff --check`

Run: `git status --short`

确认没有反转专用成本、最小持续时间、SOC 降额、分段效率、ramp、日内滚动优化或其他范围外变更。

- [ ] **Step 8: 提交回归与文档**

```powershell
git add tests/unit/test_optimizer_engine.py tests/contract/test_day_ahead_workflow_contract.py docs/07-MAINTENANCE_LOG.md
git commit -m "[S1-06] 完成日前三态模型回归验证"
```

---

## 验收矩阵

| 需求 | 主要测试 |
|---|---|
| reserve 正确降低日前额定功率 | 额定 100、reserve 0.2 时有效上限 80 |
| available 比 reserve 后额定值更紧 | 有效额定 80、available 50 时上限 50 |
| idle → charge | `charge_start=1` |
| idle → discharge | `discharge_start=1` |
| charge → idle | 两类 start 均为 0 |
| discharge → idle | 两类 start 均为 0 |
| charge → discharge | 仅 `discharge_start=1` |
| discharge → charge | 仅 `charge_start=1` |
| t=0 前态 idle | 初始 charge/discharge 分别计一次启动 |
| available 低于最低调度功率 | 无硬动作要求时自动 idle |
| 最低功率与硬约束冲突 | 返回 `INFEASIBLE` 和冲突诊断 |
| validator 识别 reserve 越界 | 抛出日前功率上限错误 |
| validator 识别同时充放 | 抛出充放互斥错误 |
| validator 识别低于最小功率 | 分别抛出充电/放电最低功率错误 |
| 真实启动成本进入净收益 | `net=gross-degradation-start_cost` |
| 旧统一成本兼容 | 未提供分方向成本时两方向均回退旧字段 |
| 零参数兼容 | 功率、SOC、成本和净收益与原黄金解一致 |
| 主体逻辑无回归 | 功率平衡、SOC、购售电、并网、需量、DR、期末 SOC 全通过 |
