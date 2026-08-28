# Executio# Execution Controller 2.0：基于日前计划基线的目标跟踪实施计划

> **面向 Agent 开发者：** 必须使用 `superpowers:subagent-driven-development`（推荐）或 `superpowers:executing-plans`，按任务逐项执行本计划。所有步骤使用复选框（`- [ ]`）跟踪进度。

**目标：** 将 1.5 阶段的执行重放逻辑从“实际负荷/PV + 计划并网目标 → 反推储能功率”，升级为 2.0 阶段的确定性执行控制器：以已发布的日前储能调度计划作为默认执行基线，在安全约束、核心业务目标和终端目标需要时修正该基线，直接生成平台当前阶段唯一权威的“执行功率 `executed_kw`”，并由该执行功率按储能物理模型递推得到“执行 SOC `executed_soc_percent`”。

**架构：** MILP 继续作为不可变的日前规划器，发布 96 点储能/并网/SOC 调度计划。新增纯计算的 `execution_controller`，每个时段先从 `P_plan` 出发，再结合当前实际负荷、PV、执行 SOC、设备可用状态以及显式的执行策略，按照 **硬安全约束 → 核心业务目标 → 终端目标 → 日前计划跟踪 → 可选计划并网功率跟踪** 的优先级，输出平台执行层的最终储能功率 `P_execution`、下一时段执行 SOC、执行模式与原因码。历史/当日的 execution replay 只作为该控制器的编排层，不重新求解 MILP、不创建新的调度计划，也不执行滚动优化/MPC。当前 2.0 不引入真实 PCS 功率层。

**技术栈：** Python 3.13、FastAPI、SQLAlchemy、Pydantic 领域模型、现有 `TelemetryRepository`、`OptimizationRepository`、`ExecutionRepository`、`energy_core.timegrid`、pytest、Ruff。

## 1.5 → 2.0 语义变化

### 需要移除的 Stage 1.5 行为

```text
actual_load + actual_pv + planned_grid_target
                    ↓
        反推 storage power
                    ↓
             SOC/功率裁剪
                    ↓
                actual_kw
```

该逻辑会把“日前计划并网功率曲线”默认视为执行目标，即使这个曲线只是前一天经济最优解下的副产物。

### Stage 2.0 需要实现的行为

```text
已发布日前储能计划 P_plan / SOC_plan
                    ↓
              作为执行基线
                    ↓
       实际负荷 / PV / 当前执行SOC / 可用能力
                    ↓
        执行策略 + 优先级解析器
                    ↓
      硬安全 / 核心目标 / 终端保护
                    ↓
        P_execution（执行功率）
                    ↓
       SOC 物理递推 / 并网功率计算
                    ↓
   SOC_execution / Grid_execution
```

核心规则：

> **除非更高优先级的执行目标要求偏离，否则跟随日前储能计划。不能仅因为实际负荷/PV偏离预测，就自动调整储能去追踪计划并网功率。**

当前阶段只保留 **Plan → Execution** 两层。`P_execution` 是执行控制器最终确定、平台页面展示的“执行功率”；不再人为构造一个与其近似相等的 `P_actual`。未来真正接入 PCS/BMS 后，再扩展为 `P_plan → P_command → P_actual` 三层。

## 优先级模型

控制器必须使用以下顺序：

```text
1. 硬安全 / 物理可行性
   SOC 硬上下限
   充放电功率上限
   实际设备可用能力

2. 核心业务目标
   例如：并网购电上限 / 需量削峰目标
   例如：备用 SOC 保护

3. 终端目标
   在不与 1–2 冲突时，保持日末 SOC 目标仍然可达

4. 日前储能计划跟踪
   尽量使 P_execution 靠近 P_plan

5. 可选次级目标
   只有执行策略显式启用时，才跟踪日前计划并网功率
```

因此在 2.0 中，`P_grid_plan` **不再是所有策略统一的高优先级目标**。

## 功率与能量符号约定

- 储能功率 `> 0`：放电。
- 储能功率 `< 0`：充电。
- 电网进口/出口继续分别使用两个非负值表示。
- 净并网功率：

```text
P_grid_net = P_load_actual - P_pv_actual - P_storage
```

- `P_grid_net > 0` 表示购电。
- `P_grid_net < 0` 表示上网。

## Plan / Execution 两层语义

当前 2.0 后端必须明确区分：

```text
planned_kw
    已发布 MILP 日前储能功率计划。发布后不可被执行层修改。

planned_soc_percent
    MILP 计划中的 SOC 轨迹。

executed_kw
    执行控制器以 planned_kw 为基线，根据实际负荷/PV、当前执行SOC、
    设备能力、安全约束、核心业务目标和终端目标修正后得到的最终执行功率。

executed_soc_percent
    不是直接下发的指令，而是由 executed_kw、上一时段执行SOC、
    充放电效率和时间步长按储能物理方程递推得到的执行状态。
```

因此页面统一展示：

```text
计划功率 / 执行功率
计划SOC  / 执行SOC
```

当前 2.0 **不要求、不模拟、不持久化真实 PCS 功率 `P_actual`**。没有真实 PCS/BMS 时，人为给 `executed_kw` 添加随机跟踪误差没有业务价值，反而会混淆“执行控制器结果”和“真实设备遥测”。

未来接入真实设备后，可在不改变本阶段 Plan / Execution 语义的前提下扩展：

```text
P_plan → P_command → P_actual
```

其中当前的 `executed_kw` 可迁移为 `commanded_kw`，真实 PCS 遥测再成为 `actual_kw`。该扩展不属于 2.0 实施范围。

> **命名迁移要求：** 如果现有 2.0 草案或代码已经创建 `command_kw`，当前版本直接将其语义统一为 `executed_kw`；不要同时保留两个数值完全相同的字段。页面和 API 统一使用“执行功率 / 执行SOC”。

## 执行模式

每个已处理时段必须暴露以下三种模式之一：

```text
NORMAL
    P_execution 跟随 P_plan；当前不需要更高优先级修正。

RECOVERY
    为保持更高优先级的业务/终端目标，P_execution 主动偏离 P_plan，
    且当前激活的目标仍然可达。

DEGRADED
    在当前 SOC / 功率 / 可用能力约束下，至少一个业务或终端目标不可达；
    控制器返回最优可行指令，并记录无法完全达成目标的原因。
```

为兼容现有 API，可保留粗粒度 `status`：

```text
ON_TRACK  -> 当前 execution 结果满足已激活的执行目标。
DEVIATED  -> 一个或多个激活目标无法完全满足。
```

`execution_mode` 用于承载更丰富的 `NORMAL / RECOVERY / DEGRADED` 状态。

## 2.0 范围约束

- 单园区、单并网点、单总负荷、单 PV、单储能。
- 一天仍为 96 点、15 分钟粒度。
- MILP 计划发布后不可变。
- 执行层不得调用 MILP。
- 执行层不得创建替代调度计划。
- 2.0 不实现滚动优化/MPC。
- 不伪造未来执行结果。
- 预测数据不得写入实际遥测表；未来尚未发生的 `executed_kw / executed_soc_percent` 必须为空。
- 前端不得重新计算权威的执行功率、执行SOC、并网功率、目标偏差或收益。
- 充电桩、V2G、需求响应调度、多储能协同和 PCS 指令直连仍不在范围内。
- 2.0 中的终端处理是**可达性保护**，不是对当天剩余时段重新做经济优化。

## 策略到执行策略（ExecutionPolicy）的语义

控制器本身不得硬编码 UI 上的策略名称，而应消费显式的 `ExecutionPolicy`。

推荐的 Stage 2.0 映射：

| 业务策略含义 | 核心执行行为 |
|---|---|
| 经济 / 分时电价 | 跟随 `P_plan`；实际负荷/PV偏差由电网吸收，除非安全/终端保护要求修正 |
| 需量 / 削峰控制 | 跟随 `P_plan`，但当需要满足 `grid_import_cap_kw` 时增加放电或减少充电 |
| 应急保供 | 保护 `reserve_soc_percent`；不得为了跟计划或跟并网曲线而牺牲备用能量 |
| 综合智能优化 | 同时考虑显式并网功率上限 + 备用规则；在更高优先级允许时保持终端目标可达 |
| 自定义计划 | 默认跟随已发布计划；只有显式配置的执行约束可以覆盖计划 |

如果当前领域模型尚未持久化这些执行策略字段，应将它们加入现有优化快照/领域对象中，即与 `StorageSpec`、`initial_soc_percent`、可用充放电功率同一对象。**不能**通过 `max(planned_grid_import)` 推断硬并网功率上限，因为计划曲线本身不能证明存在合同或运行限制。

---

## 文件结构

- 新建：`apps/api/src/energy_api/services/execution_controller.py`
  - 纯单时段执行控制器。
  - 负责 `ExecutionPolicy`、物理可行功率区间、核心目标修正、终端可达性保护、执行模式和原因码。
- 修改：`apps/api/src/energy_api/services/execution_replay.py`
  - 变为围绕 `execution_controller` 的日级/前缀 replay 编排器。
  - 不再根据 planned grid 直接反推储能功率。
- 修改：`apps/api/src/energy_api/repositories/execution_repository.py`
  - 持久化/读取 `planned_kw`、`executed_kw`、计划/执行SOC、Grid、执行模式/状态、偏差和原因。
- 修改：`apps/api/src/energy_api/modules/workflow/router.py`
  - 加载计划、snapshot/policy、实际遥测，并调用 replay/controller。
  - 不得把未来预测写成 actual。
- 修改：`apps/api/src/energy_api/modules/dashboard/router.py`
  - 策略日视图区分历史/今日/未来，并优先从 execution record 读取 actual。
- 修改：`apps/api/src/energy_api/modules/review/router.py`
  - 在复盘接口返回 plan/execution 对比以及原因信息。
- 测试：`tests/unit/test_execution_controller.py`
  - 验证优先级、业务目标、终端可达性、降级运行。
- 修改：`tests/unit/test_execution_replay.py`
  - 验证 replay/前缀编排语义。
- 修改：`tests/unit/test_execution_repository.py`
  - 验证新的持久化语义。
- 修改：`tests/contract/test_day_ahead_workflow_contract.py`
  - 工作流集成测试。
- 修改：`tests/contract/test_daily_review_contract.py`
  - 日复盘契约。
- 修改：`tests/contract/test_business_api_contract.py`
  - 历史/今日/未来策略页契约。
- 修改：`docs/03-DOMAIN_AND_API_CONTRACTS.md`
  - 记录 2.0 执行语义。
- 修改：`docs/07-MAINTENANCE_LOG.md`
  - 登记 1.5 → 2.0 架构升级。

**数据库模式说明：** 1.5 计划中提到了 `ExecutionRepository`，但没有明确 `execution_points` 背后的 ORM 模型/迁移文件。若增加 `executed_kw`、`execution_mode`、偏差字段或原因存储需要变更数据库，应修改 `execution_repository.py` 当前使用的既有执行点模型/表；**不得新建一套平行 execution 表**。

---

### Task 1：定义 2.0 控制器领域模型，并证明“计划储能功率为基线”

**文件：**
- 新建：`apps/api/src/energy_api/services/execution_controller.py`
- 新建：`tests/unit/test_execution_controller.py`

**接口：**
- 输入：
  - `DispatchPoint`
  - `StorageSpec`
  - `ExecutionPolicy`
  - 当前实际负荷/PV/SOC能量
  - 当前可用充放电功率
  - 剩余时段可用充放电功率数组
- 输出：
  - `ExecutionControlPoint`
  - `control_interval(*, planned_storage_kw: float, planned_grid_net_kw: float, planned_soc_percent: float, actual_load_kw: float, actual_pv_kw: float, energy_kwh: float, storage_spec: StorageSpec, available_charge_kw: float, available_discharge_kw: float, remaining_available_charge_kw: list[float], remaining_available_discharge_kw: list[float], policy: ExecutionPolicy) -> ExecutionControlPoint`

- [ ] **Step 1：先写失败测试，明确“计划储能为基线”语义**

第一个测试必须显式证明与 1.5 的差异：当没有核心业务目标被触发时，实际负荷/PV偏差本身**不能**让储能自动反推去追踪计划 Grid。

```python
from __future__ import annotations

import pytest

from energy_api.services.execution_controller import ExecutionPolicy, control_interval
from energy_domain import StorageSpec


def _storage_spec() -> StorageSpec:
    return StorageSpec(
        asset_id="asset_storage_001",
        capacity_kwh=4000.0,
        soc_min_percent=10.0,
        soc_max_percent=90.0,
        eta_charge=0.95,
        eta_discharge=0.95,
        max_charge_kw=2000.0,
        max_discharge_kw=2000.0,
        degradation_cost_per_kwh=0.015,
    )


def test_controller_uses_planned_storage_as_baseline_not_planned_grid() -> None:
    result = control_interval(
        planned_storage_kw=500.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=60.0,
        actual_load_kw=2200.0,
        actual_pv_kw=200.0,
        energy_kwh=2400.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 40,
        remaining_available_discharge_kw=[2000.0] * 40,
        policy=ExecutionPolicy(
            terminal_soc_target_percent=50.0,
            track_planned_grid=False,
        ),
    )

    assert result.planned_kw == pytest.approx(500.0)
    assert result.executed_kw == pytest.approx(500.0)
    assert result.actual_grid_import_kw == pytest.approx(1500.0)
    assert result.execution_mode == "NORMAL"
    assert "PLAN_FOLLOWED" in result.reason_codes
```

解释：

```text
actual load 2200 - actual PV 200 - planned storage discharge 500
= actual grid import 1500 kW
```

即使日前计划 Grid 目标是 1000 kW，只要当前执行策略没有明确要求追踪 Grid，控制器就不会把储能提高到 1000 kW 放电。

- [ ] **Step 2：运行测试并确认失败**

```bash
uv run pytest tests/unit/test_execution_controller.py::test_controller_uses_planned_storage_as_baseline_not_planned_grid -q
```

预期：由于 `execution_controller.py` 尚不存在，出现导入/函数不存在错误。

- [ ] **Step 3：增加控制器数据类和最小基线实现**

新建 `apps/api/src/energy_api/services/execution_controller.py`：

```python
from __future__ import annotations

from dataclasses import dataclass, field

from energy_core.timegrid import DELTA_T_HOURS
from energy_domain import StorageSpec


@dataclass(frozen=True)
class ExecutionPolicy:
    grid_import_cap_kw: float | None = None
    reserve_soc_percent: float | None = None
    terminal_soc_target_percent: float | None = None
    track_planned_grid: bool = False
    planned_grid_deadband_kw: float = 0.0


@dataclass(frozen=True)
class ExecutionControlPoint:
    planned_kw: float
    executed_kw: float
    next_energy_kwh: float
    executed_soc_percent: float
    actual_grid_import_kw: float
    actual_grid_export_kw: float
    plan_storage_deviation_kw: float
    plan_grid_deviation_kw: float
    business_target_deviation_kw: float | None
    execution_mode: str
    status: str
    reason_codes: list[str] = field(default_factory=list)
```

增加 Interfaces 中定义的精确 `control_interval` 签名。第一版最小实现只返回 `planned_storage_kw`，后续 Task 再逐步增加修正和边界。

- [ ] **Step 4：运行基线测试**

```bash
uv run pytest tests/unit/test_execution_controller.py::test_controller_uses_planned_storage_as_baseline_not_planned_grid -q
```

预期：PASS。

- [ ] **Step 5：提交**

```bash
git add apps/api/src/energy_api/services/execution_controller.py tests/unit/test_execution_controller.py
git commit -m "feat: add plan-baseline execution controller"
```

---

### Task 2：实现硬物理可行功率区间

**文件：**
- 修改：`apps/api/src/energy_api/services/execution_controller.py`
- 修改：`tests/unit/test_execution_controller.py`

**接口：**
- 输出：
  - `_physical_power_interval(*, energy_kwh: float, storage_spec: StorageSpec, available_charge_kw: float, available_discharge_kw: float) -> tuple[float, float, list[str]]`
  - 区间格式：`(min_kw, max_kw)`，负值为充电，正值为放电。

物理可行区间必须同时考虑：

```text
储能额定最大充/放电功率
当前实际可用充/放电功率
SOC 硬上下限
15 分钟能量物理关系
```

放电侧：

```text
P_discharge_by_soc
= (E_current - E_min) * eta_discharge / delta_t
```

充电侧：

```text
P_charge_by_soc
= (E_max - E_current) / eta_charge / delta_t
```

- [ ] **Step 1：增加硬限制失败测试**

```python
def test_controller_clips_planned_discharge_at_actual_available_power() -> None:
    result = control_interval(
        planned_storage_kw=1500.0,
        planned_grid_net_kw=0.0,
        planned_soc_percent=50.0,
        actual_load_kw=2000.0,
        actual_pv_kw=0.0,
        energy_kwh=2000.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=700.0,
        remaining_available_charge_kw=[2000.0] * 20,
        remaining_available_discharge_kw=[2000.0] * 20,
        policy=ExecutionPolicy(),
    )

    assert result.executed_kw == pytest.approx(700.0)
    assert result.execution_mode == "RECOVERY"
    assert "DISCHARGE_AVAILABILITY_LIMIT" in result.reason_codes


def test_controller_stops_discharge_at_soc_hard_lower_bound() -> None:
    spec = _storage_spec()
    result = control_interval(
        planned_storage_kw=500.0,
        planned_grid_net_kw=0.0,
        planned_soc_percent=10.0,
        actual_load_kw=1000.0,
        actual_pv_kw=0.0,
        energy_kwh=spec.energy_at(10.0),
        storage_spec=spec,
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 20,
        remaining_available_discharge_kw=[2000.0] * 20,
        policy=ExecutionPolicy(),
    )

    assert result.executed_kw == pytest.approx(0.0)
    assert "SOC_LOWER_BOUND" in result.reason_codes
```

- [ ] **Step 2：运行测试并确认失败**

```bash
uv run pytest tests/unit/test_execution_controller.py -q
```

预期：新增限制测试失败。

- [ ] **Step 3：实现 `_physical_power_interval`**

```python
def _physical_power_interval(
    *,
    energy_kwh: float,
    storage_spec: StorageSpec,
    available_charge_kw: float,
    available_discharge_kw: float,
) -> tuple[float, float, list[str]]:
    min_energy_kwh = storage_spec.energy_at(storage_spec.soc_min_percent)
    max_energy_kwh = storage_spec.energy_at(storage_spec.soc_max_percent)

    max_discharge_by_soc_kw = max(
        (energy_kwh - min_energy_kwh)
        * storage_spec.eta_discharge
        / DELTA_T_HOURS,
        0.0,
    )
    max_charge_by_soc_kw = max(
        (max_energy_kwh - energy_kwh)
        / storage_spec.eta_charge
        / DELTA_T_HOURS,
        0.0,
    )

    max_discharge_kw = min(
        storage_spec.max_discharge_kw,
        max(available_discharge_kw, 0.0),
        max_discharge_by_soc_kw,
    )
    max_charge_kw = min(
        storage_spec.max_charge_kw,
        max(available_charge_kw, 0.0),
        max_charge_by_soc_kw,
    )

    reasons: list[str] = []
    if max_discharge_by_soc_kw <= 1e-9:
        reasons.append("SOC_LOWER_BOUND")
    if max_charge_by_soc_kw <= 1e-9:
        reasons.append("SOC_UPPER_BOUND")

    return -max_charge_kw, max_discharge_kw, reasons
```

增加确定性裁剪函数：

```python
def _clip(value: float, lower: float, upper: float) -> float:
    return min(max(value, lower), upper)
```

原因码应尽可能区分“额定功率限制 / 当前可用能力限制 / SOC限制”，不要只返回泛化的 `CHARGE_LIMIT` / `DISCHARGE_LIMIT`。

- [ ] **Step 4：运行控制器测试**

```bash
uv run pytest tests/unit/test_execution_controller.py -q
```

预期：PASS。

- [ ] **Step 5：提交**

```bash
git add apps/api/src/energy_api/services/execution_controller.py tests/unit/test_execution_controller.py
git commit -m "feat: enforce execution physical limits"
```

---

### Task 3：实现核心业务目标修正

**文件：**
- 修改：`apps/api/src/energy_api/services/execution_controller.py`
- 修改：`tests/unit/test_execution_controller.py`

**接口：**
- 输入：`ExecutionPolicy.grid_import_cap_kw`、`reserve_soc_percent`
- 输出：业务修正原因码、`business_target_deviation_kw`

算法必须从 `P_plan` 出发，只有核心业务目标要求时才允许修改它。

#### 并网购电上限规则

先计算按基线执行时的并网结果：

```text
P_grid_if_baseline
= P_load_actual - P_pv_actual - P_baseline
```

如果：

```text
P_grid_if_baseline <= grid_import_cap_kw
```

保持基线指令。

如果：

```text
P_grid_if_baseline > grid_import_cap_kw
```

计算满足上限所需的最小储能放电：

```text
P_storage_required
= P_load_actual - P_pv_actual - grid_import_cap_kw
```

并至少请求这么多放电，但必须受更高优先级的备用SOC/SOC/设备可行区间约束。

#### 备用 SOC 规则

`reserve_soc_percent` 不是电池硬 SOC 下限，而是执行策略中的备用目标。若候选放电会使本时段结束后的 SOC 低于备用值，应在考虑 Grid 计划跟踪或经济目标之前先减少或取消放电。

- [ ] **Step 1：增加“无目标不修正”和“Grid Cap 修正”失败测试**

```python
def test_load_pv_error_alone_does_not_change_economic_plan() -> None:
    result = control_interval(
        planned_storage_kw=0.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=50.0,
        actual_load_kw=1500.0,
        actual_pv_kw=200.0,
        energy_kwh=2000.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 20,
        remaining_available_discharge_kw=[2000.0] * 20,
        policy=ExecutionPolicy(track_planned_grid=False),
    )

    assert result.executed_kw == pytest.approx(0.0)
    assert result.actual_grid_import_kw == pytest.approx(1300.0)
    assert result.execution_mode == "NORMAL"


def test_grid_import_cap_increases_discharge_only_when_cap_is_violated() -> None:
    result = control_interval(
        planned_storage_kw=0.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=50.0,
        actual_load_kw=1500.0,
        actual_pv_kw=200.0,
        energy_kwh=2000.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 20,
        remaining_available_discharge_kw=[2000.0] * 20,
        policy=ExecutionPolicy(grid_import_cap_kw=1000.0),
    )

    assert result.executed_kw == pytest.approx(300.0)
    assert result.actual_grid_import_kw == pytest.approx(1000.0)
    assert result.execution_mode == "RECOVERY"
    assert "GRID_IMPORT_CAP_CORRECTION" in result.reason_codes
```

- [ ] **Step 2：增加备用SOC优先级失败测试**

```python
def test_reserve_soc_wins_over_grid_cap_when_both_cannot_be_met() -> None:
    spec = _storage_spec()
    reserve_energy = spec.energy_at(30.0)

    result = control_interval(
        planned_storage_kw=0.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=30.0,
        actual_load_kw=4000.0,
        actual_pv_kw=0.0,
        energy_kwh=reserve_energy,
        storage_spec=spec,
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 20,
        remaining_available_discharge_kw=[2000.0] * 20,
        policy=ExecutionPolicy(
            grid_import_cap_kw=1000.0,
            reserve_soc_percent=30.0,
        ),
    )

    assert result.executed_kw == pytest.approx(0.0)
    assert result.actual_grid_import_kw == pytest.approx(4000.0)
    assert result.execution_mode == "DEGRADED"
    assert "RESERVE_SOC_PROTECTED" in result.reason_codes
    assert "CORE_TARGET_UNREACHABLE" in result.reason_codes
```

该测试明确 Stage 2.0 的核心目标内部优先级：

```text
备用能量保护 > 并网购电上限
```

当两者物理上无法同时满足时，以备用能量保护优先。

- [ ] **Step 3：运行测试并确认失败**

```bash
uv run pytest tests/unit/test_execution_controller.py -q
```

- [ ] **Step 4：实现核心目标解析器**

增加显式结果对象，避免通过隐藏状态修改：

```python
@dataclass(frozen=True)
class CoreTargetResult:
    requested_kw: float
    min_required_kw: float | None
    target_deviation_kw: float | None
    feasible: bool
    reason_codes: list[str]
```

Grid Cap 解析器应：

1. 从已经满足安全约束的基线开始。
2. 判断是否违反并网功率上限。
3. 只有必要时才增加放电。
4. 备用 SOC 优先于 Grid Cap。
5. 若仍无法满足 Grid Cap，返回最接近目标的可行指令，并标记 `CORE_TARGET_UNREACHABLE`。

- [ ] **Step 5：运行控制器测试**

```bash
uv run pytest tests/unit/test_execution_controller.py -q
```

预期：PASS。

- [ ] **Step 6：提交**

```bash
git add apps/api/src/energy_api/services/execution_controller.py tests/unit/test_execution_controller.py
git commit -m "feat: add priority business target corrections"
```

---

### Task 4：增加终端 SOC 可达性保护，但不引入滚动优化

**文件：**
- 修改：`apps/api/src/energy_api/services/execution_controller.py`
- 修改：`tests/unit/test_execution_controller.py`

**接口：**
- 输入：
  - `terminal_soc_target_percent`
  - 当前能量
  - 剩余时段可用充放电功率数组
- 输出：
  - 终端可达的当前功率区间
  - `TERMINAL_SOC_GUARD`
  - `TERMINAL_TARGET_UNREACHABLE`

该任务不得对未来价格进行优化，也不得重新生成剩余计划。

它只负责：

> **如果当前某个低优先级动作会使日末 SOC 在数学上变得不可达，并且避免这个动作不会违反硬安全或更高优先级核心业务目标，则禁止该动作。**

#### 可达性计算

对于当前候选功率，先计算本时段结束后的能量 `E_after`。

剩余时段最大可补充能量：

```text
C_remaining
= Σ(available_charge_kw[j] * delta_t * eta_charge)
```

剩余时段最大可释放能量：

```text
D_remaining
= Σ(available_discharge_kw[j] * delta_t / eta_discharge)
```

终端目标 `E_terminal` 可达的条件：

```text
E_after >= E_terminal - C_remaining
and
E_after <= E_terminal + D_remaining
```

并与储能硬能量上下限取交集。

由于储能功率与时段后能量是单调映射，可将允许的 `E_after` 区间反算成当前允许功率区间。

- [ ] **Step 1：增加终端保护失败测试**

```python
def test_terminal_guard_reduces_optional_discharge_that_would_make_target_unreachable() -> None:
    spec = _storage_spec()
    result = control_interval(
        planned_storage_kw=1000.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=40.0,
        actual_load_kw=2000.0,
        actual_pv_kw=0.0,
        energy_kwh=spec.energy_at(40.0),
        storage_spec=spec,
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[100.0] * 4,
        remaining_available_discharge_kw=[2000.0] * 4,
        policy=ExecutionPolicy(
            terminal_soc_target_percent=40.0,
            track_planned_grid=False,
        ),
    )

    assert result.executed_kw < 1000.0
    assert result.execution_mode == "RECOVERY"
    assert "TERMINAL_SOC_GUARD" in result.reason_codes
```

- [ ] **Step 2：增加“核心目标优先于终端目标”失败测试**

```python
def test_grid_cap_wins_when_terminal_and_core_target_conflict() -> None:
    spec = _storage_spec()
    result = control_interval(
        planned_storage_kw=0.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=40.0,
        actual_load_kw=3000.0,
        actual_pv_kw=0.0,
        energy_kwh=spec.energy_at(40.0),
        storage_spec=spec,
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[0.0] * 4,
        remaining_available_discharge_kw=[2000.0] * 4,
        policy=ExecutionPolicy(
            grid_import_cap_kw=2000.0,
            terminal_soc_target_percent=40.0,
        ),
    )

    assert result.executed_kw == pytest.approx(1000.0)
    assert result.actual_grid_import_kw == pytest.approx(2000.0)
    assert "GRID_IMPORT_CAP_CORRECTION" in result.reason_codes
    assert "TERMINAL_TARGET_UNREACHABLE" in result.reason_codes
```

该测试固定优先级：显式配置的高优先级 Grid Cap 高于终端 SOC。

- [ ] **Step 3：实现能量/功率转换辅助函数**

```python
def _energy_after_power(
    *,
    energy_kwh: float,
    power_kw: float,
    storage_spec: StorageSpec,
) -> float:
    if power_kw >= 0:
        return energy_kwh - power_kw * DELTA_T_HOURS / storage_spec.eta_discharge
    return energy_kwh + (-power_kw) * DELTA_T_HOURS * storage_spec.eta_charge


def _power_for_target_energy_after(
    *,
    energy_kwh: float,
    target_energy_after_kwh: float,
    storage_spec: StorageSpec,
) -> float:
    delta = target_energy_after_kwh - energy_kwh
    if delta >= 0:
        return -(delta / storage_spec.eta_charge / DELTA_T_HOURS)
    return (-delta) * storage_spec.eta_discharge / DELTA_T_HOURS
```

- [ ] **Step 4：实现终端可达功率区间函数**

```python
def _terminal_reachable_power_interval(
    *,
    energy_kwh: float,
    storage_spec: StorageSpec,
    terminal_soc_target_percent: float,
    remaining_available_charge_kw: list[float],
    remaining_available_discharge_kw: list[float],
) -> tuple[float, float, bool]:
    terminal_energy_kwh = storage_spec.energy_at(terminal_soc_target_percent)

    remaining_charge_energy_kwh = sum(
        max(value, 0.0) * DELTA_T_HOURS * storage_spec.eta_charge
        for value in remaining_available_charge_kw
    )
    remaining_discharge_energy_kwh = sum(
        max(value, 0.0) * DELTA_T_HOURS / storage_spec.eta_discharge
        for value in remaining_available_discharge_kw
    )

    required_energy_after_min = terminal_energy_kwh - remaining_charge_energy_kwh
    required_energy_after_max = terminal_energy_kwh + remaining_discharge_energy_kwh

    lower_power_kw = _power_for_target_energy_after(
        energy_kwh=energy_kwh,
        target_energy_after_kwh=required_energy_after_max,
        storage_spec=storage_spec,
    )
    upper_power_kw = _power_for_target_energy_after(
        energy_kwh=energy_kwh,
        target_energy_after_kwh=required_energy_after_min,
        storage_spec=storage_spec,
    )

    return lower_power_kw, upper_power_kw, lower_power_kw <= upper_power_kw
```

只有在不会破坏已满足的更高优先级核心业务目标时，才将该区间与物理可行区间取交集。

- [ ] **Step 5：运行控制器测试**

```bash
uv run pytest tests/unit/test_execution_controller.py -q
```

预期：PASS。

- [ ] **Step 6：提交**

```bash
git add apps/api/src/energy_api/services/execution_controller.py tests/unit/test_execution_controller.py
git commit -m "feat: add terminal soc reachability guard"
```

---

### Task 5：将计划并网功率跟踪改为“显式启用的次级目标”

**文件：**
- 修改：`apps/api/src/energy_api/services/execution_controller.py`
- 修改：`tests/unit/test_execution_controller.py`

**接口：**
- 输入：
  - `ExecutionPolicy.track_planned_grid`
  - `planned_grid_deadband_kw`
  - `planned_grid_net_kw`
- 输出：
  - `PLAN_GRID_TRACKING`

该功能只用于明确需要跟踪 Grid 曲线的策略/配置，不能作为所有策略的统一默认行为。

- [ ] **Step 1：增加显式启用失败测试**

```python
def test_planned_grid_tracking_is_opt_in_secondary_behavior() -> None:
    result = control_interval(
        planned_storage_kw=0.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=50.0,
        actual_load_kw=1500.0,
        actual_pv_kw=200.0,
        energy_kwh=2000.0,
        storage_spec=_storage_spec(),
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 20,
        remaining_available_discharge_kw=[2000.0] * 20,
        policy=ExecutionPolicy(
            track_planned_grid=True,
            planned_grid_deadband_kw=0.0,
        ),
    )

    assert result.executed_kw == pytest.approx(300.0)
    assert result.actual_grid_import_kw == pytest.approx(1000.0)
    assert "PLAN_GRID_TRACKING" in result.reason_codes
```

- [ ] **Step 2：增加优先级失败测试**

计划 Grid 跟踪不得消耗受保护备用 SOC，也不得破坏仍可保持的终端目标。

```python
def test_planned_grid_tracking_cannot_consume_protected_reserve() -> None:
    spec = _storage_spec()
    result = control_interval(
        planned_storage_kw=0.0,
        planned_grid_net_kw=1000.0,
        planned_soc_percent=30.0,
        actual_load_kw=2000.0,
        actual_pv_kw=0.0,
        energy_kwh=spec.energy_at(30.0),
        storage_spec=spec,
        available_charge_kw=2000.0,
        available_discharge_kw=2000.0,
        remaining_available_charge_kw=[2000.0] * 20,
        remaining_available_discharge_kw=[2000.0] * 20,
        policy=ExecutionPolicy(
            reserve_soc_percent=30.0,
            track_planned_grid=True,
        ),
    )

    assert result.executed_kw == pytest.approx(0.0)
    assert result.actual_grid_import_kw == pytest.approx(2000.0)
    assert "RESERVE_SOC_PROTECTED" in result.reason_codes
```

- [ ] **Step 3：实现可选的计划 Grid 请求**

仅在硬安全、核心业务目标、终端检查完成后执行：

```python
requested_for_plan_grid_kw = (
    actual_load_kw - actual_pv_kw - planned_grid_net_kw
)
```

若实际 Grid 偏差落在 `planned_grid_deadband_kw` 内，则保持当前以计划为基线的 `P_execution`。

若超出 deadband，只允许在剩余更高优先级可行区间内向 `requested_for_plan_grid_kw` 移动。

- [ ] **Step 4：运行测试**

```bash
uv run pytest tests/unit/test_execution_controller.py -q
```

预期：PASS。

- [ ] **Step 5：提交**

```bash
git add apps/api/src/energy_api/services/execution_controller.py tests/unit/test_execution_controller.py
git commit -m "feat: make planned grid tracking secondary and opt in"
```

---

### Task 6：将 Execution Replay 改造成 Controller 编排器

**文件：**
- 修改：`apps/api/src/energy_api/services/execution_replay.py`
- 修改：`tests/unit/test_execution_replay.py`

**接口：**
- 输入：
  - 已发布 `DispatchPlan`
  - `StorageSpec`
  - `ExecutionPolicy`
  - `initial_soc_percent`
  - 实际负荷/PV序列
  - 可用充放电功率序列
- 输出：
  - `ExecutionReplayPoint`
  - `ExecutionReplayResult`
  - 历史日可处理完整 96 点；今日只处理已经发生的连续前缀

Replay 层必须删除 Stage 1.5 的核心公式：

```text
requested_storage_kw = actual_load - actual_pv - planned_grid_net
```

替换为：每个时段调用 `control_interval`，并使用 `planned_storage_kw=point.storage_power_kw` 作为基线；上一个时段输出的 `executed_soc_percent` 作为下一个时段的实际执行状态输入。

- [ ] **Step 1：替换旧的 Grid 目标跟踪测试**

移除 Stage 1.5 的统一预期：

```text
planned storage = 0
actual load = 1500
actual PV = 200
planned grid = 1000
=> storage = 300
```

改为：在没有显式 Grid Cap / Grid tracking 的经济策略下，负荷/PV偏差不能改变计划储能基线。

```python
def test_replay_follows_plan_when_policy_has_no_live_grid_target() -> None:
    plan = _plan_with_grid_target(grid_import_kw=1000.0, grid_export_kw=0.0)
    result = replay_execution(
        plan,
        storage_spec=_storage_spec(),
        execution_policy=ExecutionPolicy(track_planned_grid=False),
        initial_soc_percent=50.0,
        actual_load_kw=[1500.0] * POINTS_PER_DAY,
        actual_pv_kw=[200.0] * POINTS_PER_DAY,
        available_charge_kw=[2000.0] * POINTS_PER_DAY,
        available_discharge_kw=[2000.0] * POINTS_PER_DAY,
    )

    assert result.points[0].planned_kw == pytest.approx(0.0)
    assert result.points[0].executed_kw == pytest.approx(0.0)
    assert result.points[0].actual_grid_import_kw == pytest.approx(1300.0)
```

- [ ] **Step 2：统一 `ExecutionReplayPoint` 为 Plan / Execution 语义**

```python
@dataclass(frozen=True)
class ExecutionReplayPoint:
    asset_id: str
    ts: object
    planned_kw: float
    executed_kw: float
    planned_soc_percent: float
    executed_soc_percent: float
    actual_grid_import_kw: float
    actual_grid_export_kw: float
    plan_storage_deviation_kw: float
    plan_grid_deviation_kw: float
    business_target_deviation_kw: float | None
    execution_mode: str
    status: str
    reason_codes: list[str]
```

其中：

```text
executed_kw = controller output
executed_soc_percent = SOC physics after executed_kw
```

不要再生成 `actual_kw`，也不要增加 `SIMULATED_IDEAL_ACTUATOR` 或“执行功率加随机误差”的逻辑。

- [ ] **Step 3：支持今日前缀 replay，不伪造未来 execution**

实际负荷/PV输入支持：

```text
历史日：96 个完整实际点
今日：连续实际前缀 + 后续 None
未来日：不执行 replay
```

必须拒绝中间存在空洞：

```text
[value, value, None, value]
```

`replay_execution` 只生成到最后一个连续实际遥测时段。未来 `executed_kw / executed_soc_percent` 由 API 返回 `null`，不能用计划或预测值补齐。

- [ ] **Step 4：运行 replay 测试**

```bash
uv run pytest tests/unit/test_execution_replay.py tests/unit/test_execution_controller.py -q
```

预期：PASS。

- [ ] **Step 5：提交**

```bash
git add apps/api/src/energy_api/services/execution_replay.py tests/unit/test_execution_replay.py
git commit -m "refactor: replay execution through v2 controller"
```

---

### Task 7：持久化 Plan / Execution 两层结果

**文件：**
- 修改：`apps/api/src/energy_api/repositories/execution_repository.py`
- 修改：`tests/unit/test_execution_repository.py`
- 若需要新增数据库字段，修改当前 execution-point ORM 模型/迁移。

**接口：**

`ExecutionPointRecord` 必须能够表达：

```text
planned_kw
executed_kw
planned_soc_percent
executed_soc_percent
actual_grid_import_kw
actual_grid_export_kw
plan_storage_deviation_kw
plan_grid_deviation_kw
business_target_deviation_kw
execution_mode
status
reason_codes
```

当前 2.0 不新增 `actual_kw`、`actual_source` 或 PCS 跟踪误差字段。

- [ ] **Step 1：写失败的 Repository 测试**

```python
def test_execution_repository_persists_plan_and_execution_semantics(seeded_session) -> None:
    from datetime import date

    from energy_api.repositories.execution_repository import (
        ExecutionPointRecord,
        ExecutionRepository,
    )
    from energy_core.timegrid import fixed_demo_day_grid

    ts = fixed_demo_day_grid(date(2026, 8, 14))[0]
    repo = ExecutionRepository(seeded_session)
    repo.upsert_records(
        [
            ExecutionPointRecord(
                plan_id="plan_v2_repo",
                asset_id="asset_storage_001",
                ts=ts,
                planned_kw=500.0,
                executed_kw=700.0,
                planned_soc_percent=60.0,
                executed_soc_percent=55.394737,
                actual_grid_import_kw=1000.0,
                actual_grid_export_kw=0.0,
                plan_storage_deviation_kw=200.0,
                plan_grid_deviation_kw=0.0,
                business_target_deviation_kw=0.0,
                execution_mode="RECOVERY",
                status="ON_TRACK",
                reason_codes=["GRID_IMPORT_CAP_CORRECTION"],
            )
        ]
    )

    record = repo.list_by_plan("plan_v2_repo")[0]
    assert record.planned_kw == pytest.approx(500.0)
    assert record.executed_kw == pytest.approx(700.0)
    assert record.executed_soc_percent == pytest.approx(55.394737)
    assert record.execution_mode == "RECOVERY"
```

- [ ] **Step 2：扩展既有 upsert/list 映射**

持久化记录必须能直接回答：

```text
MILP 原计划功率是多少？
执行控制器最终执行功率是多少？
计划SOC与执行SOC偏差多少？
为什么执行功率与计划不同？
业务目标是否仍可达？
```

前端不得通过负荷/PV重新推导这些权威结果。

- [ ] **Step 3：兼容旧 Stage 1.5 数据**

如果旧表只有 `planned_kw` 和原先的 `actual_kw`，迁移时将旧 `actual_kw` **一次性映射为历史 `executed_kw` 语义**，不要在新接口继续暴露一个没有真实 PCS 来源的 `actual_kw`。

如果项目当前不做数据库迁移，可在 Repository 兼容层读取：

```text
executed_kw = legacy actual_kw
```

但 API、文档和新代码统一使用 `executed_kw`。

- [ ] **Step 4：运行 Repository 测试**

```bash
uv run pytest tests/unit/test_execution_repository.py -q
```

预期：PASS。

- [ ] **Step 5：提交**

```bash
git add apps/api/src/energy_api/repositories/execution_repository.py tests/unit/test_execution_repository.py
git commit -m "feat: persist plan and execution separately"
```

---

### Task 8：在 Workflow Snapshot 中加入显式执行策略，并接入控制器

**文件：**
- 修改：`apps/api/src/energy_api/modules/workflow/router.py`
- 修改：日前工作流当前使用的 `SnapshotContent` 模型
- 修改：`tests/contract/test_day_ahead_workflow_contract.py`

**接口：**
- Snapshot 策略字段：
  - `grid_import_cap_kw: float | None`
  - `reserve_soc_percent: float | None`
  - `terminal_soc_target_percent: float | None`
  - `track_planned_grid: bool`
  - `planned_grid_deadband_kw: float`

不得从计划 Grid 曲线反推 `grid_import_cap_kw`。

- [ ] **Step 1：增加“策略驱动修正”契约测试**

准备一天数据，使实际负荷/PV在按日前计划执行时违反 Grid Cap：

```python
assert any(
    point["executed_kw"] != pytest.approx(point["planned_kw"])
    for point in review["execution_points"]
)
assert any(
    "GRID_IMPORT_CAP_CORRECTION" in point["reason_codes"]
    for point in review["execution_points"]
)
```

- [ ] **Step 2：增加“无执行策略时不自动纠偏”契约测试**

对于：

```text
grid_import_cap_kw = None
track_planned_grid = False
```

仅有实际负荷/PV偏差时，在计划物理可行且终端保护未激活的测试点：

```python
assert point["executed_kw"] == pytest.approx(point["planned_kw"])
assert point["actual_grid_import_kw"] != pytest.approx(point["planned_grid_import_kw"])
```

- [ ] **Step 3：由 Snapshot 构造 `ExecutionPolicy`**

```python
policy = ExecutionPolicy(
    grid_import_cap_kw=snapshot.grid_import_cap_kw,
    reserve_soc_percent=snapshot.reserve_soc_percent,
    terminal_soc_target_percent=snapshot.terminal_soc_target_percent,
    track_planned_grid=snapshot.track_planned_grid,
    planned_grid_deadband_kw=snapshot.planned_grid_deadband_kw,
)
```

- [ ] **Step 4：接入 2.0 policy-aware replay**

```python
replay = replay_execution(
    stored.plan,
    storage_spec=snapshot.storage_spec,
    execution_policy=policy,
    initial_soc_percent=snapshot.initial_soc_percent,
    actual_load_kw=_actual_series_for_day(
        session=session,
        point_id="mp_load_total",
        plan_date=plan_date,
    ),
    actual_pv_kw=_actual_series_for_day(
        session=session,
        point_id="mp_pv_power",
        plan_date=plan_date,
    ),
    available_charge_kw=snapshot.available_charge_kw,
    available_discharge_kw=snapshot.available_discharge_kw,
)
```

每个点持久化：`planned_kw`、`executed_kw`、计划/执行SOC、Grid、偏差、模式和原因码。

- [ ] **Step 5：运行工作流契约测试**

```bash
uv run pytest tests/contract/test_day_ahead_workflow_contract.py -q
```

预期：PASS。

- [ ] **Step 6：提交**

```bash
git add apps/api/src/energy_api/modules/workflow/router.py tests/contract/test_day_ahead_workflow_contract.py
git commit -m "feat: wire execution policy into day ahead workflow"
```

---

### Task 9：更新策略日视图与日复盘契约

**文件：**
- 修改：`apps/api/src/energy_api/modules/dashboard/router.py`
- 修改：`apps/api/src/energy_api/modules/review/router.py`
- 修改：`tests/contract/test_daily_review_contract.py`
- 修改：`tests/contract/test_business_api_contract.py`

**接口与页面语义：**

| 日期 | 功率 | SOC | 页面语义 |
|---|---|---|---|
| 历史日 | `power_plan` + `power_execution` 完整96点 | `soc_plan` + `soc_execution` 完整96点 | 计划 vs 执行复盘 |
| 今日 | `power_plan` 全天；`power_execution` 仅到当前时刻 | 同左 | 已执行 + 剩余计划 |
| 未来日 | 只有 `power_plan` | 只有 `soc_plan` | 日前计划 |

页面统一文案：

```text
计划功率 / 执行功率
计划SOC  / 执行SOC
```

不要在当前阶段显示“实际功率/实际SOC”，避免误导为真实 PCS/BMS 遥测。

- [ ] **Step 1：更新历史日契约**

```python
history_storage = history_data["storage"]
assert _nonnull_count(history_storage["power_plan"]) == 96
assert _nonnull_count(history_storage["power_execution"]) == 96
assert _nonnull_count(history_storage["soc_plan"]) == 96
assert _nonnull_count(history_storage["soc_execution"]) == 96
```

对于明确预置执行修正的 fixture：

```python
assert any(
    execution["value"] != pytest.approx(plan["value"])
    for execution, plan in zip(
        history_storage["power_execution"],
        history_storage["power_plan"],
        strict=True,
    )
)
```

- [ ] **Step 2：增加“今日前缀”契约**

假设今天数据到 12:00：

```text
00:00–12:00 power_execution / soc_execution = non-null
12:15–24:00 power_execution / soc_execution = null
00:00–24:00 power_plan / soc_plan = non-null
```

未来不能把 plan 或 forecast 复制到 execution 字段。

- [ ] **Step 3：未来日 execution 保持 null**

```python
assert _nonnull_count(future_storage["power_execution"]) == 0
assert _nonnull_count(future_storage["soc_execution"]) == 0
assert _nonnull_count(future_storage["power_plan"]) == 96
assert _nonnull_count(future_storage["soc_plan"]) == 96
```

- [ ] **Step 4：增加复盘解释字段**

Review 接口每个 execution point 返回：

```text
planned power       500 kW
executed power      700 kW
planned SOC         60.0%
executed SOC        55.4%
mode                RECOVERY
reason              GRID_IMPORT_CAP_CORRECTION
grid deviation      0 kW
```

- [ ] **Step 5：运行契约测试**

```bash
uv run pytest tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py -q
```

预期：PASS。

- [ ] **Step 6：提交**

```bash
git add apps/api/src/energy_api/modules/dashboard/router.py apps/api/src/energy_api/modules/review/router.py tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py
git commit -m "feat: expose plan versus execution in strategy and review views"
```

---

### Task 10：定义原因码与降级语义

**文件：**
- 修改：`apps/api/src/energy_api/services/execution_controller.py`
- 如果 `ReasonCode` 是 enum，修改现有原因码领域定义
- 修改：`tests/unit/test_execution_controller.py`

**2.0 原因码：**

```text
PLAN_FOLLOWED
GRID_IMPORT_CAP_CORRECTION
RESERVE_SOC_PROTECTED
TERMINAL_SOC_GUARD
PLAN_GRID_TRACKING
CHARGE_POWER_LIMIT
DISCHARGE_POWER_LIMIT
CHARGE_AVAILABILITY_LIMIT
DISCHARGE_AVAILABILITY_LIMIT
SOC_UPPER_BOUND
SOC_LOWER_BOUND
CORE_TARGET_UNREACHABLE
TERMINAL_TARGET_UNREACHABLE
```

- [ ] **Step 1：增加模式分类单元测试**

```text
NORMAL
    executed == plan，且不存在目标问题

RECOVERY
    为满足更高优先级目标，executed != plan；
    或计划受硬边界裁剪，但所有配置业务目标仍可达

DEGRADED
    核心业务目标无法满足；
    或终端目标已经数学上不可达
```

至少每种模式一个测试。

- [ ] **Step 2：实现 mode/status 解析器**

不能仅因为 `executed_kw != planned_kw` 就判定为 `DEGRADED`。

例如为了守住 Grid Cap 主动从 500 kW 调整为 700 kW，而且最终成功满足 Grid Cap，应为：

```text
RECOVERY
```

而不是 `DEGRADED`。

- [ ] **Step 3：运行测试并提交**

```bash
uv run pytest tests/unit/test_execution_controller.py -q
```

```bash
git add apps/api/src/energy_api/services/execution_controller.py tests/unit/test_execution_controller.py
git commit -m "feat: add execution recovery and degradation semantics"
```

---

### Task 11：更新领域/API文档

**文件：**
- 修改：`docs/03-DOMAIN_AND_API_CONTRACTS.md`
- 修改：`docs/07-MAINTENANCE_LOG.md`

- [ ] **Step 1：写入 Stage 2.0 ExecutionPoint 语义**

```markdown
阶段 2.0 执行控制语义：

- `planned_kw` 来自已发布 MILP 日前调度计划；执行层不得改写。
- `planned_soc_percent` 是 MILP 计划 SOC 轨迹。
- `executed_kw` 由执行控制器以 `planned_kw` 为基准，根据当前实际负荷、实际光伏、当前执行 SOC、设备可用功率和执行策略进行必要修正。
- `executed_soc_percent` 由上一时段执行 SOC、`executed_kw`、充放电效率和时间步长按物理方程递推得到，不是直接下发指令。
- 执行优先级为：硬安全约束 > 核心业务目标 > 终端目标 > 日前储能计划跟踪 > 可选计划并网功率跟踪。
- 实际负荷/光伏偏离预测本身不会自动触发储能去追踪计划并网功率；只有显式业务目标或 `track_planned_grid` 允许时才修正。
- `NORMAL` 表示按计划执行；`RECOVERY` 表示为满足更高优先级目标主动修正；`DEGRADED` 表示至少一个业务/终端目标不可达。
- 终端 SOC 在 2.0 中只做可达性保护，不进行剩余时段经济再优化。
- 执行层不创建新计划、不修改计划版本、不调用 MILP/MPC。
- 当前 2.0 不定义真实 PCS `actual_kw`；页面统一使用“计划功率/执行功率、计划SOC/执行SOC”。
```

- [ ] **Step 2：增加维护日志**

```markdown
### [2026-08-17] Execution Controller 2.0：Plan / Execution 两层执行模型
**类型**：执行层架构升级

**变更内容**
- 日前 MILP 仍输出并冻结 96 点调度计划。
- 执行层不再默认根据实际负荷/PV反推储能去死跟计划并网曲线。
- 执行控制器以 `planned_kw` 为基线，按“安全 > 核心业务 > 终端 > 计划跟踪 > 可选Grid跟踪”修正为 `executed_kw`。
- `executed_soc_percent` 由执行功率按 SOC 物理方程递推。
- 新增 `NORMAL / RECOVERY / DEGRADED` 执行模式与目标不可达原因。
- 当前阶段只保留 Plan / Execution 两层，不人为构造 `actual_kw`。
- 真实 PCS/BMS 接入后，再扩展 Plan / Command / Actual 三层。
- 终端 SOC 只做可达性守护，不包含滚动 MILP/MPC。
```

- [ ] **Step 3：搜索并移除旧语义**

```bash
rg -n "requested_storage_kw|GRID_TARGET_TRACKED|SIMULATED_IDEAL_ACTUATOR|SIMULATED_ACTUAL_EQUALS_COMMAND|actual_kw.*command|计划并网净功率.*优先跟踪" docs apps tests
```

预期：当前有效 2.0 实现/文档中，不再把计划 Grid 跟踪作为统一默认行为，也不存在为了展示而伪造 PCS actual 的逻辑。

- [ ] **Step 4：提交**

```bash
git add docs/03-DOMAIN_AND_API_CONTRACTS.md docs/07-MAINTENANCE_LOG.md
git commit -m "docs: document execution controller v2 plan execution semantics"
```

---

### Task 12：最终验证

**文件：**
- 除非验证发现问题，否则不修改代码。

- [ ] **Step 1：运行重点单元测试**

```bash
uv run pytest \
  tests/unit/test_execution_controller.py \
  tests/unit/test_execution_replay.py \
  tests/unit/test_execution_repository.py \
  -q
```

- [ ] **Step 2：运行受影响契约测试**

```bash
uv run pytest \
  tests/contract/test_daily_review_contract.py \
  tests/contract/test_day_ahead_workflow_contract.py \
  tests/contract/test_business_api_contract.py \
  -q
```

- [ ] **Step 3：运行 Ruff**

```bash
uv run ruff check \
  apps/api/src/energy_api/services/execution_controller.py \
  apps/api/src/energy_api/services/execution_replay.py \
  apps/api/src/energy_api/repositories/execution_repository.py \
  apps/api/src/energy_api/modules/workflow/router.py \
  apps/api/src/energy_api/modules/dashboard/router.py \
  apps/api/src/energy_api/modules/review/router.py \
  tests/unit/test_execution_controller.py \
  tests/unit/test_execution_replay.py \
  tests/unit/test_execution_repository.py \
  tests/contract/test_daily_review_contract.py \
  tests/contract/test_day_ahead_workflow_contract.py \
  tests/contract/test_business_api_contract.py
```

- [ ] **Step 4：人工场景验证**

#### 场景 A —— 经济策略，只有负荷/PV预测误差

```text
P_plan               放电 500 kW
actual load           高于预测
actual PV             低于预测
no grid cap
no reserve conflict
terminal reachable
```

预期：

```text
P_execution = P_plan = 500 kW
mode = NORMAL
执行并网功率可以偏离 planned grid
```

#### 场景 B —— Grid Cap 需要修正

```text
P_plan               500 kW
actual load/PV 导致   P_grid = 3.1 MW
configured cap        3.0 MW
```

预期：

```text
P_execution = 600 kW
mode = RECOVERY
reason = GRID_IMPORT_CAP_CORRECTION
执行并网功率 = 3.0 MW
```

#### 场景 C —— Grid Cap 物理上不可达

```text
required discharge    2.3 MW
available discharge   2.0 MW
```

预期：

```text
P_execution = 2.0 MW
mode = DEGRADED
reason includes CORE_TARGET_UNREACHABLE
business_target_deviation_kw > 0
```

#### 场景 D —— 备用 SOC 优先于 Grid Cap

```text
执行SOC 已到备用下限
要满足 Grid Cap 还需要继续放电
```

预期：

```text
不得继续放电突破备用SOC
mode = DEGRADED
reason includes RESERVE_SOC_PROTECTED + CORE_TARGET_UNREACHABLE
```

#### 场景 E —— 终端保护阻止可选放电

```text
核心业务目标未激活
按计划继续放电会导致日末 SOC 不可达
```

预期：

```text
P_execution 相比 P_plan 降低
mode = RECOVERY
reason = TERMINAL_SOC_GUARD
```

#### 场景 F —— 今日只有实际数据前缀

```text
actual load/PV 到 12:00
未来尚未发生
```

预期：

```text
execution record 只生成到 12:00
策略页未来 power_execution / soc_execution 为 null
全天 plan 仍然可见
不把 forecast 持久化成实际遥测或 execution
```

- [ ] **Step 5：验证 1.5 与伪 actual 行为已移除**

```bash
rg -n "requested_storage_kw =|GRID_TARGET_TRACKED|SIMULATED_IDEAL_ACTUATOR|SIMULATED_ACTUAL_EQUALS_COMMAND" apps tests docs
```

预期：当前 2.0 有效实现中不存在旧的“统一追踪计划 Grid”规则，也不存在人为构造的 PCS `actual_kw`。

---

## 验收标准

只有以下全部满足时，Execution Controller 2.0 才算完成：

1. 已发布 MILP 储能计划和计划 SOC 不可变，并继续作为默认执行基线。
2. 仅有实际负荷/PV偏差时，不会自动迫使储能偏离 `P_plan`。
3. 显式配置的核心业务目标可以主动覆盖 `P_plan`。
4. SOC硬边界、备用SOC、设备能力可阻止或裁剪业务修正。
5. 当核心目标不可达时，控制器返回最优可行 `P_execution`，并标记 `DEGRADED` 以及量化偏差。
6. 终端 SOC 保护能够阻止低优先级动作使日末目标变成不可达。
7. 终端逻辑不得执行滚动价格优化，也不得重新运行 MILP。
8. 计划 Grid 跟踪必须是显式启用的次级行为，而不是统一默认目标。
9. 后端统一使用 `planned_kw / executed_kw` 与 `planned_soc_percent / executed_soc_percent` 两层语义。
10. 当前 2.0 不模拟、不持久化、不展示伪造的 PCS `actual_kw`。
11. 历史日展示 plan vs execution；今日 execution 只到已发生时刻；未来 execution 为 null。
12. 页面文案统一为“计划功率 / 执行功率”和“计划SOC / 执行SOC”。
13. 前端不得计算权威 execution 功率、SOC、并网结果和偏差。
14. 单元测试、Repository 测试、契约测试和 Ruff 全部通过。

## 不在 2.0 范围内 / 下一阶段

以下内容明确不属于 2.0：

```text
滚动 MILP / MPC
每 15 分钟剩余时域重新优化
控制器内部自动重新预测
将 SOC 回补按经济性重新分配到未来时段
多储能协同
PCS 指令直连 / 应答闭环
真实 PCS/BMS actual power 遥测
commanded power 与 actual power 跟踪误差
需求响应事件调度
```

2.0 之后推荐分两步升级：

```text
Stage 3：Rolling Optimizer / MPC
日前计划 + 当前执行SOC + 最新预测
          ↓
重新优化剩余时段
          ↓
新的滚动计划
          ↓
Execution Controller

Stage 4：真实设备接入
P_plan
  ↓
P_command
  ↓
PCS/BMS
  ↓
P_actual
```

也就是说，**Execution Controller 2.0 当前负责“这一个 15 分钟最终执行多少”，Rolling Optimizer/MPC 未来负责“剩余时段重新怎么规划”，真实 PCS 接入再负责“指令最终执行成了多少”。三层职责不要提前混在一起。**
n Controller V2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace plan-power copy execution with a policy-aware execution controller that uses the published day-ahead storage plan as the baseline command, applies safety/business/terminal guards only when needed, and exposes plan-vs-execution curves to the backend API and frontend.

**Architecture:** MILP remains the immutable day-ahead planner. The execution layer starts from `P_plan`, then applies a deterministic priority resolver: hard safety, explicit business goals, terminal SOC reachability, plan following, and optional planned-grid tracking. Current stage keeps two layers only: plan and execution. Internally the controller uses `executed_kw`; existing API fields may continue mapping `actual_kw = executed_kw` until a later contract migration.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy, Pydantic domain models, existing `TelemetryRepository`, `OptimizationRepository`, `ExecutionRepository`, and `energy_core.timegrid`.

## Global Constraints

- Stage one scope only: one park, one grid connection, one aggregate load, one PV, one storage asset.
- A day always has 96 points at 15 minute resolution.
- Storage power sign convention: positive means discharge, negative means charge.
- `grid.power.import` and `grid.power.export` remain separate non-negative values.
- The replay layer must not call MILP or alter dispatch plans.
- The replay layer must not call `datetime.now()` or use wall-clock time directly.
- The replay layer must not write forecasts into telemetry or telemetry into forecast tables.
- Frontend must only render returned values and must not compute authoritative execution power, SOC, energy balance, or benefit.
- Charging piles, V2G, rolling optimization, demand response, multiple storage assets, and real device control are out of scope.
- Default economic arbitrage execution follows `P_plan`; actual load/PV forecast error alone must not force storage to track planned grid power.
- Grid import caps, reserve SOC, terminal SOC guards, and planned-grid tracking must be explicit policy inputs; do not infer them from dispatch curves.
- Database/API field expansion is implemented as a separate step with backward compatibility. New code may use `executed_*`; existing clients may still receive `actual_*` as compatibility aliases.

---

## File Structure

- Modify: `apps/api/src/energy_api/repositories/execution_repository.py`
  - Keep persistence only: upsert/list execution records.
  - Accept execution records generated by a replay service instead of deriving fake deviations.
- Create: `apps/api/src/energy_api/services/execution_replay.py`
  - Pure calculation service for actual-load/PV replay.
  - Produces execution storage power, SOC, grid import/export, and reason codes.
- Modify: `apps/api/src/energy_api/modules/workflow/router.py`
  - After publishing a plan, load actual telemetry and call replay service.
  - Keep day-ahead workflow response fields compatible.
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py`
  - Strategy day view should prefer replayed execution storage values.
  - Continue returning null actuals for future days.
- Modify: `apps/api/src/energy_api/modules/review/router.py`
  - Include replayed execution points; no frontend-side recomputation.
- Test: `tests/unit/test_execution_replay.py`
  - Unit tests for replay formulas and boundary behavior.
- Test: `tests/contract/test_daily_review_contract.py`
  - Contract coverage for actual storage values produced from real telemetry.
- Test: `tests/contract/test_business_api_contract.py`
  - Strategy page contract coverage for history/today/future split.
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
  - Document execution replay semantics without changing field names.
- Modify: `docs/07-MAINTENANCE_LOG.md`
  - Register the architecture change.

---

### Task 1: Define Pure Execution Replay Service

**Files:**
- Create: `apps/api/src/energy_api/services/execution_replay.py`
- Test: `tests/unit/test_execution_replay.py`

**Interfaces:**
- Consumes:
  - `DispatchPlan`
  - `StorageSpec`
  - `initial_soc_percent: float`
  - `actual_load_kw: list[float]`
  - `actual_pv_kw: list[float]`
  - `available_charge_kw: list[float]`
  - `available_discharge_kw: list[float]`
- Produces:
  - `ExecutionReplayPoint`
  - `replay_execution(...) -> ExecutionReplayResult`

- [ ] **Step 1: Write failing unit tests for target tracking**

Create `tests/unit/test_execution_replay.py` with:

```python
from __future__ import annotations

from datetime import date

import pytest

from energy_api.services.execution_replay import replay_execution
from energy_core.timegrid import POINTS_PER_DAY, fixed_demo_day_grid
from energy_domain import DispatchPlan, DispatchPoint, PlanStatus, ReasonCode, StorageSpec


def _storage_spec() -> StorageSpec:
    return StorageSpec(
        asset_id="asset_storage_001",
        capacity_kwh=4000.0,
        soc_min_percent=10.0,
        soc_max_percent=90.0,
        eta_charge=0.95,
        eta_discharge=0.95,
        max_charge_kw=2000.0,
        max_discharge_kw=2000.0,
        degradation_cost_per_kwh=0.015,
    )


def _plan_with_grid_target(grid_import_kw: float, grid_export_kw: float) -> DispatchPlan:
    points = [
        DispatchPoint(
            plan_id="plan_replay_001",
            asset_id="asset_storage_001",
            ts=ts,
            charge_kw=0.0,
            discharge_kw=0.0,
            planned_soc_percent=50.0,
            grid_import_kw=grid_import_kw,
            grid_export_kw=grid_export_kw,
            reason_codes=[ReasonCode.NO_ACTION_LOW_SPREAD],
        )
        for ts in fixed_demo_day_grid(date(2026, 8, 14))
    ]
    return DispatchPlan(
        id="plan_replay_001",
        run_id="opt_replay_001",
        park_id="park_demo_001",
        plan_date=date(2026, 8, 14),
        version=1,
        status=PlanStatus.PUBLISHED_SIMULATION,
        points=points,
    )


def test_replay_uses_actual_load_pv_to_track_planned_grid_target() -> None:
    plan = _plan_with_grid_target(grid_import_kw=1000.0, grid_export_kw=0.0)
    result = replay_execution(
        plan,
        storage_spec=_storage_spec(),
        initial_soc_percent=50.0,
        actual_load_kw=[1500.0] * POINTS_PER_DAY,
        actual_pv_kw=[200.0] * POINTS_PER_DAY,
        available_charge_kw=[2000.0] * POINTS_PER_DAY,
        available_discharge_kw=[2000.0] * POINTS_PER_DAY,
    )

    assert result.points[0].actual_kw == pytest.approx(300.0)
    assert result.points[0].actual_grid_import_kw == pytest.approx(1000.0)
    assert result.points[0].actual_grid_export_kw == pytest.approx(0.0)
    assert result.points[0].status == "ON_TRACK"
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
uv run pytest tests/unit/test_execution_replay.py::test_replay_uses_actual_load_pv_to_track_planned_grid_target -q
```

Expected: import fails because `energy_api.services.execution_replay` does not exist.

- [ ] **Step 3: Implement replay data classes and target equation**

Create `apps/api/src/energy_api/services/execution_replay.py`:

```python
from __future__ import annotations

from dataclasses import dataclass

from energy_core.timegrid import DELTA_T_HOURS, POINTS_PER_DAY
from energy_domain import DispatchPlan, StorageSpec


@dataclass(frozen=True)
class ExecutionReplayPoint:
    asset_id: str
    ts: object
    planned_kw: float
    actual_kw: float
    planned_soc_percent: float
    actual_soc_percent: float
    actual_grid_import_kw: float
    actual_grid_export_kw: float
    status: str
    reason_codes: list[str]


@dataclass(frozen=True)
class ExecutionReplayResult:
    points: list[ExecutionReplayPoint]
    final_soc_percent: float


def replay_execution(
    plan: DispatchPlan,
    *,
    storage_spec: StorageSpec,
    initial_soc_percent: float,
    actual_load_kw: list[float],
    actual_pv_kw: list[float],
    available_charge_kw: list[float],
    available_discharge_kw: list[float],
) -> ExecutionReplayResult:
    _validate_96(actual_load_kw, "actual_load_kw")
    _validate_96(actual_pv_kw, "actual_pv_kw")
    _validate_96(available_charge_kw, "available_charge_kw")
    _validate_96(available_discharge_kw, "available_discharge_kw")

    energy_kwh = storage_spec.energy_at(initial_soc_percent)
    min_energy_kwh = storage_spec.energy_at(storage_spec.soc_min_percent)
    max_energy_kwh = storage_spec.energy_at(storage_spec.soc_max_percent)

    points: list[ExecutionReplayPoint] = []
    for index, point in enumerate(plan.points):
        planned_grid_net_kw = point.grid_import_kw - point.grid_export_kw
        requested_storage_kw = (
            actual_load_kw[index] - actual_pv_kw[index] - planned_grid_net_kw
        )
        actual_kw, energy_kwh, reasons = _apply_storage_limits(
            requested_storage_kw=requested_storage_kw,
            energy_kwh=energy_kwh,
            storage_spec=storage_spec,
            available_charge_kw=available_charge_kw[index],
            available_discharge_kw=available_discharge_kw[index],
            min_energy_kwh=min_energy_kwh,
            max_energy_kwh=max_energy_kwh,
        )
        actual_grid_net_kw = actual_load_kw[index] - actual_pv_kw[index] - actual_kw
        actual_grid_import_kw = max(actual_grid_net_kw, 0.0)
        actual_grid_export_kw = max(-actual_grid_net_kw, 0.0)
        grid_deviation_kw = abs(actual_grid_net_kw - planned_grid_net_kw)
        status = "ON_TRACK" if grid_deviation_kw <= 1e-6 else "DEVIATED"
        points.append(
            ExecutionReplayPoint(
                asset_id=point.asset_id,
                ts=point.ts,
                planned_kw=point.storage_power_kw,
                actual_kw=round(actual_kw, 6),
                planned_soc_percent=point.planned_soc_percent,
                actual_soc_percent=round(storage_spec.soc_at(energy_kwh), 6),
                actual_grid_import_kw=round(actual_grid_import_kw, 6),
                actual_grid_export_kw=round(actual_grid_export_kw, 6),
                status=status,
                reason_codes=reasons or ["GRID_TARGET_TRACKED"],
            )
        )
    return ExecutionReplayResult(points=points, final_soc_percent=points[-1].actual_soc_percent)
```

- [ ] **Step 4: Implement limit application helper**

Add below `replay_execution`:

```python
def _apply_storage_limits(
    *,
    requested_storage_kw: float,
    energy_kwh: float,
    storage_spec: StorageSpec,
    available_charge_kw: float,
    available_discharge_kw: float,
    min_energy_kwh: float,
    max_energy_kwh: float,
) -> tuple[float, float, list[str]]:
    reasons: list[str] = []
    if requested_storage_kw >= 0:
        max_by_soc_kw = max(
            (energy_kwh - min_energy_kwh) * storage_spec.eta_discharge / DELTA_T_HOURS,
            0.0,
        )
        actual_kw = min(
            requested_storage_kw,
            storage_spec.max_discharge_kw,
            max(available_discharge_kw, 0.0),
            max_by_soc_kw,
        )
        if actual_kw < requested_storage_kw:
            reasons.append("DISCHARGE_LIMIT")
        energy_kwh -= actual_kw * DELTA_T_HOURS / storage_spec.eta_discharge
    else:
        requested_charge_kw = -requested_storage_kw
        max_by_soc_kw = max(
            (max_energy_kwh - energy_kwh) / storage_spec.eta_charge / DELTA_T_HOURS,
            0.0,
        )
        charge_kw = min(
            requested_charge_kw,
            storage_spec.max_charge_kw,
            max(available_charge_kw, 0.0),
            max_by_soc_kw,
        )
        if charge_kw < requested_charge_kw:
            reasons.append("CHARGE_LIMIT")
        actual_kw = -charge_kw
        energy_kwh += storage_spec.eta_charge * charge_kw * DELTA_T_HOURS
    energy_kwh = min(max(energy_kwh, min_energy_kwh), max_energy_kwh)
    return actual_kw, energy_kwh, reasons


def _validate_96(values: list[float], name: str) -> None:
    if len(values) != POINTS_PER_DAY:
        raise ValueError(f"{name} must contain {POINTS_PER_DAY} points")
```

- [ ] **Step 5: Run unit test**

Run:

```bash
uv run pytest tests/unit/test_execution_replay.py -q
```

Expected: target tracking test passes.

---

### Task 2: Add Boundary and Deviation Tests

**Files:**
- Modify: `tests/unit/test_execution_replay.py`
- Modify: `apps/api/src/energy_api/services/execution_replay.py`

**Interfaces:**
- Consumes: `replay_execution(...)`
- Produces: documented reason codes:
  - `GRID_TARGET_TRACKED`
  - `CHARGE_LIMIT`
  - `DISCHARGE_LIMIT`
  - `SOC_UPPER_BOUND`
  - `SOC_LOWER_BOUND`

- [ ] **Step 1: Add failing tests for charge/discharge clipping**

Append:

```python
def test_replay_clips_when_discharge_needed_exceeds_power_limit() -> None:
    plan = _plan_with_grid_target(grid_import_kw=0.0, grid_export_kw=0.0)
    result = replay_execution(
        plan,
        storage_spec=_storage_spec(),
        initial_soc_percent=50.0,
        actual_load_kw=[3000.0] * POINTS_PER_DAY,
        actual_pv_kw=[0.0] * POINTS_PER_DAY,
        available_charge_kw=[2000.0] * POINTS_PER_DAY,
        available_discharge_kw=[1000.0] * POINTS_PER_DAY,
    )

    assert result.points[0].actual_kw == pytest.approx(1000.0)
    assert result.points[0].actual_grid_import_kw == pytest.approx(2000.0)
    assert result.points[0].status == "DEVIATED"
    assert "DISCHARGE_LIMIT" in result.points[0].reason_codes


def test_replay_clips_when_charge_needed_hits_soc_upper_bound() -> None:
    plan = _plan_with_grid_target(grid_import_kw=3000.0, grid_export_kw=0.0)
    result = replay_execution(
        plan,
        storage_spec=_storage_spec(),
        initial_soc_percent=90.0,
        actual_load_kw=[1000.0] * POINTS_PER_DAY,
        actual_pv_kw=[0.0] * POINTS_PER_DAY,
        available_charge_kw=[2000.0] * POINTS_PER_DAY,
        available_discharge_kw=[2000.0] * POINTS_PER_DAY,
    )

    assert result.points[0].actual_kw == pytest.approx(0.0)
    assert result.points[0].actual_grid_import_kw == pytest.approx(1000.0)
    assert result.points[0].status == "DEVIATED"
    assert "CHARGE_LIMIT" in result.points[0].reason_codes
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```bash
uv run pytest tests/unit/test_execution_replay.py -q
```

Expected: second test may fail until reason-code granularity is implemented.

- [ ] **Step 3: Add SOC-specific reason codes**

Update `_apply_storage_limits` to append:

```python
if max_by_soc_kw <= 1e-9 and requested_storage_kw > 0:
    reasons.append("SOC_LOWER_BOUND")
elif actual_kw < requested_storage_kw:
    reasons.append("DISCHARGE_LIMIT")
```

For charging:

```python
if max_by_soc_kw <= 1e-9 and requested_charge_kw > 0:
    reasons.append("SOC_UPPER_BOUND")
elif charge_kw < requested_charge_kw:
    reasons.append("CHARGE_LIMIT")
```

- [ ] **Step 4: Run tests**

Run:

```bash
uv run pytest tests/unit/test_execution_replay.py -q
```

Expected: all replay unit tests pass.

---

### Task 3: Persist Replay Results

**Files:**
- Modify: `apps/api/src/energy_api/repositories/execution_repository.py`
- Test: `tests/unit/test_execution_repository.py`

**Interfaces:**
- Consumes: `ExecutionReplayResult.points`
- Produces:
  - `ExecutionRepository.upsert_records(records: list[ExecutionPointRecord]) -> ExecutionUpsertResult`
  - Existing `upsert_from_plan(...)` remains temporarily available for compatibility.

- [ ] **Step 1: Add failing repository test**

Append to `tests/unit/test_execution_repository.py`:

```python
def test_execution_repository_upserts_replay_records(seeded_session) -> None:
    from datetime import date

    from energy_api.repositories.execution_repository import (
        ExecutionPointRecord,
        ExecutionRepository,
    )
    from energy_core.timegrid import fixed_demo_day_grid

    ts = fixed_demo_day_grid(date(2026, 8, 14))[0]
    repo = ExecutionRepository(seeded_session)
    result = repo.upsert_records(
        [
            ExecutionPointRecord(
                plan_id="plan_replay_repo",
                asset_id="asset_storage_001",
                ts=ts,
                planned_kw=0.0,
                actual_kw=300.0,
                planned_soc_percent=50.0,
                actual_soc_percent=48.026316,
                status="ON_TRACK",
            )
        ]
    )

    records = repo.list_by_plan("plan_replay_repo")
    assert result.point_count == 1
    assert records[0].actual_kw == pytest.approx(300.0)
```

- [ ] **Step 2: Run failing test**

Run:

```bash
uv run pytest tests/unit/test_execution_repository.py::test_execution_repository_upserts_replay_records -q
```

Expected: `ExecutionRepository` has no `upsert_records`.

- [ ] **Step 3: Extract common upsert method**

In `execution_repository.py`, add:

```python
def upsert_records(self, records: list[ExecutionPointRecord]) -> ExecutionUpsertResult:
    payload = [
        {
            "plan_id": record.plan_id,
            "asset_id": record.asset_id,
            "ts": to_storage(record.ts),
            "planned_kw": record.planned_kw,
            "actual_kw": record.actual_kw,
            "planned_soc_percent": record.planned_soc_percent,
            "actual_soc_percent": record.actual_soc_percent,
            "status": record.status,
        }
        for record in records
    ]
    # Reuse current insert/upsert body.
```

Update `upsert_from_plan(...)` to build `ExecutionPointRecord` values and call `upsert_records(records)`.

- [ ] **Step 4: Run repository tests**

Run:

```bash
uv run pytest tests/unit/test_execution_repository.py -q
```

Expected: all repository tests pass.

---

### Task 4: Wire Replay Into Day-Ahead Workflow

**Files:**
- Modify: `apps/api/src/energy_api/modules/workflow/router.py`
- Test: `tests/contract/test_day_ahead_workflow_contract.py`

**Interfaces:**
- Consumes actual telemetry point ids:
  - `mp_load_total`
  - `mp_pv_power`
- Consumes latest plan snapshot:
  - `SnapshotContent.initial_soc_percent`
  - `SnapshotContent.storage_spec`
  - `SnapshotContent.available_charge_kw`
  - `SnapshotContent.available_discharge_kw`
- Produces `execution_points` from replay, not plan-power copy.

- [ ] **Step 1: Add failing contract test**

Append:

```python
def test_day_ahead_workflow_replays_execution_from_actual_load_and_pv(
    client: TestClient,
    seed_telemetry,
) -> None:
    seed_telemetry(date(2026, 7, 22), 15)
    workflow = client.post(
        "/api/v1/workflows/day-ahead:run",
        json={"park_id": "park_demo_001", "plan_date": "2026-08-05"},
    ).json()["data"]

    review = client.get(
        "/api/v1/reviews/daily",
        params={"park_id": "park_demo_001", "day": "2026-08-05"},
    ).json()["data"]

    assert review["plan_id"] == workflow["plan_id"]
    assert len(review["execution_points"]) == 96
    assert any(
        point["actual_kw"] != pytest.approx(point["planned_kw"])
        for point in review["execution_points"]
    )
```

- [ ] **Step 2: Run failing contract test**

Run:

```bash
uv run pytest tests/contract/test_day_ahead_workflow_contract.py::test_day_ahead_workflow_replays_execution_from_actual_load_and_pv -q
```

Expected: fails because current execution uses planned storage power.

- [ ] **Step 3: Add workflow helper to load actual 96-point telemetry**

In `workflow/router.py`, add:

```python
def _actual_series_for_day(
    *,
    session: SessionDep,
    point_id: str,
    plan_date: date,
) -> list[float]:
    grid = fixed_demo_day_grid(plan_date)
    points = TelemetryRepository(session).query(
        point_ids=[point_id],
        start=grid[0],
        end=grid[-1] + timedelta(minutes=15),
        limit=10_000,
    )
    by_ts = {point.ts: point.value for point in points}
    values = [by_ts.get(ts) for ts in grid]
    if any(value is None for value in values):
        missing = sum(value is None for value in values)
        raise ValueError(f"{point_id} missing {missing} actual points for {plan_date}")
    return [float(value) for value in values if value is not None]
```

- [ ] **Step 4: Replace execution upsert call**

In `_run_one_day`, replace `ExecutionRepository(session).upsert_from_plan(...)` with:

```python
snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
replay = replay_execution(
    stored.plan,
    storage_spec=snapshot.storage_spec,
    initial_soc_percent=snapshot.initial_soc_percent,
    actual_load_kw=_actual_series_for_day(
        session=session,
        point_id="mp_load_total",
        plan_date=plan_date,
    ),
    actual_pv_kw=_actual_series_for_day(
        session=session,
        point_id="mp_pv_power",
        plan_date=plan_date,
    ),
    available_charge_kw=snapshot.available_charge_kw,
    available_discharge_kw=snapshot.available_discharge_kw,
)
execution = ExecutionRepository(session).upsert_records(
    [
        ExecutionPointRecord(
            plan_id=stored.plan.id,
            asset_id=point.asset_id,
            ts=point.ts,
            planned_kw=point.planned_kw,
            actual_kw=point.actual_kw,
            planned_soc_percent=point.planned_soc_percent,
            actual_soc_percent=point.actual_soc_percent,
            status=point.status,
        )
        for point in replay.points
    ]
)
```

Import `replay_execution` and `ExecutionPointRecord`.

- [ ] **Step 5: Run workflow contract tests**

Run:

```bash
uv run pytest tests/contract/test_day_ahead_workflow_contract.py -q
```

Expected: workflow contracts pass and execution power differs from planned power when actual load/PV differs from forecast.

---

### Task 5: Update Strategy and Review Contracts

**Files:**
- Modify: `tests/contract/test_daily_review_contract.py`
- Modify: `tests/contract/test_business_api_contract.py`
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py` only if strategy view still falls back to plan values when execution points exist.

**Interfaces:**
- `/api/v1/reviews/daily`
- `/api/v1/parks/{park_id}/strategy-day-view?day=YYYY-MM-DD`

- [ ] **Step 1: Update daily review contract**

Change the review test to assert:

```python
assert any(
    point["planned_kw"] != pytest.approx(point["actual_kw"])
    for point in data["execution_points"]
)
assert all(10.0 <= point["actual_soc_percent"] <= 90.0 for point in data["execution_points"])
assert any(point["status"] == "DEVIATED" for point in data["execution_points"])
```

- [ ] **Step 2: Add strategy contract check for history day**

In `test_business_api_contract.py`, extend the strategy day view test:

```python
history_storage = history_data["storage"]
assert _nonnull_count(history_storage["power_actual"]) == 96
assert any(
    actual["value"] is not None
    and plan["value"] is not None
    and actual["value"] != pytest.approx(plan["value"])
    for actual, plan in zip(
        history_storage["power_actual"],
        history_storage["power_plan"],
        strict=True,
    )
)
```

- [ ] **Step 3: Run related contract tests**

Run:

```bash
uv run pytest tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py -q
```

Expected: review and strategy contracts pass.

---

### Task 6: Document Execution Replay Semantics

**Files:**
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Interfaces:**
- No API field rename.
- Clarify semantics for existing `ExecutionPoint` fields.

- [ ] **Step 1: Update `docs/03` execution section**

Under `ExecutionPoint`, add this wording:

```markdown
阶段一执行重放语义：

- `planned_kw` 来自已发布 MILP 调度计划，不可被执行层改写。
- `actual_kw` 由执行重放层根据当日真实负荷、真实光伏、计划并网净功率目标、储能功率边界和 SOC 边界计算。
- 计划并网净功率定义为 `dispatch_point.grid_import_kw - dispatch_point.grid_export_kw`。
- 执行层优先跟踪计划并网净功率；若所需储能功率不可行，则按功率/SOC/可用率边界裁剪，并将 `status` 标记为 `DEVIATED`。
- 执行重放不创建新计划，不修改计划版本，不调用优化求解器。
```

- [ ] **Step 2: Add maintenance log entry**

Append:

```markdown
### [2026-08-17] 执行层改为真实负荷/光伏重放
**类型**：执行层语义调整
**变更内容**
- 执行层从计划功率跟随改为基于真实负荷、真实光伏和计划并网目标重放。
- MILP 计划保持只增不改；执行结果写入 `execution_points`。
- 策略页历史实际曲线来自执行重放，不来自随机扰动或计划兜底。
**验证**
- 执行重放单元测试、日复盘契约测试、策略日视图契约测试通过。
```

- [ ] **Step 3: Run documentation reference search**

Run:

```bash
rg -n "随机扰动|轻微偏差|simulate_plan_execution|backfill_execution_simulation|确定性执行仿真器" docs apps tests scripts
```

Expected: no current implementation reference remains, except maintenance entries explicitly marked as撤回.

---

### Task 7: Final Verification

**Files:**
- No code edits unless verification reveals failures.

**Interfaces:**
- Entire touched backend surface.

- [ ] **Step 1: Run targeted unit tests**

Run:

```bash
uv run pytest tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py -q
```

Expected: all pass.

- [ ] **Step 2: Run contract tests**

Run:

```bash
uv run pytest tests/contract/test_daily_review_contract.py tests/contract/test_day_ahead_workflow_contract.py tests/contract/test_business_api_contract.py -q
```

Expected: all pass.

- [ ] **Step 3: Run lint**

Run:

```bash
uv run ruff check apps/api/src/energy_api/services/execution_replay.py apps/api/src/energy_api/repositories/execution_repository.py apps/api/src/energy_api/modules/workflow/router.py tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py tests/contract/test_daily_review_contract.py tests/contract/test_day_ahead_workflow_contract.py tests/contract/test_business_api_contract.py
```

Expected: all checks pass.

- [ ] **Step 4: Manual API sanity check**

Run a one-day workflow with seeded telemetry, then query strategy day view. Confirm:

```text
history day power_actual has 96 non-null points
some power_actual values differ from power_plan values
actual SOC stays within 10%-90%
future day actual curves remain null
```
