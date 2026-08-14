# S1-11 连续运行与执行复盘设计规格

## 目标

在单日日前编排基础上，补齐阶段一验收需要的最小连续运行能力：连续生成多个仿真日计划，并把已发布计划按 96 点写入仿真执行点，支持按计划日查询计划 vs 实际与收益复盘。

## 范围

- 扩展 `POST /workflows/day-ahead:run`
  - 新增 `run_days`，缺省 1，支持 1—30。
  - 当 `run_days > 1` 时，从 `plan_date` 起连续运行多个自然日。
- 新增执行点持久化：
  - `execution_points`
  - 字段遵守 `docs/03` 的 `ExecutionPoint`
- 新增 API：
  - `GET /reviews/daily?park_id=...&day=YYYY-MM-DD`
- 最小执行语义：
  - 阶段一仿真执行点按已发布计划落库。
  - `actual_kw = planned_kw`
  - `actual_soc_percent = planned_soc_percent`
  - `status = ON_TRACK`
- 日终复盘语义：
  - 返回已发布计划、96 个执行点和该计划的收益结果。
  - 收益结果复用优化阶段已落库 `BenefitResult`，不重新计算收益。

## 非范围

- 不实现真实时间后台 scheduler。
- 不实现偏差注入、执行失败和机会损失。
- 不实现阶段二的滚动优化和计划生效管理。
- 不做周/月复盘。
- 不连接真实控制通道。

## 数据与物理边界

- 执行点来自已发布计划的 96 点计划值。
- 不修改 dispatch plan 数字。
- 不覆盖历史计划或执行点；同一 `(plan_id, ts)` 执行点 upsert 幂等。
- 前端和复盘 API 不重新计算权威收益。

## 验证

- 契约测试覆盖：
  - `run_days=7` 返回 7 个结果，全部已发布，点数均为 96。
  - 查询某日复盘返回 96 个执行点和收益摘要。
- 完整回归：`pytest`、`ruff`、`mypy`、时钟红线、前端构建。
