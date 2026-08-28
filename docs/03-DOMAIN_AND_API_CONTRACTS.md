# 03 · 领域模型与 API 契约（阶段一）

> **这是本项目的统一数据语言。所有角色必读。**
> 本文件的字段名、单位、符号、枚举值一经冻结，未经变更流程不得修改。

---

## 1. 全局约定

| 项 | 约定 | 说明 |
|---|---|---|
| 时间粒度 | 15 分钟 | `Δt = 0.25 h`，阶段一避开欧洲夏令时切换日时一天恒 96 点 |
| 时区 | `Europe/Berlin` | 默认欧洲 `DE_LU` 区域；存储 UTC，接口 ISO 8601 带偏移 |
| 时间戳语义 | 区间**起始**时刻 | `18:00` 代表 18:00—18:15 |
| 功率 | kW | |
| 电量 / 容量 | kWh | |
| 电价 | 元/kWh | ENTSO-E 动态购电价按 `EUR/MWh ÷ 1000 × 7.80` 换算 |
| 金额 | 元 | 保留 2 位小数 |
| SOC | 百分数 0—100 | 接口用 `soc_percent`；算法内部用 0—1 的 `soc_ratio`，**不得混用** |
| 布尔命名 | `is_*` / `has_*` | |
| ID | 字符串，带类型前缀 | `park_`、`fc_`、`opt_`、`plan_`、`snap_`、`scn_` |

### 1.1 符号约定（最高优先级）

| 指标 | 正值含义 | 负值含义 |
|---|---|---|
| `park.load.total` | 用电 | 不允许 |
| `pv.power.active` | 发电 | 不允许（夜间为 0） |
| `grid.power.import` | 从电网购电 | 不允许 |
| `grid.power.export` | 向电网上网 | 不允许 |
| `storage.power` | **放电** | **充电** |

> `grid.power.import` 与 `grid.power.export` 是两个独立测点，同一时刻至多一个为正。
> 不要用一个带符号的 `grid.power` 表示，历史项目在此处翻车过。

---

## 2. 核心实体

### 2.1 主数据

```python
class Park:
    id: str  # park_demo_001
    code: str
    name: str
    timezone: str = "Europe/Berlin"
    status: Literal["ACTIVE", "INACTIVE"]


class GridConnection:
    id: str
    park_id: str
    capacity_kw: float  # 变压器容量，默认 6000
    export_limit_kw: float  # 上网限值，阶段一默认 500


class Asset:
    id: str
    park_id: str
    type: Literal["STORAGE", "PV", "LOAD"]
    name: str
    rated_power_kw: float
    status: Literal["NORMAL", "DERATED", "FAULT", "OFFLINE"]
    effective_from: datetime  # 能力有效期，防止历史计划被新配置污染
    effective_to: datetime | None


class StorageSpec:
    asset_id: str
    capacity_kwh: float  # 默认 4000
    soc_min_percent: float  # 默认 10
    soc_max_percent: float  # 默认 90
    eta_charge: float  # 默认 0.95
    eta_discharge: float  # 默认 0.95
    max_charge_kw: float  # 默认 2000
    max_discharge_kw: float  # 默认 2000
    degradation_cost_per_kwh: float  # 元/kWh 吞吐


class PvSpec:
    asset_id: str
    installed_kwp: float  # 默认 2000
    inverter_limit_kw: float


class MeterPoint:
    id: str
    asset_id: str
    code: str  # 见第 3 节指标字典
    metric: str
    unit: str
    direction: Literal["IN", "OUT", "BIDIRECTIONAL"]
```

### 2.2 时序

```python
class TelemetryPoint:
    point_id: str
    ts: datetime  # 仿真时间，区间起始
    value: float
    quality: QualityCode
    source: str  # "SIMULATOR" | "EMS" | "MANUAL" | ...
    received_at: datetime  # 真实时间
```

**唯一键**：`(point_id, ts)`。写入用 upsert，保证幂等。

**质量码**：

| 码 | 含义 | 算法是否接受 |
|---|---|---|
| `GOOD` | 正常 | 是 |
| `ESTIMATED` | 估算/插补 | 是（比例受限） |
| `MISSING` | 缺失 | 否，触发填补 |
| `OUTLIER` | 异常 | 否，触发填补 |
| `STALE` | 延迟 | 否，触发降级 |
| `MANUAL` | 人工修正 | 是 |

**物理隔离原则**：实测、预测、计划分属三套表。
`telemetry` 只存实测（含仿真产生的"实测"），`forecast_point` 只存预测，`dispatch_point` 只存计划。
**任何情况下都不得互相写入。**

### 2.3 电价

```python
class TariffPlan:
    id: str
    park_id: str
    name: str
    periods: list[TariffPeriod]
    export_price_yuan_per_kwh: float  # 上网电价，默认低于购电价
    is_demo: bool = False  # 演示电价，页面必须提示"非结算依据"
    effective_from: date  # 方案只增不改
    effective_to: date | None = None
    source: str = "SEED"  # SEED / API / IMPORT


class TariffPeriod:
    plan_id: str
    label: Literal["SHARP", "PEAK", "FLAT", "VALLEY"]  # 尖/峰/平/谷
    start_time: time
    end_time: time  # 支持跨零点，如 23:00—07:00
    price_yuan_per_kwh: float
    season: str | None  # 可选，区分夏季/非夏季
```

**约束**：

- 时段必须覆盖全天 96 个时点，否则拒绝写入
- 新方案生效时自动把上一版本在新生效日截止；**旧方案保留**，历史计划仍按当时方案复算
- 真实电价由使用方经 `POST /tariffs` 写入，写入结果 `is_demo=False`、`source="API"`

### 2.4 预测

```python
class ForecastRun:
    id: str  # fc_load_001
    park_id: str
    target: Literal["LOAD", "PV", "PRICE"]
    issue_time: datetime  # 仿真时间
    horizon_start: datetime
    horizon_end: datetime
    interval_minutes: int = 15
    model_name: str
    model_version: str
    baseline_model: str  # 对照的朴素基线
    status: RunStatus
    metrics: dict  # {"mae":..,"rmse":..,"wape":..}
    metrics_baseline: dict  # 基线同口径指标
    created_at: datetime


class ForecastPoint:
    run_id: str
    ts: datetime
    p50: float  # 阶段一只有 P50
    p10: float | None = None  # 阶段二启用
    p90: float | None = None  # 阶段二启用
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    confidence_score: float  # 0—1
```

> `p10/p90` 字段**现在就建好**，阶段一恒为 `null`。这是为阶段二预留的扩展点，
> 提前建字段的成本远低于后期改表加迁移。

### 2.5 快照

```python
class Snapshot:
    id: str                      # snap_20260805_001
    park_id: str
    created_at: datetime
    sim_time: datetime
    payload_uri: str             # MinIO 中的不可变 JSON
    checksum: str
    content: {
        "forecast_load": [96 个 float],
        "forecast_pv": [96 个 float],
        "tariff": [96 个 float],
        "export_price": float,
        "storage_spec": {...},
        "grid_limits": {...},
        "initial_soc_percent": float,
        "parameters": {...},
        "parameter_version": str,
    }
```

**快照一经创建即不可变。** 参数变了就建新快照。

### 2.6 优化与计划

```python
class OptimizationRun:
    id: str  # opt_001
    snapshot_id: str
    park_id: str
    objective_profile: str = "STAGE_1_ARBITRAGE"
    solver: str  # "HiGHS"
    solver_version: str
    status: Literal["OPTIMAL", "FEASIBLE", "TIME_LIMIT", "INFEASIBLE", "FAILED"]
    gap: float | None
    solve_seconds: float
    code_version: str  # git sha
    created_at: datetime
    infeasibility_diagnosis: dict | None


class DispatchPlan:
    id: str  # plan_001
    run_id: str
    park_id: str
    plan_date: date
    version: int  # 同一天可有多版，只增不改
    status: PlanStatus
    summary: BenefitSummary
    published_at: datetime | None


class DispatchPoint:
    plan_id: str
    asset_id: str
    ts: datetime
    charge_kw: float  # ≥ 0
    discharge_kw: float  # ≥ 0
    storage_power_kw: float  # = discharge_kw - charge_kw
    planned_soc_percent: float
    grid_import_kw: float
    grid_export_kw: float
    pv_curtail_kw: float  # 弃光功率，≥ 0
    dr_kw: float  # 需求响应削减功率，≥ 0
    reason_codes: list[ReasonCode]
    marginal_benefit_yuan: float
```

> `charge_kw` 与 `discharge_kw` 分开存，同时保留合成后的 `storage_power_kw`。
> 前者是求解器变量，后者是展示用。**同一时点二者不得同时 > 0。**

**计划状态机**：

```text
DRAFT → VALIDATED → PUBLISHED_SIMULATION → ACTIVE → COMPLETED
                              ↓
                         SUPERSEDED（被新版本取代）
   任意状态 → FAILED
```

### 2.7 执行与收益

```python
class ExecutionPoint:
    plan_id: str
    asset_id: str
    ts: datetime
    planned_kw: float
    actual_kw: float
    planned_soc_percent: float
    actual_soc_percent: float
    status: Literal["ON_TRACK", "DEVIATED", "NOT_EXECUTED"]


class BenefitResult:
    id: str
    park_id: str
    period_type: Literal["DAY"]  # 阶段一仅日
    period_start: date
    baseline_cost_yuan: float  # 无储能基线
    optimized_cost_yuan: float
    energy_cost_yuan: float
    export_revenue_yuan: float
    dr_execution_cost_yuan: float
    degradation_cost_yuan: float
    charge_start_count: int  # 充电启动次数
    discharge_start_count: int  # 放电启动次数
    charge_start_cost_yuan: float  # 真实人民币成本
    discharge_start_cost_yuan: float  # 真实人民币成本
    storage_start_cost_yuan: float  # 两类启动成本之和
    gross_benefit_yuan: float  # baseline - optimized（不含衰减）
    net_benefit_yuan: float  # gross - degradation - storage_start_cost
    throughput_kwh: float
    equivalent_cycles: float
    calculation_note: str  # 口径说明，页面可展开
```

**勾稽约束（必须有测试）**：
`optimized_cost = energy_cost - export_revenue + dr_execution_cost`，
`storage_start_cost = charge_start_cost + discharge_start_cost`，
`net_benefit = gross_benefit - degradation_cost - storage_start_cost`，且
`gross_benefit = baseline_cost - optimized_cost`。

启动成本仅在配置单位明确为“元/次”时作为真实人民币成本计入 `BenefitResult`；仅用于优化平滑的权重不得计入财务收益。

### 2.8 场景

```python
class Scenario:
    id: str  # scn_S01
    name: str
    is_builtin: bool  # 内置场景只读
    seed: int  # 固定随机种子
    parameters: dict
    version: int
    created_from: str | None  # 复制来源
```

---

## 3. 时序指标字典

| 指标代码 | 含义 | 单位 | 范围 |
|---|---|---|---|
| `park.load.total` | 园区总负荷 | kW | ≥ 0 |
| `pv.power.active` | 光伏出力 | kW | [0, inverter_limit] |
| `grid.power.import` | 电网购电 | kW | ≥ 0 |
| `grid.power.export` | 上网功率 | kW | [0, export_limit] |
| `storage.power` | 储能功率 | kW | 正放负充 |
| `storage.soc` | 荷电状态 | % | [0, 100] |
| `storage.soh` | 健康状态 | % | [0, 100] |
| `weather.irradiance` | 水平面总辐照度 | W/m² | ≥ 0 |
| `weather.temperature` | 环境温度 | ℃ | 实数 |
| `weather.cloud_cover` | 云量 | % | [0, 100] |
| `tariff.energy_price` | 电量电价 | 元/kWh | ≥ 0 |

新增指标必须先在此表登记。

---

## 4. 原因码

阶段一使用的子集（阶段二/三会扩展，编码不得复用改义）：

| 码 | 含义 | 页面文案模板 |
|---|---|---|
| `LOW_PRICE_CHARGE` | 低价时段充电 | 谷段电价 {price} 元/kWh，充电 {power} kW |
| `HIGH_PRICE_DISCHARGE` | 高价时段放电 | 峰段电价 {price} 元/kWh，放电 {power} kW |
| `PV_SURPLUS_ABSORB` | 吸收光伏富余 | 光伏出力超过负荷 {surplus} kW，储能吸收 |
| `EXPORT_LIMIT` | 受上网限值约束 | 上网已达限值 {limit} kW |
| `CAPACITY_LIMIT` | 受容量/功率约束 | 已达 {limit_type} 限值 |
| `DEMAND_CAPACITY_CONTROL` | 需量与容量控制 | 为降低需量/满足容量上限调整功率 |
| `DEMAND_RESPONSE` | 需求响应执行 | DR 窗口内削减 {power} kW |
| `PV_CURTAILMENT` | 弃光 | 光伏富余且无法消纳，弃光 {power} kW |
| `SOC_BOUND` | 受 SOC 上下限约束 | SOC 已达 {bound}% |
| `TERMINAL_SOC` | 为满足期末 SOC | 需在日末回到 {target}% |
| `FAULT_DERATE` | 设备故障或降容 | 设备可用功率降至 {available} kW |
| `NO_ACTION_LOW_SPREAD` | 价差不足，不动作 | 峰谷价差 {spread} 元/kWh，低于衰减成本 |

每个调度点**至少一个主原因码**，可附次原因码。
`NO_ACTION_LOW_SPREAD` 是防止"零价差空转"的关键，必须实现。

---

## 5. API 契约

### 5.1 通用规范

- 基础路径 `/api/v1`，OpenAPI 3.1
- 统一响应封装：

```json
{
  "request_id": "req_xxx",
  "data": { },
  "error": null
}
```

错误时：

```json
{
  "request_id": "req_xxx",
  "data": null,
  "error": { "code": "PLAN_NOT_FOUND", "message": "...", "details": {} }
}
```

- 写接口支持 `Idempotency-Key` 请求头
- 列表接口 `page` / `page_size`，默认 20，上限 200
- 时序查询强制最大跨度：15 分钟粒度最多 90 天
- 破坏性变更 → 升 `/api/v2`

### 5.2 接口清单（阶段一）

| 方法 | 路径 | 用途 | 权限 | 状态 |
|---|---|---|---|---|
| GET | `/health` | 健康检查 | 公开 | ✅ |
| GET | `/simulation/clock` | 仿真时钟状态 | viewer | ✅ |
| POST | `/simulation/clock:control` | 启动/暂停/倍速/步进/重置 | admin | ✅ |
| GET | `/parks` | 园区列表 | viewer | ✅ |
| GET | `/parks/{id}/configuration` | 园区、设备、规格、测点、电价 | viewer | ✅ |
| GET | `/tariffs` | 电价方案列表 | viewer | ✅ |
| GET | `/tariffs/current` | 指定日期生效的电价方案 | viewer | ✅ |
| GET | `/tariffs/{id}` | 电价方案详情 | viewer | ✅ |
| **POST** | **`/tariffs`** | **写入真实电价方案（接入点）** | admin | ✅ |
| GET | `/telemetry` | 时序查询 | viewer | ✅ |
| **POST** | **`/telemetry:batch-ingest`** | **批量接入真实数据（接入点）** | operator | ✅ |
| GET | `/parks/{id}/overview` | 驾驶舱概览 | viewer | ✅ |
| GET | `/parks/{id}/energy-flow` | 当前能源流 | viewer | ✅ |
| GET | `/parks/{id}/display-summary` | 大屏当日天气、能源累计与 96 点运行序列 | viewer | ✅ |
| GET | `/parks/{id}/energy-statistics` | 按日/月/季度读取后端遥测电量聚合 | viewer | ✅ |
| GET | `/parks/{id}/energy-day-view` | 能源页按日期与 15 分钟区间返回统一时间线和快照 | viewer | ⚪ 契约冻结，路由后续 |
| GET | `/parks/{id}/strategy-recommendation` | 四类实验策略的确定性推荐与已有结果 | viewer | ✅ |
| GET | `/parks/{id}/strategy-day-view` | 策略页按历史/今日/明日组织的预测、实际与计划曲线 | viewer | ✅ |
| GET | `/parks/{id}/strategy-point-explanation` | 查询指定计划的单时点日前策略与实际执行解释 | viewer | ⚪ S1-11 |
| POST | `/forecasts/runs` | 创建预测任务 | algorithm_engineer | ⚪ S1-05 |
| GET | `/forecasts/runs/{id}` | 预测结果与指标 | viewer | ⚪ S1-05 |
| GET | `/forecasts/runs` | 预测任务列表 | viewer | ⚪ S1-05 |
| POST | `/optimization/runs` | 创建优化任务 | dispatcher | ✅ |
| GET | `/optimization/runs/{id}` | 求解状态与摘要 | viewer | ✅ |
| PUT | `/parks/{id}/device-parameters` | New effective-dated device parameter version | dispatcher | ✅ |
| GET | `/dispatch-plans/{id}` | 96 点计划 | viewer | ✅ |
| GET | `/dispatch-plans` | 计划列表（按日期/版本） | viewer | ✅ |
| POST | `/dispatch-plans/{id}:publish` | 发布至仿真执行 | dispatcher | ✅ |
| POST | `/dispatch-plans/{id}:recalculate` | 改参数重算（生成新版本） | dispatcher | ✅ |
| GET | `/dispatch-plans/{id}/export` | 导出 CSV | viewer | ⚪ S1-09 |
| GET | `/scenarios` | 场景列表 | viewer | ⚪ S1-04 |
| POST | `/scenarios` | 新建/复制场景 | dispatcher | ⚪ S1-04 |
| POST | `/scenarios/{id}:run` | 执行场景仿真 | dispatcher | ⚪ S1-04 |
| GET | `/benefits/summary` | 收益汇总 | viewer | ✅ |
| GET | `/benefits/trend` | 最近最多 400 日已落库 MILP 收益趋势 | viewer | ✅ |
| GET | `/assets` | 设备与能力 | viewer | ✅ |
| PUT | `/assets/{id}/availability` | 更新可用能力 | operator | ✅ |
| POST | `/workflows/day-ahead:run` | 运行日前链路：场景→预测→优化→仿真发布，支持连续仿真日 | dispatcher | ✅ |
| POST | `/workflows/day-ahead/run` | 同上；前端开发代理友好的无冒号别名 | dispatcher | ✅ |
| GET | `/reviews/daily` | 查询阶段一日复盘：计划、执行点、收益 | viewer | ✅ |

> 阶段一**不提供** `/alarms`、`/dispatch-plans/{id}/deviation`、`/benefits/monthly` 等阶段二接口。

新增的 `/benefits/trend` 不是月度结算接口，只返回已落库的日级 MILP 收益结果，最多查询 400 日，供看板按日/月/季度截取展示。
缺失日期不补值；`simulated_month_net_benefit_yuan` 由后端对返回区间内已落库的最新版本日方案汇总。模拟输入产生的结果必须标记 `source=SIMULATION_MILP`，页面显示“模拟统计”。

四策略展示中，历史 `STAGE_1_ARBITRAGE` 计划只在可用性查询层兼容归入 `ECONOMIC_OPTIMAL`；原计划的 `objective_profile` 不改写。

### 5.2.1 展示大屏只读聚合契约

- `/parks/{id}/display-summary` 的累计电量由后端按 `Δt = 0.25 h` 对实测/仿真实测遥测积分，前端不得复算。
- 当日序列保持购电与上网两列非负字段；储能功率仍为正放电、负充电。
- 光伏去向由后端按逐时点物理流分配；无法可靠推导的指标返回 `null`，不得用展示假设填充。
- `/parks/{id}/strategy-recommendation` 只读配置和历史求解结果，不创建、不发布计划。
- 策略推荐使用确定性规则与结构化原因码，不调用语言模型。
- `OptimizationDetailResponse` 必须返回 `objective_profile`，用于页面按策略归组计划。
- `/parks/{id}/strategy-day-view?day=YYYY-MM-DD&plan_id={plan_id}` 返回 `day_status=HISTORY/TODAY/FUTURE`、`cutoff_index`、负荷/光伏/电价/储能/电网曲线；电网曲线提供带符号的 `power_actual`（购电为正、上网为负），并保留计划/实际购电与上网明细字段供审计，历史日实际曲线完整，今日实际曲线只到当前 15 分钟时点，未来日实际曲线为 `null`，前端不得补值。若 `execution_source=SIMULATED_INTRADAY_REPLAY`，所有实际曲线均为基于历史实测与当时可见预测顺序生成的离线回放结果，不得标为现场事实。
- `strategy-day-view.execution_source` 枚举为 `SIMULATED_INTRADAY_REPLAY`、`EXECUTION_RECORD`、`UNAVAILABLE`。历史回放日的 `intraday_storage_power_kw` 是每个 15 分钟滚动运行的首点提案拼接曲线；今日则仍是最新一次滚动运行的剩余时域提案。
- `strategy-day-view` 的三层调度曲线口径为：日前 `P_DA`（`storage.power_plan`、日前 SOC、日前电网净功率）、日内 `P_RT`（`intraday_storage_power_kw`、`intraday_storage_soc_percent`、`intraday_grid_power_kw`）和实际 `P_EXEC`（实际功率/SOC/电网净功率）。`P_RT` 在历史日按每个时点的滚动首点拼接；SOC 为区间末值，首个边界点是优化开始时 SOC；所有电网净功率均为购电正、上网负。
- `GET /forecasts/runs` 可选 `purpose=DAY_AHEAD|INTRADAY`，用于按预测用途读取运行列表；不传参数保持历史兼容，返回全部用途。大屏初始化必须指定 `purpose=DAY_AHEAD`，不得把逐时点日内预测全量下载到浏览器。
- `strategy-day-view` 传入 `plan_id` 时必须按该计划返回曲线，并回显 `plan_id`、计划版本和 `snapshot_id`；计划必须属于请求园区且计划日期必须等于 `day`。
- `GET /parks/{id}/strategy-point-explanation?day=YYYY-MM-DD&slot=HH:MM&plan_id={plan_id}` 返回一个 15 分钟时点的日前策略解释和实际执行解释。`plan_id` 必填，`slot` 仅接受 `00:00` 至 `23:45` 的 15 分钟区间起点，`24:00` 仅用于期末 SOC 展示，不是第 97 个调度区间。
- 日前解释只能读取已发布计划及其冻结快照；实际执行解释只能读取已持久化的执行证据。未来区间返回日前解释和 `execution.available=false`，不得用计划值冒充实测值。
- 执行证据来源分为 `ACTUAL_EXECUTION_REPLAY`、`PLAN_FOLLOW_COMPATIBILITY`、`LEGACY_UNKNOWN`。只有 `ACTUAL_EXECUTION_REPLAY` 可以展示实际执行原因；兼容记录和旧记录必须明确标记为无真实执行证据。
- 原因码由后端按确定性优先级和固定中文模板渲染，前端不得计算功率、SOC、收益、能量平衡或推断原因。
- `strategy-point-explanation.execution.baseline_layer` 固定为第 4 层“日前储能计划跟随层”；实际负荷/光伏偏差默认由电网吸收。
- `adjustment_trigger_layer` 表示要求执行功率偏离 `P_plan` 的第 1 至第 3 层；正常跟随时为 `null`。
- `final_limiting_layer` 表示最终决定执行功率边界的层；`active_layers` 返回全部生效层，按层级升序排列。
- 执行解释同时返回 `actual_net_load_kw`、`requested_storage_kw`、物理/期末 SOC 边界和业务目标缺口，前端只格式化这些后端证据。
- 日前解释返回 `pv_curtail_kw`；`PV_CURTAILMENT` 必须说明预测光伏、预测负荷、储能吸收、计划上网和计划弃光。

#### 预计算读取约束

- `/benefits/trend` 只读取 `dashboard_benefit_snapshots` 中已经物化的日收益快照，370 天窗口不会在请求时扫描完整计划。
- `/parks/{id}/energy-statistics` 只读取 `energy_statistics_snapshots` 中已经物化的日/月/季度快照，季度汇总由日快照预先生成。
- 遥测批量写入、历史数据准备脚本和快照重建脚本负责刷新受影响日期；新增 MILP 计划落库时同步刷新对应日收益快照。
- 未完成预计算的周期返回资源不可用错误，接口不回退到请求时实时聚合，避免同一接口出现两种数据口径。

### 5.2.1.1 周期电量统计只读契约

`GET /parks/{id}/energy-statistics?period=day|month|quarter&anchor=YYYY-MM-DD` 返回指定锚点所在自然日、自然月或自然季度的电量汇总。

- 这是后端遥测聚合展示接口，不是收益月度结算或月度复盘接口。
- 周期边界按园区 `Europe/Berlin` 自然日计算，`as_of` 使用统一仿真 Clock，接口不得使用浏览器本地时间。
- `source` 固定为 `TELEMETRY_AGGREGATION`，表示数据来自后端实测/仿真遥测聚合。
- `energy` 字段与 `DisplaySummary.energy` 使用相同字段、单位和积分口径；前端只展示，不得重新积分或补算。
- 周期内没有遥测数据时返回资源不可用错误，前端必须展示空态，不得用当日数据冒充月度或季度数据。

响应核心字段：`park_id`、`period`、`period_start`、`period_end`、`as_of`、`source`、`energy`。

### 5.2.2 能源日视图只读契约

`GET /parks/{park_id}/energy-day-view?day=YYYY-MM-DD&slot=HH:MM` 返回能源页单日统一视图。该接口只读，不创建、不发布、不重算计划。

- `slot` 表示 15 分钟区间起点，只接受 `00:00` 到 `23:45` 的 15 分钟对齐值；`05:00` 表示 `[05:00, 05:15)`。
- `selected_slot_start` 等于被选区间起点；`as_of = selected_slot_start + 15 min`，二者均为带时区的 ISO 8601 时间戳。
- 基础 `timeline` 恒为 96 个 15 分钟点，不得加入用于图形封口的第 97 点，也不得返回 95 或 97 点。
- `day_status` 只能为 `HISTORY`、`TODAY`、`FUTURE`；`selection_source` 与每个时间线点的 `source` 只能为 `ACTUAL_EXECUTION` 或 `FORECAST_PLAN`。
- 历史已发生数据使用实测遥测与执行回放，来源标记为 `ACTUAL_EXECUTION`；未来或未发生区间使用预测与已发布 MILP 计划，来源标记为 `FORECAST_PLAN`。
- 今日视图按后端 Clock 切分已发生和未发生区间；前端不得用浏览器时间自行切分，也不得把预测值标记成实测值。
- `snapshot` 是截至 `as_of` 的后端权威聚合，包含累计电量、光伏去向、指标、能流、光伏状态和储能状态；前端只展示这些字段，不复算权威能量、收益或能量平衡。
- 缺少完整预测、已发布计划或执行回放时，返回 `availability.available=false` 与可读 `reason`；不可用时 `snapshot=null`，前端显示空态，不用展示假设填充。

### 5.2.3 接入点契约（真实数据入口）

这两组接口是使用方接入真实电价与真实园区数据的唯一入口，行为已由契约测试锁定。

**`POST /tariffs`**

```json
{
  "id": "tariff_real_2026",
  "park_id": "park_demo_001",
  "name": "某园区实际执行电价 2026",
  "export_price_yuan_per_kwh": 0.41,
  "effective_from": "2026-09-01",
  "periods": [
    {"label": "VALLEY", "start_time": "22:00:00", "end_time": "08:00:00", "price_yuan_per_kwh": 0.29},
    {"label": "FLAT",   "start_time": "08:00:00", "end_time": "18:00:00", "price_yuan_per_kwh": 0.71},
    {"label": "SHARP",  "start_time": "18:00:00", "end_time": "22:00:00", "price_yuan_per_kwh": 1.48}
  ]
}
```

- 时段未覆盖全天 → `422`
- 方案 ID 重复 → `409`（方案不可覆盖）
- 成功 → `201`，返回 `is_demo=false`、`source="API"`，并自动截止上一版本

**`POST /telemetry:batch-ingest`**

```json
{
  "source": "EMS",
  "points": [
    {"external_code": "EMS.PARK.LOAD.TOTAL", "ts": "2026-08-05T00:00:00+02:00", "value": 1200.5},
    {"point_id": "mp_storage_soc",           "ts": "2026-08-05T00:00:00+02:00", "value": 50.0, "quality": "GOOD"}
  ]
}
```

- `point_id` 与 `external_code` 二选一；未登记的测点整点拒绝并返回原因，**不自动建点**
- naive 时间戳整点拒绝
- 同一 `(point_id, ts)` 重复提交执行 upsert，不产生重复行
- 携带 `Idempotency-Key` 时重复提交直接返回首次结果（`is_replay=true`）
- 单批次上限 20,000 点；查询跨度上限 `telemetry_max_span_days`（默认 90 天）
- `received_at` 取自**仿真时钟**，`ts` 按存储约定转 UTC 落库

### 5.3 优化请求示例

```json
{
  "park_id": "park_demo_001",
  "mode": "DAY_AHEAD",
  "start_time": "2026-08-05T00:00:00+02:00",
  "interval_minutes": 15,
  "forecast_run_ids": {
    "load": "fc_load_001",
    "pv": "fc_pv_001"
  },
  "tariff_plan_id": "tariff_2026_summer",
  "objective_profile": "STAGE_1_ARBITRAGE",
  "parameter_version": "opt-param-v1",
  "initial_soc_percent": 50.0,
  "terminal_soc_policy": "EQUAL_INITIAL",
  "terminal_soc_tolerance_percent": 5.0,
  "grid_import_cap_kw": null,
  "demand_price_yuan_per_kw_day": null,
  "dr_start_time": null,
  "dr_end_time": null,
  "dr_max_kw": null,
  "dr_energy_kwh": null,
  "dr_execution_cost_yuan_per_kwh": null,
  "storage_capacity_kwh": null,
  "storage_soc_min_percent": null,
  "storage_soc_max_percent": null,
  "storage_eta_charge": null,
  "storage_eta_discharge": null
}
```

策略页可在创建优化任务时提供上述 `storage_*` 可选覆盖项；它们只进入本次
不可变 Snapshot，不修改园区设备主数据，也不覆盖历史计划。未提供时，使用园区当前生效的储能规格。
所有策略均固定使用 `terminal_soc_policy=EQUAL_INITIAL`，期末 SOC 回到本次初始 SOC。

策略参数校验：

- `DEMAND_CAPACITY_CONTROL`：至少设置购电峰值上限或需量价格，且不得携带 DR 参数。
- `DEMAND_RESPONSE`：必须完整设置 DR 起止时间、最大响应功率、目标电量与执行成本，且不得携带需量/容量参数。
- `COMPREHENSIVE_VALUE`：必须同时设置购电峰值上限、需量价格和完整 DR 参数。
- DR 目标电量不得超过响应时段可提供的最大电量。

`objective_profile` 可选值：

| 值 | 含义 | 当前实现方式 |
|---|---|---|
| `STAGE_1_ARBITRAGE` | 阶段一峰谷套利 | 仅以电费、上网收益、储能衰减成本为目标 |
| `ECONOMIC_OPTIMAL` | 经济最优 | 与峰谷套利同口径，作为策略切换的显式经济基线 |
| `DEMAND_CAPACITY_CONTROL` | 需量与容量控制 | 可叠加购电容量上限 `grid_import_cap_kw` 与需量价格 `demand_price_yuan_per_kw_day` |
| `DEMAND_RESPONSE` | 需求响应 | 在 DR 窗口内满足 `dr_energy_kwh`，并计入执行成本 |
| `COMPREHENSIVE_VALUE` | 综合评估 | 统一考虑电费、需量/容量、DR、弃光与风险约束 |

> 上述后四类来自 `docs/dynamic-dispatch-experiments` 的策略约束，当前作为可选实验策略进入后端；
> 阶段一主验收仍以 `STAGE_1_ARBITRAGE` 为准。

**`PUT /parks/{park_id}/device-parameters`**

```json
{
  "storage_spec": {
    "asset_id": "asset_storage_001",
    "capacity_kwh": 4000.0,
    "soc_min_percent": 10.0,
    "soc_max_percent": 90.0,
    "eta_charge": 0.95,
    "eta_discharge": 0.95,
    "max_charge_kw": 1000.0,
    "max_discharge_kw": 1000.0,
    "degradation_cost_per_kwh": 0.02
  },
  "grid_connection": {
    "id": "grid_demo_001",
    "park_id": "park_demo_001",
    "capacity_kw": 6000.0,
    "export_limit_kw": 0.0
  },
  "effective_from": "2026-08-19T00:00:00+08:00"
}
```

- Each save appends a complete immutable version. Resolution uses the latest version effective at the optimization horizon; legacy values are used until the first version exists.
- Capacity and power must be positive; SOC minimum must be below maximum; both efficiencies must be in `(0, 1]`; export limit cannot exceed grid capacity.
- Omitting `effective_from` uses the unified simulation Clock. The strategy page saves a revision for future plans.
- Existing optimization runs keep their immutable snapshots and are not rerun automatically. Historical comparison requires an explicit new optimization run, which produces a new plan version.

The strategy page separates long-lived **device parameters** from daily **strategy configuration**. Device parameters are the source of capacity, SOC range, efficiency, power, and grid limits; strategy configuration does not submit those fields.

### 5.3.1 执行承诺与需求响应基线

日前优化快照中的执行承诺使用以下结构：

```text
ExecutionCommitments
- grid_import_cap_kw: number | null
- demand_response: DemandResponseCommitment | null
- reserve_soc_percent: number | null
- terminal_soc_target_percent: number
- terminal_soc_tolerance_percent: number = 5.0

DemandResponseCommitment
- start_time: "HH:MM"
- end_time: "HH:MM"
- baseline_grid_import_kw: number[96]
- required_reduction_kw: number > 0
- baseline_source: EXTERNAL | REFERENCE_PLAN
- reference_plan_id: string | null
```

- 日末 SOC 的目标区间为日初 SOC 的 `±5` 个百分点；字段单位为百分点，不是比例。
- 执行层以日前储能调度功率 `P_plan` 作为第四层的唯一跟随基准；实际负荷/光伏偏差默认由电网吸收，不主动修正储能功率。
- 日前计划并网功率和实际并网功率仍需持久化，用于执行偏差审计和页面对比，但不参与储能功率请求计算。
- 储能只有在物理安全、明确业务承诺或期末 SOC 可达性要求下，才允许偏离 `P_plan`。
- `baseline_grid_import_kw` 必须恰为同一计划日期连续 96 个 15 分钟点的购电功率，所有值不小于 0。
- `EXTERNAL` 表示由外部 DR 平台确认的基线，必须携带完整 `baseline_grid_import_kw`，且不得携带 `reference_plan_id`。
- `REFERENCE_PLAN` 表示由独立的无 DR 承诺参考计划提供基线，必须携带 `reference_plan_id`；参考计划的可用性和 96 点基线解析由后续持久化流程完成。
- 优化请求配置 DR 时，必须显式提供 `dr_baseline_source`：`EXTERNAL` 同时提供 `dr_baseline_grid_import_kw`，`REFERENCE_PLAN` 同时提供 `dr_reference_plan_id`。服务端不得回退使用本次最终计划的 `grid_import_kw`，避免重复扣减。
- `ExecutionCommitments` 是优化输入快照的一部分。已发布计划的快照不可变；后续配置或参考计划变化不会覆盖历史快照。
- `dr_max_kw` 在执行承诺中表示每个 DR 时段的最低削减功率（`required_reduction_kw`）；`dr_energy_kwh` 仍是日前优化的总响应电量约束。
- 只有创建时显式设置 `is_dr_reference=true` 且自身没有 DR 承诺的计划，才能作为 `REFERENCE_PLAN` 的基线来源；服务端在创建新快照时复制其 96 点购电功率，不会重算或覆盖参考计划。

### 5.4 优化结果示例

```json
{
  "request_id": "req_abc",
  "data": {
    "run_id": "opt_001",
    "snapshot_id": "snap_20260805_001",
    "plan_id": "plan_001",
    "status": "OPTIMAL",
    "solver": "HiGHS",
    "gap": 0.0,
    "solve_seconds": 2.13,
    "summary": {
      "baseline_cost_yuan": 28600.00,
      "optimized_cost_yuan": 26320.00,
      "dr_execution_cost_yuan": 0.00,
      "gross_benefit_yuan": 2280.00,
      "degradation_cost_yuan": 420.00,
      "net_benefit_yuan": 1860.00,
      "throughput_kwh": 6800.00,
      "equivalent_cycles": 1.06
    },
    "points": [
      {
        "time": "2026-08-05T18:00:00+02:00",
        "charge_kw": 0,
        "discharge_kw": 600,
        "storage_power_kw": 600,
        "planned_soc_percent": 62.0,
        "grid_import_kw": 3200,
        "grid_export_kw": 0,
        "reason_codes": ["HIGH_PRICE_DISCHARGE"],
        "marginal_benefit_yuan": 125.00
      }
    ]
  },
  "error": null
}
```

**`points` 必须恰好 96 条，时间连续无重复无缺失。**

---

## 6. 优化模型契约

### 6.1 变量（每时点 t，t = 1..96）

| 符号 | 含义 | 域 |
|---|---|---|
| $P^{grid}_t$ | 购电功率 | $[0, C_{trafo}]$ |
| $P^{exp}_t$ | 上网功率 | $[0, L_{exp}]$ |
| $P^{ch}_t$ | 充电功率 | $[0, P^{ch,limit}_t]$ |
| $P^{dis}_t$ | 放电功率 | $[0, P^{dis,limit}_t]$ |
| $E_t$ | 储能电量 | $[E_{min}, E_{max}]$ |
| $u^{ch}_t,u^{dis}_t,u^{idle}_t$ | 充电、放电、待机状态 | $\{0,1\}$ |
| $s^{ch}_t,s^{dis}_t$ | 充电、放电启动指示 | $\{0,1\}$ |

### 6.2 约束

功率平衡：

$$P^{grid}_t + P^{pv}_t + P^{dis}_t = P^{load}_t + P^{ch}_t + P^{exp}_t$$

SOC 演化：

$$E_t = E_{t-1} + \eta_{ch} P^{ch}_t \Delta t - \frac{P^{dis}_t \Delta t}{\eta_{dis}}$$

日前 PCS 可调上限与可用能力共同决定每时点上限（$r$ 为 `dispatch_reserve_ratio`）：

$$P^{ch,DA}_{max}=P^{ch,rated}_{max}(1-r), \qquad P^{dis,DA}_{max}=P^{dis,rated}_{max}(1-r)$$

$$P^{ch,limit}_t=\min(P^{ch,DA}_{max}, available^{ch}_t), \qquad P^{dis,limit}_t=\min(P^{dis,DA}_{max}, available^{dis}_t)$$

三态互斥、最低调度功率与启动识别：

$$u^{ch}_t+u^{dis}_t+u^{idle}_t=1$$

$$P^{ch,min}u^{ch}_t\le P^{ch}_t\le P^{ch,limit}_t u^{ch}_t$$

$$P^{dis,min}u^{dis}_t\le P^{dis}_t\le P^{dis,limit}_t u^{dis}_t$$

$$s^{x}_0=u^{x}_0, \qquad s^{x}_t=\max(0,u^{x}_t-u^{x}_{t-1}),\quad x\in\{ch,dis\}$$

其中 `min_charge_kw`、`min_discharge_kw` 是可设为 0 的最小调度功率，不是固定 PCS 物理参数；$r=0$ 时日前额定上限不降额。

期末 SOC：

$$|E_{96} - E_0| \le \varepsilon \cdot E_{cap}, \quad \varepsilon = 0.01$$

其余：SOC 上下限、变压器容量、上网限值、故障时段功率为 0。

### 6.3 目标函数与可选策略

$$\min \sum_t \left( c_t P^{grid}_t \Delta t - c^{exp} P^{exp}_t \Delta t \right) + c^{deg} \sum_t \left( P^{ch}_t + P^{dis}_t \right) \Delta t + c^{ch,start}\sum_t s^{ch}_t + c^{dis,start}\sum_t s^{dis}_t$$

其中 $c_t$ 为分时电价，$c^{exp}$ 为上网电价，$c^{deg}$ 为单位吞吐衰减成本。方向启动成本未单独配置时，向后兼容地使用 `storage_switch_cost_yuan_per_transition` 作为两类启动成本。

可选策略在同一个 MILP 模型上增加目标项或约束：

| 策略 | 目标项/约束 |
|---|---|
| `ECONOMIC_OPTIMAL` | 与基础目标函数一致，作为经济收益最大化基线 |
| `DEMAND_CAPACITY_CONTROL` | 增加 `P^{grid}_t <= grid_import_cap_kw`；可增加 `demand_price_yuan_per_kw_day * max_t(P^{grid}_t)` |
| `DEMAND_RESPONSE` | 增加 DR 变量 `dr_kw`、窗口上限、总执行电量约束，并将 DR 执行成本计入优化后成本 |
| `COMPREHENSIVE_VALUE` | 组合电费、需量/容量、DR 执行成本、弃光可行性约束 |

### 6.4 基线定义

**无储能基线**：令 $P^{ch}_t = P^{dis}_t = 0$，其余同口径计算购电成本与上网收益。
所有收益声明必须以此为锚。

---

## 6.5 阶段二日内滚动优化契约

日前 `DispatchPlan` 继续固定为 96 个 15 分钟点，发布后不可覆盖。日内滚动结果使用独立的
`IntradayOptimizationRun` 和 `IntradayDispatchProposalPoint`，仅关联 `base_plan_id`，不得写入
`dispatch_points` 或改变日前计划版本。

```text
actual telemetry available to a run: ts < data_cutoff_time
proposal timestamps: issue_time <= ts < next local midnight
unique effective run key: (park_id, issue_time)
request source: INTRADAY_MILP | DAY_AHEAD_FALLBACK
storage state: CHARGE | DISCHARGE | IDLE
```

`IntradaySnapshotContent` 冻结基础日前计划、当前 SOC、上一实际状态、剩余时段短期负荷/光伏预测、
可用功率、日前参考轨迹、执行承诺和参数版本。`issue_time`、`data_cutoff_time` 与首个提案时点相同；
所有实测输入严格早于截止时刻。短期预测、快照、运行和提案均只增不改。

滚动首点是 `requested_storage_kw`，仍须经过执行控制器。控制器输出的最终命令与区间结束后取得的
真实执行证据分开存储，预测值不得写入实测字段。日前功率是软参考；物理边界、期末 SOC 和显式
执行承诺为硬约束。日前偏差惩罚仅为优化器参数，不进入财务收益。

新增接口：

| 方法 | 路径 | 用途 | 权限 |
|---|---|---|---|
| POST | `/workflows/intraday:run` | 对当前或指定 15 分钟时点运行一次幂等滚动优化 | dispatcher |
| POST | `/workflows/intraday/run` | 同上，无冒号别名 | dispatcher |
| GET | `/intraday-runs` | 查询滚动运行列表 | viewer |
| GET | `/intraday-runs/{id}` | 查询滚动快照摘要、状态、回退原因和剩余提案 | viewer |

## 7. 契约变更流程

任何字段/单位/符号/枚举变更：

1. 在 `07-MAINTENANCE_LOG.md` 提出变更条目（背景、影响面）
2. 修改本文件
3. 更新 OpenAPI 与生成的 TS 类型
4. 更新或新增契约测试
5. 说明对历史数据与历史计划的兼容处理
6. 产品 + 算法 + 前后端确认
7. 合并，并在 `07` 登记完成

**跳过流程直接改代码 = 返工。**
