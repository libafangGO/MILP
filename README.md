# 园区智慧能源预测与优化调度平台 · 阶段一

> 阶段一代号：**峰谷套利闭环（Stage-1 Arbitrage Loop）**
> 文档版本：V1.0　｜　基线日期：2026-08-04　｜　当前状态：**M1.4 页面集成小闭环推进中**

---

## 这是什么

面向工商业园区的能源调度决策平台。阶段一的唯一目标：

> 用一个**全模拟**的园区，跑通「预测 → 日前优化 → 仿真执行 → 收益复盘」完整闭环，
> 产出满足储能物理约束、**可解释**、经济上优于无储能基线的 96 点日前调度计划。

阶段一**不接真实设备、不下发控制指令、不做需量管理、不做滚动优化**。

---

## 当前状态

| 项 | 状态 |
|---|---|
| 需求与范围 | 已冻结（见 `00`） |
| 数据字典与 API 契约 | 已冻结，OpenAPI 随 API 自动产出（见 `03`） |
| 工程基座（S1-02） | ✅ uv workspace、Clock、日志、配置、CI、compose |
| 领域模型 | ✅ 已实现并有不变量测试 |
| 主数据与时序（S1-03） | ✅ ORM、Alembic 迁移、TimescaleDB hypertable、仓储、种子 |
| **真实数据接入点** | ✅ `/tariffs` 与 `/telemetry:batch-ingest` 已就绪，可直接接入 |
| 模拟器（S1-04） | 🟢 小闭环完成：项目内 CityLearn `baeda_3dem` CSV provider、9 类标准测点、短数据集循环复用至 365 天；ENTSO-E 等待 API token |
| 预测服务（S1-05） | 🟢 小闭环完成：负荷同类时刻基线、光伏物理换算、预测落库 |
| 优化引擎（S1-06） | 🟢 小闭环完成：MILP、独立校验器、无储能收益基线 |
| 业务 API（S1-07） | 🟢 小闭环完成：优化任务、计划、发布、重算、收益、概览、资产能力 |
| 三屏展示前端 | 🟢 已替换为 Smart Solar 视觉版（运行概览、能源协同、智能策略）并接入后端 API；旧三屏已归档 |
| 任务编排（S1-11） | 🟢 连续运行小闭环完成：多日场景 → 预测 → 优化 → 仿真发布 → 执行点 → 日复盘 |
| 测试与验收（S1-12） | 🟢 验收脚本小闭环完成：S01 7 日连续 + S02-S06 单日场景报告 |

工作包进度以 [docs/07-MAINTENANCE_LOG.md](docs/07-MAINTENANCE_LOG.md) 为准，本表不单独维护细节。

---

## 快速开始

前置：Python ≥ 3.12、Node ≥ 20、[uv](https://docs.astral.sh/uv/)、Docker。

```powershell
# 1. 起基础设施（端口 15432/16379/19000，避开本机常用端口）
docker compose -f deploy/docker-compose.yml up -d

# 2. 安装后端依赖并准备环境变量
uv sync
Copy-Item .env.example .env

# 3. 建库、迁移、写入默认园区与演示电价（幂等，可重复执行）
uv run python scripts/bootstrap.py

# 4. 准备项目内 CityLearn 数据集（默认 baeda_3dem，欧洲相关数据）
uv run python scripts/prepare_citylearn_dataset.py

# 5. 生成 2026 全年实时演示遥测（baeda_3dem 循环复用至全年）
uv run python scripts/prepare_realtime_2026_data.py

# 6. 跑测试与红线检查
uv run pytest
uv run python scripts/check_clock_usage.py
uv run ruff check .
uv run mypy

# 6.1 跑阶段一验收脚本（输出 JSON 报告）
uv run python scripts/run_stage1_acceptance.py --output .tmp/stage1_acceptance.json

# 7. 起 API（OpenAPI 文档在 http://127.0.0.1:8000/api/v1/docs）
uv run uvicorn energy_api.main:app --reload

# 8. 起前端（另开一个终端）
cd apps/web; npm install; npm run dev
```

### 已可用接口

| 接口 | 说明 |
|---|---|
| `GET /api/v1/health` | 健康检查，含当前仿真时间 |
| `GET /api/v1/simulation/clock` | 仿真时钟状态 |
| `POST /api/v1/simulation/clock:control` | 步进 / 倍速 / 暂停 / 重置 |
| `GET /api/v1/parks` | 园区列表 |
| `GET /api/v1/parks/{id}/configuration` | 园区、设备、储能规格、测点、生效电价 |
| `GET /api/v1/scenarios` | 内置/自定义场景列表 |
| `POST /api/v1/scenarios` | 基于内置场景复制自定义场景 |
| `POST /api/v1/scenarios/{id}:run` | 按固定种子生成模拟时序并写入 telemetry |
| `POST /api/v1/forecasts/runs` | 创建 96 点负荷/PV 基线预测 |
| `GET /api/v1/forecasts/runs/{id}` | 查询预测任务与 96 点结果 |
| `GET /api/v1/forecasts/runs` | 查询预测任务列表 |
| `POST /api/v1/optimization/runs` | 创建优化任务，生成快照、96 点计划与收益 |
| `GET /api/v1/optimization/runs/{id}` | 查询优化任务、计划与收益摘要 |
| `GET /api/v1/dispatch-plans/{id}` | 查询完整 96 点调度计划 |
| `GET /api/v1/dispatch-plans` | 按园区/日期查询计划版本列表 |
| `POST /api/v1/dispatch-plans/{id}:publish` | 发布至仿真执行状态，不下发真实控制 |
| `POST /api/v1/dispatch-plans/{id}:recalculate` | 重算并新增计划版本，不覆盖原计划 |
| `GET /api/v1/benefits/summary` | 查询最近计划的日收益摘要 |
| `GET /api/v1/parks/{id}/overview` | 驾驶舱当前态聚合 |
| `GET /api/v1/parks/{id}/energy-flow` | 当前能源流支路数据 |
| `GET /api/v1/assets` | 资产与能力列表 |
| `PUT /api/v1/assets/{id}/availability` | 更新储能可用功率与状态，历史计划不变 |
| `POST /api/v1/workflows/day-ahead:run` | 运行日前链路，支持连续多日生成并发布仿真计划 |
| `GET /api/v1/reviews/daily` | 查询日复盘，含计划、96 点执行点与收益 |
| `GET /api/v1/tariffs` `GET /api/v1/tariffs/current` | 电价方案查询 |
| **`POST /api/v1/tariffs`** | **写入真实分时电价** |
| `GET /api/v1/telemetry` | 时序查询 |
| **`POST /api/v1/telemetry:batch-ingest`** | **批量接入真实数据** |

### 接入真实数据

平台自带的演示电价标记为 `is_demo=true`，仅供跑通链路，**不是结算依据**。
接入自己的数据无需改代码：

```powershell
# 写入真实分时电价（时段须覆盖全天，方案只增不改）
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/tariffs" -Method Post `
  -ContentType 'application/json' -Body (Get-Content my-tariff.json -Raw)

# 接入真实历史数据（支持 external_code 映射，重复推送幂等）
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/telemetry:batch-ingest" -Method Post `
  -ContentType 'application/json' -Headers @{'Idempotency-Key'='batch-001'} `
  -Body (Get-Content my-telemetry.json -Raw)
```

契约细节见 [docs/03 §5.2.1](docs/03-DOMAIN_AND_API_CONTRACTS.md)。
测点的 `external_code` 在 `apps/api/src/energy_api/seed/default_park.py` 中配置。

### 已可用前端

`apps/web` 现为三张展示大屏（dev 端口 5196）：`#/overview` 运行概览、`#/energy` 能源协同、
`#/strategy` 智能策略。页面只读取后端 API 并做展示格式化，不在前端计算权威收益、
能量平衡或调度结果。旧版工作台与旧三屏分别保存在
`archive/frontend/apps-web-legacy-20260811` 与 `archive/frontend/apps-web-superseded-20260811`。

---

## 技术栈（阶段一冻结）

React + TypeScript + Vite + ECharts + Lucide ｜ Python FastAPI ｜ PostgreSQL + TimescaleDB ｜
Redis + Arq ｜ Pyomo + HiGHS ｜ pandas / scikit-learn ｜ MinIO ｜ Docker Compose

阶段一**不引入** Kafka、Kubernetes、微服务、图数据库、向量数据库。

---

## 仓库结构

```text
apps/
  api/          FastAPI 模块化单体（业务 API）
  simulator/    模拟数据生成器（S1-04）
  forecasting/  预测服务（S1-05）
  optimizer/    MILP 优化引擎（S1-06）
  web/          React 前端
packages/
  platform-core/  Clock、配置、日志、错误、时间网格
  domain-models/  领域模型（docs/03 的唯一真相源）
migrations/     Alembic 迁移
scripts/        bootstrap、红线检查等工程脚本
tests/          unit / contract / algorithm / integration / e2e
deploy/         docker-compose 等部署文件
docs/           阶段一文档体系
```

---

## 团队与排期

7—9 人跨职能团队，建议 12 周。里程碑 M1.1—M1.5 见 `00` 第 7 节。
**排期可调，里程碑退出条件不可调。**

---

## 文档索引

**任何人（含大模型）开始工作前，先读 [AGENTS.md](AGENTS.md)。**

| 文档 | 内容 | 什么时候读 |
|---|---|---|
| [AGENTS.md](AGENTS.md) | 大模型/新成员的第一入口，阅读顺序与硬性红线 | **最先读** |
| [docs/00-ENERGY_AI_PLATFORM_MASTER_SPEC.md](docs/00-ENERGY_AI_PLATFORM_MASTER_SPEC.md) | 产品定位、阶段一范围与非范围、核心架构原则 | 理解「做什么」 |
| [docs/01-PRODUCT_MODULES_AND_PAGES.md](docs/01-PRODUCT_MODULES_AND_PAGES.md) | 模块职责、页面结构、页面流转 | 做前端/产品 |
| [docs/02-SYSTEM_ARCHITECTURE.md](docs/02-SYSTEM_ARCHITECTURE.md) | 分层、模块化单体、仿真时钟、未来拆分方式 | 做后端/架构 |
| [docs/03-DOMAIN_AND_API_CONTRACTS.md](docs/03-DOMAIN_AND_API_CONTRACTS.md) | 统一数据语言：TimeSeries、预测、计划、收益、接口 | **所有人必读** |
| [docs/04-MOCK_AND_DATA_STRATEGY.md](docs/04-MOCK_AND_DATA_STRATEGY.md) | Scenario、Mock Provider、Mock→Real 替换规则 | 做数据/模拟器 |
| [docs/05-AI_COPILOT_AND_AGENT_ARCHITECTURE.md](docs/05-AI_COPILOT_AND_AGENT_ARCHITECTURE.md) | Tool / Skill / Agent 关系与 AI 操作边界 | 做解释与问答能力 |
| [docs/06-DEVELOPMENT_RULES_AND_BOUNDARIES.md](docs/06-DEVELOPMENT_RULES_AND_BOUNDARIES.md) | 开发规则、禁止项、Definition of Done | **写代码前必读** |
| [docs/07-MAINTENANCE_LOG.md](docs/07-MAINTENANCE_LOG.md) | 架构决策记录、落地状态、维护记录模板 | 每次改动后更新 |

上位文档：[园区智慧能源预测与优化调度平台执行方案.md](园区智慧能源预测与优化调度平台执行方案.md)（三阶段总方案）。
**本目录文档与总方案冲突时，以本目录为准，并在 `07` 登记差异。**

---

## 阶段一交付判据（一句话版）

打开大屏，能在 30 秒内讲清楚：**园区现在什么状态 → 未来 24 小时怎么变 → 储能该怎么动 → 为什么这么动 → 比不装储能省多少钱**，且每个数字都能追溯到输入快照和模型版本。

