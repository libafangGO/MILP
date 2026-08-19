# 能源页历史回放与预测联动 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让能源页按历史日、今日或次日及选中的 15 分钟区间，统一展示后端权威的能源曲线和运行快照。

**Architecture:** 新增只读 `energy-day-view` 接口，后端在同一次请求中构建 96 点混合时间线和所选区间结束时的聚合快照。能源页只保存日期和选点状态，所有累计、流向、设备状态和来源标识均从该接口取得；现有概览、策略和展示汇总接口保持兼容。

**Tech Stack:** FastAPI、Pydantic、SQLAlchemy、pytest、React 18、TypeScript、ECharts、Vitest。

**Spec:** `docs/superpowers/specs/2026-08-19-energy-day-view-design.md`

## Global Constraints

- 仅实现阶段一的单园区、单储能、日 ahead 96 个 15 分钟点展示；不实现滚动优化、真实设备控制、V2G 或充电桩。
- 所有功率、SOC、计划值只来自遥测、ForecastRun、DispatchPlan 与 MILP 执行结果；前端不得计算权威收益或能量平衡。
- 所有业务时间通过注入的 `Clock` 取得；接口时间使用带偏移 ISO 8601，德国展示时区为 `Europe/Berlin`。
- 储能功率正值为放电、负值为充电；累计能量由后端按 `Δt = 0.25 h` 积分。
- 实测遥测与预测严格分离，预测不得写入遥测表或标为实测；缺少成对预测或计划时返回明确不可用状态。
- 基础时间线恒为 96 点，不混入策略页为图形封口使用的第 97 点。

---

## File Structure

- `docs/03-DOMAIN_AND_API_CONTRACTS.md`：登记 `energy-day-view` 接口、96 点与实测/预测来源规则。
- `apps/api/src/energy_api/modules/dashboard/service.py`：新增纯函数，负责 96 点时间线、快照累计和来源标识。
- `apps/api/src/energy_api/modules/dashboard/router.py`：定义 API 响应模型，加载遥测、预测、计划和执行数据。
- `apps/api/src/energy_api/repositories/forecast_repository.py`：增加按园区、目标和预测窗口选取最新可用 ForecastRun 的查询。
- `tests/unit/test_dashboard_energy_day_view.py`：覆盖纯聚合的区间结束边界、来源切换和累计。
- `tests/contract/test_business_api_contract.py`：覆盖历史、今日已发生、今日未来、次日、缺数据和 96 点接口契约。
- `apps/web/src/api/schema.ts` 与 `apps/web/src/api/types.ts`：更新 OpenAPI 类型和导出能源日视图类型。
- `apps/web/src/api/client.ts`：增加 `loadEnergyDayView(parkId, day, slot?)`。
- `apps/web/src/hooks/useEnergyDayView.ts`：隔离日期、选点、自动刷新和请求状态。
- `apps/web/src/pages/EnergyPage.tsx` 与 `apps/web/src/styles.css`：渲染日期选择、来源标签、可点击曲线及统一快照卡片。
- `apps/web/src/overview-panel-contract.test.ts`：增加能源页选点和刷新状态的前端契约测试。
- `docs/07-MAINTENANCE_LOG.md`：登记接口口径、交互规则和验证结果。

## Task 1: 冻结能源日视图契约与类型

**Files:**
- Modify: `docs/03-DOMAIN_AND_API_CONTRACTS.md:411-454`
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py:91-108`
- Modify: `apps/web/src/api/schema.ts`
- Modify: `apps/web/src/api/types.ts:1-128`
- Test: `tests/contract/test_business_api_contract.py`

**Interfaces:**
- Consumes: `DisplaySeriesPoint`、`DailyEnergyTotals`、`PvAllocation`、`DisplayIndicators`、`EnergyFlow`。
- Produces: `GET /parks/{park_id}/energy-day-view?day=YYYY-MM-DD&slot=HH:MM`，返回 `EnergyDayView`。

- [ ] **Step 1: 写失败的契约测试**

```python
def test_energy_day_view_contract_returns_96_slots_and_selection_metadata(client):
    response = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": "2026-08-19", "slot": "05:00"},
    )

    assert response.status_code == 200
    body = response.json()["data"]
    assert body["day_status"] == "TODAY"
    assert body["selected_slot_start"].endswith("05:00:00+02:00")
    assert body["as_of"].endswith("05:15:00+02:00")
    assert len(body["timeline"]) == 96
    assert body["interval_minutes"] == 15
```

- [ ] **Step 2: 确认测试失败**

Run: `uv run pytest tests/contract/test_business_api_contract.py::test_energy_day_view_contract_returns_96_slots_and_selection_metadata -q`

Expected: FAIL，路由尚未注册。

- [ ] **Step 3: 定义模型、查询参数和契约文档**

在 `router.py` 定义：

```python
class EnergyDayTimelinePoint(DisplaySeriesPoint):
    source: Literal["ACTUAL_EXECUTION", "FORECAST_PLAN"]

class EnergyDaySnapshot(BaseModel):
    energy: DailyEnergyTotals
    pv_allocation: PvAllocation
    indicators: DisplayIndicators
    flow: EnergyFlow
    pv_kw: float
    pv_status: str
    storage_power_kw: float
    storage_soc_percent: float
    storage_status: Literal["CHARGING", "DISCHARGING", "IDLE"]

class EnergyDayAvailability(BaseModel):
    available: bool
    reason: str | None = None

class EnergyDayView(BaseModel):
    park_id: str
    day: date
    today: date
    day_status: Literal["HISTORY", "TODAY", "FUTURE"]
    interval_minutes: int = 15
    selected_slot_start: datetime
    as_of: datetime
    selection_source: Literal["ACTUAL_EXECUTION", "FORECAST_PLAN"]
    timeline: list[EnergyDayTimelinePoint]
    snapshot: EnergyDaySnapshot | None
    availability: EnergyDayAvailability
```

在 `docs/03` 写明：`slot` 仅接受 `00:00` 至 `23:45` 的 15 分钟起点、`as_of = slot + 15 min`、时间线恒为 96 点，实测和预测不得混标。启动 API 后由 `/api/v1/openapi.json` 重新生成 `schema.ts`，并在 `types.ts` 导出 `EnergyDayView`。

- [ ] **Step 4: 校验类型**

Run: `npm --prefix apps/web run build`

Expected: PASS，新增类型不破坏现有页面。

- [ ] **Step 5: 提交**

```bash
git add docs/03-DOMAIN_AND_API_CONTRACTS.md apps/api/src/energy_api/modules/dashboard/router.py apps/web/src/api/schema.ts apps/web/src/api/types.ts tests/contract/test_business_api_contract.py
git commit -m "feat: define energy day view contract"
```

## Task 2: 实现 96 点时间线与快照聚合

**Files:**
- Modify: `apps/api/src/energy_api/modules/dashboard/service.py:1-190`
- Create: `tests/unit/test_dashboard_energy_day_view.py`

**Interfaces:**
- Consumes: 遥测/预测/计划的归一化时点值。
- Produces: `build_energy_day_view_timeline(grid, actual_by_ts, forecast_plan_by_ts, cutoff_index)` 和 `aggregate_energy_day_snapshot(timeline, selected_index, storage_capacity_kwh, peak_reduction_kw)`，不依赖数据库或 Clock。

- [ ] **Step 1: 写失败的纯函数测试**

```python
def test_today_timeline_switches_from_actual_to_forecast_after_clock() -> None:
    grid = day_grid(date(2026, 8, 19))
    timeline = build_energy_day_view_timeline(
        grid=grid,
        actual_by_ts={grid[0]: _display(load_kw=100.0)},
        forecast_plan_by_ts={grid[1]: _forecast_plan(load_kw=120.0, pv_kw=10.0, storage_power_kw=-20.0, soc_percent=51.0)},
        cutoff_index=1,
    )

    assert timeline[0].source == "ACTUAL_EXECUTION"
    assert timeline[0].load_kw == 100.0
    assert timeline[1].source == "FORECAST_PLAN"
    assert timeline[1].storage_power_kw == -20.0

def test_snapshot_includes_selected_interval() -> None:
    snapshot = aggregate_energy_day_snapshot(
        timeline=[_timeline("00:00", 100.0), _timeline("00:15", 200.0)],
        selected_index=1,
        storage_capacity_kwh=100.0,
        peak_reduction_kw=None,
    )

    assert snapshot.as_of == snapshot.selected_slot_start + timedelta(minutes=15)
    assert snapshot.energy.load_kwh == pytest.approx(75.0)
```

- [ ] **Step 2: 确认测试失败**

Run: `uv run pytest tests/unit/test_dashboard_energy_day_view.py -q`

Expected: FAIL，纯函数尚未定义。

- [ ] **Step 3: 最小实现**

在 `service.py` 新增归一化输入模型 `ForecastPlanValues` 以及：

```python
def build_energy_day_view_timeline(
    *,
    grid: list[datetime],
    actual_by_ts: dict[datetime, DisplaySeriesPoint],
    forecast_plan_by_ts: dict[datetime, ForecastPlanValues],
    cutoff_index: int,
) -> list[EnergyDayTimelinePoint]:
    return [
        _timeline_from_actual(ts, actual_by_ts[ts])
        if index < cutoff_index and ts in actual_by_ts
        else _timeline_from_forecast_plan(ts, forecast_plan_by_ts[ts])
        for index, ts in enumerate(grid)
    ]

def aggregate_energy_day_snapshot(
    *,
    timeline: list[EnergyDayTimelinePoint],
    selected_index: int,
    storage_capacity_kwh: float,
    peak_reduction_kw: float | None,
) -> EnergyDaySnapshotData:
    return _snapshot_from_window(
        selected_slot_start=timeline[selected_index].ts,
        points=timeline[: selected_index + 1],
        storage_capacity_kwh=storage_capacity_kwh,
        peak_reduction_kw=peak_reduction_kw,
    )
```

提取 `aggregate_day` 的积分、光伏去向和指标为共同的 `aggregate_series(points, storage_capacity_kwh, peak_reduction_kw)`，让旧汇总和新快照使用同一口径。预测电网功率只接收后端权威输入，不在前端或此函数中用相减推导。

- [ ] **Step 4: 验证单元测试**

Run: `uv run pytest tests/unit/test_dashboard_display_service.py tests/unit/test_dashboard_energy_day_view.py -q`

Expected: PASS，现有汇总不回归且选中 `00:15` 累计包含前两段。

- [ ] **Step 5: 提交**

```bash
git add apps/api/src/energy_api/modules/dashboard/service.py tests/unit/test_dashboard_energy_day_view.py
git commit -m "feat: build energy day timeline snapshots"
```

## Task 3: 接入预测、计划和 API 路由

**Files:**
- Modify: `apps/api/src/energy_api/repositories/forecast_repository.py:52-101`
- Modify: `apps/api/src/energy_api/modules/dashboard/router.py:287-343`
- Modify: `tests/contract/test_business_api_contract.py`
- Test: `tests/unit/test_dashboard_energy_flow.py`

**Interfaces:**
- Consumes: Task 1 的 `EnergyDayView`，Task 2 的纯函数、`TelemetryRepository.query`、`ExecutionRepository.list_by_plan`、`OptimizationRepository.latest_plan`。
- Produces: 工作中的 `GET /parks/{park_id}/energy-day-view`。无成对数据时返回 `availability.available = false` 与 `snapshot = null`。

- [ ] **Step 1: 写失败的日期/来源契约测试**

```python
@pytest.mark.parametrize(
    ("day", "slot", "expected_status", "expected_source"),
    [
        ("2026-08-18", "23:45", "HISTORY", "ACTUAL_EXECUTION"),
        ("2026-08-19", "00:00", "TODAY", "ACTUAL_EXECUTION"),
        ("2026-08-19", "12:00", "TODAY", "FORECAST_PLAN"),
        ("2026-08-20", "00:00", "FUTURE", "FORECAST_PLAN"),
    ],
)
def test_energy_day_view_uses_expected_source(client, day, slot, expected_status, expected_source):
    body = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": day, "slot": slot},
    ).json()["data"]

    assert body["day_status"] == expected_status
    assert body["selection_source"] == expected_source
    assert body["snapshot"] is not None

def test_energy_day_view_reports_missing_future_plan(client):
    body = client.get(
        "/api/v1/parks/park_demo_001/energy-day-view",
        params={"day": "2026-12-31", "slot": "00:00"},
    ).json()["data"]

    assert body["availability"]["available"] is False
    assert body["snapshot"] is None
```

- [ ] **Step 2: 确认测试失败**

Run: `uv run pytest tests/contract/test_business_api_contract.py -k energy_day_view -q`

Expected: FAIL，路由或来源规则不完整。

- [ ] **Step 3: 增加预测查询并实现路由**

在 `ForecastRepository` 增加：

```python
def latest_completed_run_for_window(
    self,
    *,
    park_id: str,
    target: ForecastTarget,
    horizon_start: datetime,
    horizon_end: datetime,
) -> tuple[ForecastRun, list[ForecastPoint]] | None:
    rows = self._session.scalars(
        select(ForecastRunRow)
        .where(
            ForecastRunRow.park_id == park_id,
            ForecastRunRow.target == target.value,
            ForecastRunRow.status == RunStatus.COMPLETED.value,
            ForecastRunRow.horizon_start <= to_storage(horizon_start),
            ForecastRunRow.horizon_end >= to_storage(horizon_end),
        )
        .order_by(ForecastRunRow.created_at.desc())
        .limit(1)
    ).first()
    return None if rows is None else (_to_run(rows), [_to_point(point) for point in rows.points])
```

它仅选择 `COMPLETED`、完整覆盖 24 小时窗口、创建时间最新的一个运行和其 96 点。路由流程固定为：

```python
@router.get("/parks/{park_id}/energy-day-view", response_model=Envelope[EnergyDayView])
def get_energy_day_view(
    park_id: str,
    request_id: RequestIdDep,
    session: SessionDep,
    clock: ClockDep,
    day: date = Query(description="能源日视图日期"),
    slot: str | None = Query(default=None, pattern=r"^([01]\d|2[0-3]):(00|15|30|45)$"),
) -> Envelope[EnergyDayView]:
    now = clock.now().astimezone(PARK_TIMEZONE)
    status = _day_status(day, now.date())
    grid = day_grid(day)
    selected_index = _selected_slot_index(slot, status, now, grid)
    inputs = _load_energy_day_inputs(session, park_id, day, status, now, grid)
    if inputs is None:
        return ok(request_id, _unavailable_energy_day_view(
            park_id=park_id, day=day, today=now.date(), status=status,
            selected_slot_start=grid[selected_index], reason="缺少完整预测或已发布计划",
        ))
    timeline = build_energy_day_view_timeline(
        grid=grid, actual_by_ts=inputs.actual_by_ts,
        forecast_plan_by_ts=inputs.forecast_plan_by_ts, cutoff_index=inputs.cutoff_index,
    )
    snapshot = aggregate_energy_day_snapshot(
        timeline=timeline, selected_index=selected_index,
        storage_capacity_kwh=inputs.storage_capacity_kwh,
        peak_reduction_kw=inputs.peak_reduction_kw,
    )
    return ok(request_id, _energy_day_view_response(
        park_id=park_id, day=day, today=now.date(), status=status,
        selected_index=selected_index, timeline=timeline, snapshot=snapshot,
    ))
```

今天的 `cutoff_index` 为 `count(ts < now)`，历史为 96，次日为 0。已发生储能点先通过 `_merge_execution_storage_points` 合并执行回放；未来储能来自同日发布计划。负荷/光伏预测和计划必须完整覆盖同一天 96 点，否则构造不可用响应。预测电网功率必须来自与计划同一输入快照保存的权威字段；没有该字段时先扩展后端计划投影，禁止由客户端推算。

- [ ] **Step 4: 验证 API**

Run: `uv run pytest tests/unit/test_dashboard_display_service.py tests/unit/test_dashboard_energy_day_view.py tests/unit/test_dashboard_energy_flow.py tests/contract/test_business_api_contract.py -q`

Expected: PASS，四种日期/时点均返回 96 点且未把预测伪装成实际。

Run: `uv run ruff check apps/api/src/energy_api/modules/dashboard apps/api/src/energy_api/repositories/forecast_repository.py tests/unit/test_dashboard_energy_day_view.py tests/contract/test_business_api_contract.py`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add apps/api/src/energy_api/repositories/forecast_repository.py apps/api/src/energy_api/modules/dashboard/router.py tests/contract/test_business_api_contract.py tests/unit/test_dashboard_energy_flow.py
git commit -m "feat: add energy day view API"
```

## Task 4: 实现能源页日期、选点和联动展示

**Files:**
- Modify: `apps/web/src/api/client.ts:1-123`
- Modify: `apps/web/src/api/types.ts:1-128`
- Create: `apps/web/src/hooks/useEnergyDayView.ts`
- Modify: `apps/web/src/pages/EnergyPage.tsx:1-278`
- Modify: `apps/web/src/styles.css`
- Test: `apps/web/src/overview-panel-contract.test.ts`

**Interfaces:**
- Consumes: `EnergyDayView`、`loadEnergyDayView(parkId, day, slot?)`、应用已有园区 ID 与仿真日期。
- Produces: 仅由 `EnergyDayView.timeline` 和 `EnergyDayView.snapshot` 渲染的能源页。

- [ ] **Step 1: 写失败的前端选点测试**

```ts
test("energy day view keeps a manually selected slot during a refresh", () => {
  const state = reduceEnergyDaySelection(
    initialEnergyDaySelection("2026-08-19"),
    { type: "select-slot", slot: "12:00" }
  );
  const refreshed = reduceEnergyDaySelection(state, { type: "refresh-default", slot: "05:00" });

  expect(refreshed.selectedSlotStart).toBe("12:00");
  expect(refreshed.hasManualSelection).toBe(true);
});

test("energy day view resets selection when the day changes", () => {
  const state = reduceEnergyDaySelection(
    { day: "2026-08-19", selectedSlotStart: "12:00", hasManualSelection: true },
    { type: "select-day", day: "2026-08-20" }
  );

  expect(state).toEqual({ day: "2026-08-20", selectedSlotStart: null, hasManualSelection: false });
});
```

- [ ] **Step 2: 确认测试失败**

Run: `npm --prefix apps/web exec vitest run -- src/overview-panel-contract.test.ts`

Expected: FAIL，`reduceEnergyDaySelection` 尚未定义。

- [ ] **Step 3: 实现客户端请求和选点 hook**

在 `client.ts` 新增：

```ts
export function loadEnergyDayView(
  parkId: string,
  day: string,
  slot?: string | null
): Promise<EnergyDayView> {
  const query = new URLSearchParams({ day });
  if (slot) query.set("slot", slot);
  return get<EnergyDayView>(`/parks/${encodeURIComponent(parkId)}/energy-day-view?${query}`);
}
```

在 `useEnergyDayView.ts` 导出：

```ts
export interface EnergyDaySelection {
  day: string;
  selectedSlotStart: string | null;
  hasManualSelection: boolean;
}

export function reduceEnergyDaySelection(
  state: EnergyDaySelection,
  action: EnergyDaySelectionAction
): EnergyDaySelection {
  if (action.type === "select-day") {
    return { day: action.day, selectedSlotStart: null, hasManualSelection: false };
  }
  if (action.type === "select-slot") {
    return { ...state, selectedSlotStart: action.slot, hasManualSelection: true };
  }
  return state.hasManualSelection ? state : { ...state, selectedSlotStart: action.slot };
}

export function useEnergyDayView(parkId: string, today: string): {
  data: EnergyDayView | null;
  error: string | null;
  loading: boolean;
  selection: EnergyDaySelection;
  selectDay(day: string): void;
  selectSlot(slot: string): void;
} {
  // 返回由 useReducer 保存的选择状态、由 loadEnergyDayView 请求的 data/error/loading，
  // 并在“今日且未手动选择”条件满足时刷新默认选点。
}
```

自动刷新只在 `selection.day === today && !selection.hasManualSelection` 时请求无 `slot` 的默认时点；历史、次日或手动选点不自动跳转。

- [ ] **Step 4: 改造能源页**

日期选择器使用原生 `<input type="date">`，并提供历史、今天、次日的快捷图标按钮（含 `aria-label` 与 tooltip）。曲线通过 ECharts `onEvents.click` 读取 `dataIndex`，将 `timeline[dataIndex].ts` 转为 `HH:MM` 后调用 `selectSlot`。

页面全部卡片、桑基图和状态文字只读取：

```ts
const timeline = energyDayView.timeline;
const snapshot = energyDayView.snapshot;
```

使用 `snapshot.flow.branches` 渲染流向和储能状态，使用 `snapshot.energy`、`snapshot.pv_allocation`、`snapshot.indicators` 渲染累计与统计。若 `snapshot === null`，显示 `availability.reason`，不残留旧数值。曲线按 `ACTUAL_EXECUTION` 和 `FORECAST_PLAN` 以实线/虚线或视觉分段区分，面板标题旁显示来源标签；tooltip 继续显示整数。

- [ ] **Step 5: 验证前端**

Run: `npm --prefix apps/web exec vitest run -- src/overview-panel-contract.test.ts`

Expected: PASS，日期重置、手动选点和刷新规则通过。

Run: `npm --prefix apps/web run build`

Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add apps/web/src/api/client.ts apps/web/src/api/schema.ts apps/web/src/api/types.ts apps/web/src/hooks/useEnergyDayView.ts apps/web/src/pages/EnergyPage.tsx apps/web/src/styles.css apps/web/src/overview-panel-contract.test.ts
git commit -m "feat: add energy page timeline selection"
```

## Task 5: 集成验收与维护记录

**Files:**
- Modify: `docs/07-MAINTENANCE_LOG.md`
- Test: `tests/contract/test_business_api_contract.py`
- Test: `apps/web/src/overview-panel-contract.test.ts`

**Interfaces:**
- Consumes: Task 1–4 的接口与页面。
- Produces: 可复现的验收记录和回归结果。

- [ ] **Step 1: 增加验收断言**

在契约测试断言选中 `10:00` 时 `as_of` 为 `10:15`，并断言历史、今日已发生、今日未来、次日的 `selection_source` 正确。在前端测试断言能源页卡片来自 `snapshot` 而非 `DashboardData.display`。

- [ ] **Step 2: 完整验证**

Run: `uv run pytest tests/unit/test_dashboard_display_service.py tests/unit/test_dashboard_energy_day_view.py tests/unit/test_dashboard_energy_flow.py tests/contract/test_business_api_contract.py -q`

Expected: PASS。

Run: `uv run ruff check apps/api/src/energy_api/modules/dashboard apps/api/src/energy_api/repositories/forecast_repository.py tests/unit/test_dashboard_energy_day_view.py tests/contract/test_business_api_contract.py`

Expected: PASS。

Run: `npm --prefix apps/web exec vitest run -- src/overview-panel-contract.test.ts`

Expected: PASS。

Run: `npm --prefix apps/web run build`

Expected: PASS。

- [ ] **Step 3: 浏览器验收**

在 `http://localhost:5196` 验证历史日 `23:45`、今日已发生、今日未来、次日 `00:00`。每次点击曲线后确认选中时间、来源标签、能源累计、流向图、光伏去向和储能概况同时变化；手动选中今天未来时点后，等待一次自动刷新仍保持该时点。

- [ ] **Step 4: 记录维护日志**

在 `docs/07-MAINTENANCE_LOG.md` 写入日期、用户确认、接口名称、实测/预测切换规则、96 点约束和上述验证结果。不得将未通过验证写为通过。

- [ ] **Step 5: 提交**

```bash
git add docs/07-MAINTENANCE_LOG.md tests/contract/test_business_api_contract.py apps/web/src/overview-panel-contract.test.ts
git commit -m "docs: record energy day view verification"
```

## Plan Self-Review

- Spec coverage: 日期默认点、手动选点、今天未来预测、统一快照、实测/预测标签、缺预测或计划空态、96 点、自动刷新和四种验收状态均对应 Task 1–5。
- Placeholder scan: 无 `TODO`、`TBD` 或模糊步骤；每个测试与实现步骤都给出了具体接口或断言。
- Type consistency: `EnergyDayView`、`EnergyDayTimelinePoint`、`EnergyDaySnapshot`、`loadEnergyDayView`、`useEnergyDayView` 和 `reduceEnergyDaySelection` 在所有任务中使用相同名称与字段。
