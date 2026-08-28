# 02 · 系统架构（阶段一）

> 前后端分层、模块化单体、仿真时钟、未来拆分方式

---

## 1. 架构选型

**模块化单体 + 独立算法进程。**

理由：阶段一只有 1 个园区、96 点、单储能，数据量与并发量都极小。
微服务在此规模下只会带来分布式事务、跨服务调试和部署复杂度，没有任何收益。

拆分的**触发条件**（满足任一项才考虑，且需在 `07` 记录决策）：

- 多园区并发优化导致算法进程持续饱和
- 算法迭代节奏与业务 API 发布节奏冲突
- 团队规模超过两个独立小组

---

## 2. 逻辑分层

```text
┌────────────────────────────────────────────────────────┐
│ 展示层  Web (React)                                     │
│ 只渲染与格式化，不计算权威数值                            │
├────────────────────────────────────────────────────────┤
│ 业务层  API (FastAPI)                                   │
│ 编排 · 权限 · 审计 · 持久化 · 快照冻结                    │
├────────────────────────────────────────────────────────┤
│ 算法层  Forecasting / Optimizer（独立进程）              │
│ 纯函数式：快照进，结果出，不读业务状态                     │
├────────────────────────────────────────────────────────┤
│ 数据层  PostgreSQL+TimescaleDB · Redis · MinIO          │
├────────────────────────────────────────────────────────┤
│ 接入层  Simulator（阶段一唯一数据源）                     │
│ 外部字段止步于此，经 normalize() 转为领域模型             │
└────────────────────────────────────────────────────────┘
```

### 跨层禁令

- 展示层 **不得**直连数据库或时序库
- 算法层 **不得**查询业务表；所有输入通过 `Snapshot` 传入
- 接入层 **不得**把外部字段名、单位、符号直接透传上层
- 业务层 **不得**内嵌优化建模逻辑

---

## 3. 模块划分

```text
platform/
├─ apps/
│  ├─ web/                     React + TS + Vite
│  ├─ api/src/energy_api/      FastAPI 模块化单体
│  │  ├─ modules/
│  │  │  ├─ park/              园区、设备、测点主数据
│  │  │  ├─ telemetry/         时序读写与质量码
│  │  │  ├─ tariff/            电价方案
│  │  │  ├─ forecast/          预测任务编排（不含模型）
│  │  │  ├─ optimization/      优化任务编排（不含建模）
│  │  │  ├─ plan/              计划、版本、发布、执行对比
│  │  │  ├─ benefit/           收益核算
│  │  │  ├─ scenario/          场景管理
│  │  │  ├─ simulation/        仿真执行器 + 仿真时钟接口
│  │  │  └─ health/            健康检查
│  │  ├─ seed/                 默认园区与演示电价
│  │  ├─ deps.py               依赖注入（Clock 在此集中构造）
│  │  └─ response.py           统一响应封装
│  ├─ simulator/src/energy_simulator/
│  ├─ forecasting/src/energy_forecasting/
│  └─ optimizer/src/energy_optimizer/
├─ packages/
│  ├─ platform-core/src/energy_core/   Clock、settings、logging、errors、timegrid
│  ├─ domain-models/src/energy_domain/ 领域模型（唯一真相源）
│  └─ ui-components/                   图表与大屏组件
├─ scripts/                    红线检查等工程脚本
├─ migrations/                 Alembic
├─ tests/                      unit / contract / algorithm / integration / e2e
├─ deploy/                     docker-compose、env 模板
├─ docs/                       本目录
└─ sample-data/                默认园区、场景配置、黄金样例
```

Python 包统一 src 布局，由 uv workspace 管理（见 `07` ADR-006）。
`energy_core` 独立于 `energy_api`，因为算法进程同样需要 Clock 与错误分层，
而算法层禁止依赖业务层。

**模块内聚原则**：`modules/` 下每个模块自带 router / service / repository / schema。
模块之间只能通过 service 层公开函数调用，**禁止**跨模块直接操作对方的表。

---

## 4. 仿真时钟（阶段一核心机制）

### 4.1 为什么必须有

阶段一验收要求"7 个仿真日连续运行"，阶段二要求 30 个。
若按真实时间推进，仅验收就要吃掉数周日历时间，排期必然失败。

### 4.2 接口

```python
class Clock(Protocol):
    def now(self) -> datetime: ...  # 带时区，Asia/Shanghai
    def sleep_until(self, t: datetime) -> None: ...


class RealClock(Clock): ...  # 生产/联调


class FixedClock(Clock): ...  # 单元测试，时间不动


class SimulationClock(Clock):  # 演示与验收
    """按 speed 倍速推进；speed=0 表示手动步进。"""

    def advance(self, delta: timedelta) -> None: ...
    def step_interval(self) -> None: ...  # 前进一个 15 分钟时点
```

### 4.3 使用规则

- `Clock` 通过依赖注入提供，**禁止**任何业务/算法/任务代码直接调用 `datetime.now()`。
  CI 中加静态检查：除 `core/clock.py` 外出现 `datetime.now(` 即失败。
- 仿真时钟状态持久化（当前仿真时间、倍速、运行/暂停），重启后可恢复。
- 时钟状态通过 `GET /simulation/clock` 暴露，前端顶栏必须展示。
- 时序数据写入用**仿真时间**作为 `ts`，`received_at` 用真实时间。二者都要存。

### 4.4 推进模式

| 模式 | 用途 | 说明 |
|---|---|---|
| `MANUAL` | 调试 | 手动点"下一个时点" |
| `SPEED_x` | 演示 | 1 仿真日 ≈ 数十秒 |
| `BATCH` | 验收/回归 | 尽快跑完 N 天，不做 UI 推送 |

---

## 5. 关键数据流

```text
Scenario(参数+种子)
   └→ Simulator 生成气象/负荷/光伏/电价
        └→ telemetry 表（带 quality、source、received_at）
             └→ 特征生成
                  └→ ForecastRun → forecast_point (P50)
                       └→ Snapshot 冻结（预测+电价+设备能力+初始SOC）
                            └→ OptimizationRun (MILP)
                                 └→ DispatchPlan (96 × dispatch_point)
                                      └→ 约束校验器（独立于求解器复算）
                                           └→ 发布 PUBLISHED_SIMULATION
                                      └→ 仿真执行器逐点推进 SOC
                                                     └→ execution_point
                                                          └→ 日终收益核算 benefit_result
```

阶段二日内滚动优化在已发布日前计划和执行控制器之间增加一层：日前计划保持冻结，
每个 15 分钟边界以当前状态和仅含历史前缀的短期预测生成独立的剩余日提案，只将首点请求
交给执行控制器。滚动快照、运行和提案均只增不改，绝不覆盖 `DispatchPlan`。

### 5.1 Snapshot 冻结时机

在调用优化器**之前**，业务层把全部输入序列化为不可变快照并落库/落对象存储，
返回 `snapshot_id`。优化器只接受 `snapshot_id` 对应的内容，不再回查数据库。

这样做的收益：任何历史计划都能用同一份输入重算，出现分歧时可定位是输入变了还是代码变了。

### 5.2 约束校验器必须独立

校验器**不复用**建模代码，独立按物理公式复算 SOC 演化、能量平衡、功率上下限、充放互斥。
求解器返回的解必须通过校验器才能落库。二者用同一套代码 = 校验形同虚设。

---

## 6. 任务编排

| 任务 | 触发 | 说明 |
|---|---|---|
| `generate_history` | 手动 | 生成 365 天历史数据 |
| `daily_forecast` | 仿真日 23:00 | 生成次日负荷/光伏预测 |
| `day_ahead_optimize` | 仿真日 23:15 | 冻结快照 → 求解 → 校验 → 存计划 |
| `advance_simulation` | 每仿真 15 分钟 | 推进执行器，写 execution_point |
| `intraday_rolling_tick` | 每仿真 15 分钟 | 先结算已完成区间，再以 `ts < data_cutoff_time` 的实测前缀生成剩余日短期预测和滚动提案 |
| `daily_review` | 仿真日 23:55 | 计算基线成本、优化成本、收益 |

任务队列用 Redis + Arq。所有任务：
幂等（同一 `(task, sim_date)` 重复触发不产生重复结果）、可重试、失败可查询、耗时上报。

**任务的时间基准是仿真时钟**，不是 cron 的真实时间。

---

## 7. 前端架构

```text
apps/web/src/
├─ pages/            dashboard / dispatch / forecast / scenario / review / settings
├─ features/         按业务域组织的容器组件与 hooks
├─ components/       通用 UI
├─ charts/           ECharts 封装（统一时间轴、联动、主题）
├─ api/              基于 OpenAPI 生成的类型化客户端
├─ stores/           轻量状态（Zustand），含仿真时钟状态
└─ theme/            大屏主题与管理页主题
```

规则：

- API 类型**由 OpenAPI 自动生成**，禁止手写接口类型
- 单位换算与数值格式化集中在一处，禁止各页面自行 `toFixed`
- 图表组件不承担业务判断，只接收已经算好的数据
- 实时更新用 SSE（阶段一并发极低，不引入 WebSocket 复杂度）

---

## 8. 非功能要求

| 类别 | 阶段一要求 |
|---|---|
| 性能 | 首屏 < 3 s；普通 API P95 < 500 ms；96 点求解 < 10 s |
| 可用性 | 演示环境月可用 ≥ 99.5%；任务失败可重试 |
| 安全 | HTTPS、JWT、RBAC（viewer/dispatcher/algorithm_engineer/operator/admin）、接口限流、操作审计、密钥不入库不入仓 |
| 可观测 | 结构化日志带 `trace_id`；上报任务耗时、求解状态与 gap、数据延迟、预测误差 |
| 可追溯 | 每个结果关联 snapshot / model_version / param_version / git_sha |
| 可恢复 | 数据库每日备份；模型产物与场景配置版本化 |

### 8.1 安全要点

- `POST /telemetry:batch-ingest` 必须鉴权 + 限流 + 请求体大小限制，且校验测点归属
- 所有查询参数化，禁止字符串拼 SQL
- 时序查询强制最大跨度限制，防止一次拉全表
- 审计日志记录：谁、何时（真实时间 + 仿真时间）、对哪个对象、做了什么、结果如何

---

## 9. 部署

| 环境 | 形态 |
|---|---|
| 开发 | Docker Compose 单节点，全组件 |
| 测试 | 与生产同构，独立数据库与对象存储 |
| 演示 | 容器化 + 反向代理统一入口，数据库定期备份 |

算法进程与 API 进程隔离，避免训练或求解阻塞在线请求。
所有配置经环境变量或配置文件注入。

Kubernetes 在阶段一**不引入**。

---

## 10. 演进路径

| 触发条件 | 动作 |
|---|---|
| 多园区并发优化 | 拆出独立 optimizer 服务，前置任务队列 |
| 高频设备数据接入 | 接入层前置消息队列，时序表加聚合层 |
| 前端团队独立 | 固化 OpenAPI 契约，前后端独立发版 |
| 真实数据接入 | 新增 Provider 实现，**不改上层任何代码**（见 `04`） |

演进的前提：`03` 定义的契约保持稳定。**契约稳定是架构可演进的唯一保证。**
