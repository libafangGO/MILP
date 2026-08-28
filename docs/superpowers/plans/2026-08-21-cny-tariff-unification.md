# 人民币电价口径统一 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将动态购电价格、计划快照、成本核算和策略页显示统一为人民币元/kWh。

**Architecture:** 动态电价适配层是唯一的外币换算边界：读取 ENTSO-E 的 EUR/MWh 后归一、平滑并换算为 CNY/kWh。下游只接收已换算的 96 点人民币价格；界面仅展示后端已计算的曲线和换算公式。

**Tech Stack:** Python、FastAPI、Pydantic、Pytest、React、TypeScript、Vitest。

**Spec:** `docs/superpowers/specs/2026-08-21-cny-tariff-unification-design.md`

## Global Constraints

- 时间粒度固定为 15 分钟、一天 96 点。
- 所有新购电价格字段均表示元/kWh，金额表示元。
- 不覆盖已发布计划、预测或快照；新口径仅用于新建版本。
- 前端不计算权威价格或收益，只展示后端结果。

---

### Task 1: 动态电价人民币换算

**Files:**
- Modify: `apps/simulator/src/energy_simulator/dynamic_tariff.py`
- Modify: `tests/contract/test_dynamic_tariff_contract.py`

**Interfaces:**
- Produces: `dynamic_tariff_curve(park_id, day)` 返回 `unit="CNY/kWh"` 及已换算的 96 点价格。

- [ ] **Step 1: Write the failing test**

```python
assert data["unit"] == "CNY/kWh"
assert data["points"][0]["price_yuan_per_kwh"] == pytest.approx(0.312975)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/contract/test_dynamic_tariff_contract.py -q`

- [ ] **Step 3: Write minimal implementation**

```python
EUR_TO_CNY_RATE = 7.80
prices_cny_per_kwh = [price * EUR_TO_CNY_RATE for price in prices_eur_per_kwh]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/contract/test_dynamic_tariff_contract.py -q`

### Task 2: 默认价格和契约说明

**Files:**
- Modify: `apps/api/src/energy_api/seed/default_park.py`
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md`
- Modify: `docs/08-BACKEND_API_DATA_TYPES.md`
- Modify: `docs/07-MAINTENANCE_LOG.md`

**Interfaces:**
- Produces: 默认购电、上网电价及 API 文档均明确为元/kWh。

- [ ] **Step 1: Write failing contract expectations for CNY unit**
- [ ] **Step 2: Update seed prices and documentation with the fixed 7.80 exchange-rate policy**
- [ ] **Step 3: Run tariff and workflow contract tests**

### Task 3: 策略页换算说明

**Files:**
- Modify: `apps/web/src/pages/StrategyPage.tsx`
- Modify: `apps/web/src/styles.css`
- Test: `apps/web/src/strategyConfig.test.ts`

**Interfaces:**
- Produces: 电价曲线卡片右端的只读说明 `ENTSO-E EUR/MWh ÷ 1000 × 7.80 = 元/kWh`。

- [ ] **Step 1: Write a failing component/source assertion for the formula**
- [ ] **Step 2: Add the read-only formula label using existing card typography**
- [ ] **Step 3: Run the focused frontend test and production build**

### Task 4: 完整验证

**Files:**
- Modify: `docs/07-MAINTENANCE_LOG.md`

- [ ] **Step 1: Run dynamic tariff, day-ahead workflow, optimizer and strategy-page tests**
- [ ] **Step 2: Run backend lint and frontend production build**
- [ ] **Step 3: Record completed change and exact verification commands in the maintenance log**
