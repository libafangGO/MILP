# 历史日内闭环回放 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为截至 2026-08-26 的每日最新日前计划追加可追溯的 96 点日内优化和执行回放。

**Architecture:** 每个日内运行保留现有不可变提案；新增每轮对应的回放执行记录，下一轮从该记录恢复 SOC 和状态。批量服务按日期和时点顺序调用同一日内编排逻辑，不覆盖日前计划、遥测或旧执行记录。

**Tech Stack:** Python、FastAPI、SQLAlchemy、Alembic、Pyomo/HiGHS、PostgreSQL、pytest。

**Spec:** `docs/superpowers/specs/2026-08-27-historical-intraday-replay-design.md`

## Global Constraints

- 仅回放 2026-01-01 至 2026-08-26，每日仅最新已发布计划。
- 每天固定 96 个 15 分钟点；功率正放负充。
- 所有输入必须遵守 `ts < data_cutoff_time`，日前计划和原始证据只增不改。
- 批量可重复执行且不覆盖现有回放数据。

### Task 1: 追加回放执行持久化

**Files:** `migrations/versions/0013_intraday_replay_execution.py`、`apps/api/src/energy_api/db/models.py`、`apps/api/src/energy_api/repositories/intraday_repository.py`、`tests/unit/test_intraday_repository.py`

- [ ] 写入“同一日内运行只能追加一次回放执行记录”的失败测试。
- [ ] 新增运行关联的回放执行表、模型和仓储读写，并运行该测试。

### Task 2: 逐边界历史回放服务

**Files:** `apps/api/src/energy_api/services/intraday_orchestrator.py`、`apps/api/src/energy_api/services/historical_intraday_replay.py`、`tests/unit/test_historical_intraday_replay.py`

- [ ] 写入一个 4 点/96 点测试：下一轮 SOC 必须来自上一轮回放命令，而非旧日前执行记录，且未来遥测改变不影响同一截止时刻的结果。
- [ ] 实现顺序回放、回退控制器路径和每日 SOC/期末约束校验。
- [ ] 运行单元测试与现有日内优化测试。

### Task 3: 历史展示和批量命令

**Files:** `apps/api/src/energy_api/modules/dashboard/router.py`、`scripts/replay_intraday_history.py`、`tests/unit/test_intraday_dashboard.py`、`tests/integration/test_historical_intraday_replay.py`

- [ ] 写入历史策略视图优先使用回放执行功率及批量日期筛选的失败测试。
- [ ] 实现只读展示聚合、日期升序的幂等批量命令及 JSON 报告。
- [ ] 先在单日冒烟验证，再运行 2026-01-01 至 2026-08-26 的全量任务。

### Task 4: 验收与登记

**Files:** `docs/07-MAINTENANCE_LOG.md`

- [ ] 验证计划行数/校验和不变、每个成功日 96 轮、SOC 边界和无未来读取。
- [ ] 运行相关 pytest、ruff、前端构建，并记录批量报告位置、实际天数和失败项。
