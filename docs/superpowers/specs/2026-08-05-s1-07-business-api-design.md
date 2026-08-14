# S1-07 业务 API 补完整设计规格

## 目标

补齐阶段一业务 API 小闭环，让预测结果可以进入优化任务，生成可追溯的输入快照、优化运行、96 点计划和收益结果，并为驾驶舱提供只读聚合接口。

## 范围

### 第一小闭环：优化主链路

- `POST /api/v1/optimization/runs`
- `GET /api/v1/optimization/runs/{id}`
- `GET /api/v1/dispatch-plans/{id}`
- `GET /api/v1/dispatch-plans`
- `POST /api/v1/dispatch-plans/{id}:publish`
- `POST /api/v1/dispatch-plans/{id}:recalculate`

### 第二小闭环：展示聚合

- `GET /api/v1/benefits/summary`
- `GET /api/v1/parks/{id}/overview`
- `GET /api/v1/parks/{id}/energy-flow`
- `GET /api/v1/assets`
- `PUT /api/v1/assets/{id}/availability`

## 非范围

- 不做滚动优化、需量管理、分位数预测、多储能、HVAC、生产负荷、需求响应。
- 不做真实设备控制下发；发布只代表进入 `PUBLISHED_SIMULATION` 状态。
- 不做阶段二告警、执行偏差、机会损失、月度收益。
- 不引入异步任务队列；S1-07 小闭环继续采用同步 API。

## 数据模型

新增表：

- `snapshots`
  - 保存不可变快照 JSON、checksum、created_at、sim_time。
- `optimization_runs`
  - 保存求解状态、solver、gap、耗时、代码版本、不可行诊断。
- `dispatch_plans`
  - 保存计划版本、状态、计划日、关联 run。
- `dispatch_points`
  - 保存 96 点计划，包含充电、放电、SOC、购电、上网、原因码、边际收益。
- `benefit_results`
  - 保存日收益口径结果。

新增表只追加，不覆盖已发布计划。重算必须生成新的 snapshot、optimization_run、dispatch_plan 版本。

## 输入快照组装

`POST /optimization/runs` 输入遵守 `docs/03` §5.3：

- `park_id`
- `mode = DAY_AHEAD`
- `start_time`
- `forecast_run_ids.load`
- `forecast_run_ids.pv`
- `tariff_plan_id`
- `initial_soc_percent`
- `objective_profile`
- `parameter_version`
- `terminal_soc_policy`
- `terminal_soc_tolerance_percent`

API 层读取：

- 负荷预测：`ForecastRepository.get_run_with_points(load_run_id)`
- 光伏预测：`ForecastRepository.get_run_with_points(pv_run_id)`
- 电价：`TariffRepository.get_plan(tariff_plan_id)`
- 主数据：`ParkRepository.get_storage_spec()` 与 `get_grid_connection()`

组装规则：

- 预测必须同一园区、同一天、同一 96 点网格。
- 负荷与光伏预测值只来自 forecast 表，不读 telemetry。
- 电价按 `TariffPlan.price_at(ts.time())` 展开为 96 点。
- `available_charge_kw` 与 `available_discharge_kw` 阶段一默认使用储能额定功率，后续资产能力接口可改变主数据能力。

## 优化与校验

API 调用 `energy_optimizer.solve_dispatch(snapshot_content)`。
求解结果必须先通过 S1-06 独立校验器，才允许落库。

失败处理：

- 输入缺失或预测不匹配：`422`
- 园区、预测、电价、计划不存在：`404`
- 求解不可行：返回 `status = INFEASIBLE`，保存 `optimization_run`，不生成可发布计划。

## 响应形态

`POST /optimization/runs` 返回：

- `run_id`
- `snapshot_id`
- `plan_id`
- `status`
- `solver`
- `gap`
- `solve_seconds`
- `summary`
- `points`

`GET /dispatch-plans/{id}` 返回完整计划：

- 计划元数据
- 96 点 `points`
- 收益摘要
- 求解摘要

`GET /dispatch-plans` 支持按 `park_id`、`plan_date` 查询，按版本倒序。

`POST /dispatch-plans/{id}:publish`：

- 仅允许 `VALIDATED` 计划发布为 `PUBLISHED_SIMULATION`
- 不产生任何真实控制指令
- 已发布计划再次发布保持幂等

`POST /dispatch-plans/{id}:recalculate`：

- 读取旧计划关联快照
- 合并请求中的参数覆盖项
- 新建 snapshot、optimization_run、dispatch_plan
- 新版本号 = 同园区同计划日最大版本 + 1

## 展示聚合接口

`GET /benefits/summary`：

- 阶段一仅支持 `period=today` 或指定 `date`
- 返回最近一条已验证或已发布计划的收益结果

`GET /parks/{id}/overview`：

- 返回仿真时间、最近 telemetry 当前值、最近计划、收益摘要、静态风险提示。
- 不计算权威收益，只读取已保存 benefit。

`GET /parks/{id}/energy-flow`：

- 从最近 telemetry 当前值派生支路显示。
- 只展示当前态，不写入任何时序或计划。

`GET /assets`：

- 返回主数据资产与储能/PV/并网能力。

`PUT /assets/{id}/availability`：

- 阶段一只支持更新储能可用充放电功率和状态。
- 不修改历史计划；后续重算才使用新能力。

## 测试要求

- 契约测试：创建优化任务后可查询 run、plan、列表、收益。
- 96 点完整性：响应 `points` 必须恰好 96 条且连续。
- 物理隔离：优化 API 不写 telemetry，不把预测写成实测。
- 版本追加：重算生成新版本，不覆盖旧计划。
- 发布语义：发布只改计划状态，不生成控制指令。
- 展示聚合：overview、energy-flow、assets、benefits 均能返回页面所需字段。
- 回归：`pytest`、`ruff check`、`mypy`、时钟红线、前端构建通过。

## 自检

- 无 `TODO`、`FIXME`、占位字段。
- 不修改 `docs/03` 已冻结字段名和枚举。
- 不引入阶段二/三资源。
- 不在算法或业务代码中直接读取系统时间。
