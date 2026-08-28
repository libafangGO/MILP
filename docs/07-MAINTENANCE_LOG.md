# 07 · 维护日志

> 架构决策记录（ADR）、当前落地状态、待澄清问题、维护记录模板
> **每次涉及契约、架构、范围的改动，都必须在此登记。**

---

### [2026-08-27] 授权阶段二日内滚动优化子项目

**类型**：范围与架构契约升级

**决策**：在不覆盖日前 `DispatchPlan` 的前提下，新增“日前冻结 → 日内滚动提案 → 执行控制器 → 执行证据”的分层调度链路。滚动优化每 15 分钟对剩余时域求解，只执行首点；日前功率为软参考，物理边界、期末 SOC 和明确执行承诺为硬约束。

**数据因果**：滚动运行在 `issue_time` 只能读取 `ts < data_cutoff_time` 的实测前缀。短期预测、滚动快照、运行和提案单独追加保存；预测值不得作为实测执行证据写入。

**兼容性**：现有日前计划、快照、收益和执行记录不覆盖；滚动失败保存结构化原因并回退到日前当前点，再由现有控制器完成安全校正。日前偏差惩罚不计入财务收益。

**依据**：`docs/superpowers/specs/2026-08-27-intraday-rolling-optimization-design.md`。

---

### [2026-08-26] 日前 PCS 功率裕度、三态调度与方向启动成本

**类型**：日前 MILP 约束增强与收益口径扩展

**变更内容**

- `OptimizationParameters` 升级为默认 `opt-param-v3`，新增 `dispatch_reserve_ratio`、`min_charge_kw`、`min_discharge_kw` 及充/放电方向启动成本；旧 `storage_switch_cost_yuan_per_transition` 保留为方向成本未配置时的兼容回退。
- 日前 PCS 充放电上限变为“额定功率扣除预留”与每时点可用能力的较小值；预留比例为 0 时保持原有额定功率行为。
- MILP 以 `charge_on`、`discharge_on`、`idle_on` 三个互斥二元状态替代单一储能模式，并施加最小调度功率；新增 `charge_start`、`discharge_start` 精确识别从待机或反向状态进入对应方向的启动。
- 优化目标加入方向启动成本；收益结果、持久化表、优化/复盘/收益摘要接口同步输出启动次数和真实启动成本。净收益改为毛收益扣除衰减成本及启动成本；优化器平滑权重不计入财务收益。
- 新增迁移 `0010_storage_start_cost_breakdown`，为 `benefit_results` 增加启动次数和成本明细字段；前端契约类型同步更新。
- 独立校验器新增日前预留上限和最低调度功率检查，原有功率平衡、SOC、并网和期末 SOC 校验保留。

**验证**

- `uv run pytest tests/unit/test_optimization_parameters.py tests/unit/test_domain_models.py tests/unit/test_optimizer_engine.py -q`：66 项通过
- `uv run pytest tests/unit/test_database_schema.py tests/unit/test_optimization_repository.py -q`：8 项通过
- `uv run pytest tests/contract/test_optimization_contract.py::test_create_optimization_run_returns_persisted_96_point_plan tests/contract/test_optimization_contract.py::test_optimization_snapshot_freezes_day_ahead_dispatch_parameters -q`：2 项通过
- `uv run pytest tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py::test_benefits_summary_returns_latest_plan_benefit -q`：2 项通过
- `uv run ruff check ...`：通过
- `npm --prefix apps/web run build`：通过


### [2026-08-24] 调整负荷/光伏卡片图例与坐标单位
**类型**：前端图表位置微调
**变更内容**
- 负荷/光伏图例水平居中，删除卡片标题右侧“实时 / 预测”标签。
- `kW` 轴单位通过 `nameGap: 35` 向左调整，未移动整张图。
- 共享能源页功率图例保持原左对齐配置。
**验证**
- `npm exec vitest run`：61 项通过
- `npm run build`：通过


### [2026-08-24] 调整概览调度计划卡片标题、图例与储能配色
**类型**：前端图表视觉调整
**变更内容**
- 标题统一为“调度计划”，移除右上角分辨率标签及页面中的多余导入。
- 执行 SOC 使用蓝色、计划 SOC 使用青色虚线；计划功率改为储能绿色系浅色虚线。
- 图例固定左对齐，避免遮挡右侧 SOC 轴单位。
**验证**
- `npm exec vitest run`：60 项通过
- `npm run build`：通过


### [2026-08-24] 修复概览储能曲线误取次日计划
**类型**：概览调度图当日执行/计划分段修复
**变更内容**
- 概览左侧调度图改为请求仿真当前日的策略日视图，不再默认请求次日，避免 `FUTURE / cutoff_index=0` 导致所有曲线均显示为虚线。
- 当前日按 `cutoff_index` 分割执行实线与剩余计划虚线；当前实测时间点为 `2026-08-24 02:58 +02:00` 时，接口返回 `TODAY / cutoff_index=12`。
**验证**
- `npm exec vitest run`：60 项通过
- `npm run build`：通过


### [2026-08-21] Split overview power curves into load/PV and dispatch/realtime panels
**Type**: frontend overview chart structure
**Changes**
- Replaced the overview plant-score panel with a load/PV chart showing actual and forecast series from the shared `energyDay.timeline`.
- Renamed the overview power curve to `dispatch / realtime` and aligned it with the strategy day view default date.
- Reduced the overview dispatch chart to execution/remaining-plan storage power and SOC, using the strategy day `cutoff_index` to split solid actual curves from dashed plan curves.
- Removed the grid-power series from this chart and added a frontend contract test for the four-series storage chart.
**Verification**
- `npm --prefix apps/web exec vitest run` (60 passed)
- `npm --prefix apps/web run build`


### [2026-08-21] 修复电量统计后台刷新后被清空
**类型**：前端状态合并修复
**变更内容**
- 修复概览页后台核心数据定时刷新时，用空的周期统计数组覆盖已加载日/月/季度电量数据的问题。
- 核心数据刷新现在保留当前园区已有的电量统计快照，统计后台加载完成后继续更新，不再出现图表几秒后变成“暂无周期电量数据”。
**验证**
- `npm exec vitest run`：57 项通过
- `npm run build`：通过

---

### [2026-08-21] 收益趋势与周期电量改为预计算快照
**类型**：看板统计持久化与查询性能
**变更内容**
- 新增 `dashboard_benefit_snapshots` 和 `energy_statistics_snapshots` 两张快照表，分别保存日收益、日/月/季度电量结果。
- `/benefits/trend?days=370` 和 `/parks/{id}/energy-statistics?period=quarter` 改为只读快照，不再在请求时扫描 96 点计划、执行点或整段遥测。
- 遥测批量接入会刷新受影响日期及其所在月/季度；MILP 计划成功落库时同步刷新对应日收益快照。
- 新增 `scripts/rebuild_dashboard_snapshots.py`，已完成当前数据库 2026-01-01 至 2026-08-21 的历史回填；现有数据快照为 233 条收益日快照和 244 条电量快照。
**验证**
- `uv run pytest -q tests/contract/test_business_api_contract.py`
- `uv run ruff check scripts/rebuild_dashboard_snapshots.py apps/api/src/energy_api`
- 实测 `benefits/trend?days=370` 返回 200，233 条；季度电量返回 200，查询约 20 ms。

---

### [2026-08-21] 修复概览首屏被历史统计阻塞

**类型**：首屏加载链路与查询性能修复
**变更内容**
- 收益趋势查询改用轻量字段聚合，不再为趋势图加载每天完整的 96 点计划和快照。
- 周期电量统计改为批量读取执行点，避免月度/季度请求逐日查询计划。
- 概览首屏先加载核心驾驶舱数据，日/月/季度历史统计在后台补齐；实时刷新不重复触发历史统计请求。
- 历史统计异常或延迟不再阻塞页面进入展示态。

**验证**
- `uv run pytest -q tests/contract/test_business_api_contract.py`
- `uv run ruff check apps/api/src/energy_api/repositories/optimization_repository.py apps/api/src/energy_api/repositories/execution_repository.py apps/api/src/energy_api/modules/dashboard/router.py`
- `npm --prefix apps/web exec vitest run`
- `npm --prefix apps/web run build`

---

### [2026-08-21] 概览接入周期电量与电网功率展示

**类型**：看板数据接入与图表一致性修复
**变更内容**
- 新增 `/parks/{id}/energy-statistics`，按日/月/季度聚合后端遥测电量，前端不再用当日累计值冒充月度统计。
- 概览页移除动态电价卡片，改为展示购电功率与上网功率。
- 概览页与能源页共用功率曲线图例，实测/预测以及储能功率均可见。
- 补充领域契约、后端 API 数据类型说明和前端请求回归测试。

**验证**
- `uv run pytest -q tests/contract/test_business_api_contract.py`
- `npm --prefix apps/web exec vitest run src/overview-panel-contract.test.ts src/api/client.test.ts`
- `npm --prefix apps/web run build`

---

### [2026-08-21] 概览统计改为近期多周期双轴展示

**类型**：前端图表范围与单位调整
**变更内容**
- 电网功率卡片只保留购电功率，单位 `kW` 与右侧图例对齐。
- 电量统计按后端周期聚合展示购电量和上网电量，左轴使用 `MWh`，右轴使用 `kWh`，增加日/月/季度横轴。
- 日、月、季度分别读取最近 15 天、3 个月、4 个季度；不足周期不补造数据。
- 收益趋势接口查询窗口扩展至最多 400 天，前端按同样的近期窗口截取展示。

**验证**
- `uv run pytest -q tests/contract/test_business_api_contract.py`
- `npm --prefix apps/web exec vitest run`
- `npm --prefix apps/web run build`

---

### [2026-08-21] 调整能源页面光伏去向环形图比例展示

**类型**：前端图表展示修复
**变更内容**
- 光伏去向环形图的各分段不再显示重复比例文字。
- 环形图中心显示当前占比最大的去向名称及其占光伏总发电量的比例。
- 仅调整前端展示，未改变后端聚合数据和电量口径。

**验证**
- `npm --prefix apps/web exec vitest run src/energy-page.test.ts`
- `npm --prefix apps/web run build`

---

### [2026-08-21] Energy and strategy pages use Europe/Berlin time grid

**Type**: daily-view timeline consistency fix
**Changes**
- Strategy daily view and point explanation now use `day_grid()` with `Europe/Berlin` timestamps.
- Strategy actual curves reuse the energy page execution-data alignment and current-time cutoff.
- Added a contract regression asserting the same-day first timestamp and actual cutoff match across both pages.
**Verification**
- `uv run pytest -q tests/contract/test_business_api_contract.py`
- `uv run pytest -q tests/unit/test_dashboard_energy_flow.py tests/unit/test_timegrid.py`
- `uv run ruff check apps/api/src/energy_api/modules/dashboard/router.py tests/contract/test_business_api_contract.py`

---

### [2026-08-21] 补齐历史日与今日已完成区间的执行回放解释

**类型**：执行解释证据生成修正
**变更内容**
- 历史日没有执行点时，若负荷和光伏实测数据完整，自动使用当前 `plan_id` 的日前计划进行确定性执行回放并保存 `ACTUAL_EXECUTION_REPLAY`。
- 今日只回放 `slot_end <= Clock.now()` 的已完成区间，不为当前时刻之后的区间写入实际执行记录。
- 今日未来区间和次日继续返回 `PENDING`，只展示日前计划解释。
- 普通优化计划和日前工作流计划统一使用同一执行控制器，禁止跨计划复用执行记录。

**验证**
- `uv run pytest tests/unit/test_execution_replay.py tests/contract/test_business_api_contract.py -q`
- `uv run ruff check apps/api/src/energy_api/modules/dashboard/router.py apps/api/src/energy_api/services/execution_evidence_backfill.py apps/api/src/energy_api/services/execution_replay.py`

---

### [2026-08-21] 策略页增加时点级双层解释

**类型**：策略解释与执行证据闭环
**变更内容**
- 策略日视图支持显式 `plan_id` 对齐；新增策略时点解释接口，严格限制为 96 个 15 分钟执行区间。
- 执行点增加证据来源、证据载荷和执行模式；真实回放写入实测输入与物理/期末 SOC 边界，旧记录不猜测来源。
- 前端五类曲线共用时点选择，解释面板区分日前计划、真实执行、待执行和缺少证据状态。
- 原因由后端原因码和确定性数值模板生成，前端不计算权威数值。

**验证**
- `uv run pytest tests/unit/test_strategy_point_explanation.py tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py tests/unit/test_historical_execution_replay.py -q`
- `uv run pytest tests/contract/test_business_api_contract.py -q -k "strategy_point_explanation or explicit_plan_id"`
- `npm --prefix apps/web test -- --run src/api/client.test.ts src/strategyPointSelection.test.ts src/strategy-point-explanation.test.ts`
- `npm --prefix apps/web run build`

---

### [2026-08-20] 修复策略页生成计划 422

**类型**：策略请求契约兼容修复
**提出人**：用户反馈

**变更内容**
- 策略页生成需求响应或综合价值计划时，引用同日无 DR 承诺的经济最优计划作为独立基线，不再遗漏 `dr_baseline_source` 和 `dr_reference_plan_id`。
- 新生成的经济最优计划显式标记为 DR 参考计划；新增迁移为历史无 DR 经济计划补齐该元数据，不修改历史功率、SOC 或计划版本。
- 前端 API 客户端透传 FastAPI 422 校验信息，便于直接显示具体字段错误。

**验证**
- `uv run pytest tests/contract/test_optimization_contract.py -q`
- `uv run pytest tests/contract/test_day_ahead_workflow_contract.py -q`
- `npm --prefix apps/web exec vitest run src/strategyConfig.test.ts src/api/client.test.ts`
- `npm --prefix apps/web run build`
- 开发库实测综合价值请求成功生成 2026-08-21 的 96 点 v7 计划。

---

### [2026-08-19] Overview 能量流光点按实时支路功率驱动

**类型**：前端展示层动画修复
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- 大屏能量流动画从固定循环改为读取 `GET /parks/{id}/energy-flow` 各支路的 `from_node`、`to_node`、`power_kw` 和 `direction` 做纯展示映射。
- 电网、光伏、母线至负载、储能与母线分别按实际源头和去向决定动画方向；储能充电时逆向、放电时正向。
- 功率为 0 的支路不产生动态光点；功率增大仅提高光点速度和密度，不参与能量平衡和调度数值的前端计算。
- 保留用户已校准的可见灰色线路坐标、节点与模型位置不变，只在动画层为各支路增加匹配的路径。
- 用户确认保留圆形浅蓝光点，不采用深蓝色短光柱；实时方向、速度与密度映射保持不变。
- 删除储能柜旁固定展示的 SOC 标记，避免与实时状态口径混淆。

**契约影响**
- 无。复用已有能源流只读 API，不修改字段、单位或符号。

**测试**
- `apps/web/src/viewModel.test.ts` 覆盖源到目标方向、储能充电逆向、零功率停动以及功率强度对光点效果的影响。

---

### [2026-08-18] 修复策略计划不可行时的 JSON 解析错误

**类型**：缺陷修复 + 优化错误契约补充
**提出人**：用户
**审核人**：用户反馈复现

**问题与原因**
- 综合价值策略默认购电峰值上限为 1200 kW，而当前园区负荷峰值约 3321 kW，叠加需求响应和期末 SOC 约束后 MILP 无可行解。
- HiGHS 的不可行异常未转换为平台错误，接口返回空的 500 文本响应，前端统一读取 JSON 时出现 `JSON.parse: unexpected character`。

**变更内容**
- 优化器将不可行解转换为 `INFEASIBLE` 的 422 JSON 响应，并返回冲突约束标识。
- 综合价值策略默认购电峰值上限改为园区并网容量，用户仍可在策略配置中自行调整。

**验证**
- 不可行配置返回 `422 application/json`，错误码为 `INFEASIBLE`。
- `uv run pytest tests/contract/test_optimization_contract.py -q`
- `uv run pytest tests/unit/test_optimizer_engine.py -q`
- `npm --prefix apps/web exec vitest run src/strategyConfig.test.ts src/viewModel.test.ts`
- `npm --prefix apps/web run build`

---

### [2026-08-19] 统一日内执行修正模型

**类型**：执行控制语义修订
**提出人**：用户确认

**变更内容**
- 日内控制统一按“物理安全 → 执行承诺 → 期末 SOC 区间 → 日前计划跟随”执行；交集为空时按承诺缺口、期末 SOC 偏差、计划偏差的字典序降级。
- 期末 SOC 改为相对日初 SOC 的 ±5 个百分点，并使用双侧功率边界处理 SOC 过高与过低。
- DR 基线冻结为外部基线或显式无 DR 参考计划的 96 点购电功率，禁止使用本次含 DR 的最终计划回读。
- 执行重放和策略日视图保存并展示承诺缺口、期末 SOC 偏差与原因码；历史计划和快照不自动重跑或覆盖。

**验证**
- `uv run pytest tests/unit/test_optimization_parameters.py tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py -q`
- `uv run pytest tests/contract/test_optimization_contract.py -q -k "snapshot_persists_resolved_external or demand_response_requires_independent_baseline"`
- `uv run pytest tests/contract/test_day_ahead_workflow_contract.py -q -k "uses_plan_snapshot"`
- `npm --prefix apps/web run build`

---

### [2026-08-19] Overview real-time values follow the simulation clock

**Type:** dashboard telemetry consistency fix

**Change**
- Dashboard overview and energy-flow queries now select the newest telemetry point at or before the current simulation clock time, so pre-generated future telemetry cannot freeze the displayed power values.
- The overview captures the simulation time once per response, using it consistently for data cutoff, displayed time, and freshness calculation.
- The dashboard refreshes silently every 5 seconds; it still only displays backend telemetry and performs no energy or benefit calculation in the browser.

**Contract impact**
- None. Existing endpoint fields and units are unchanged; this corrects the meaning of “latest” to match the simulation time boundary.

**Verification**
- `uv run pytest tests/unit/test_telemetry_repository.py -q`
- `npm --prefix apps/web exec vitest run src/overview-panel-contract.test.ts -t "dashboard realtime data refreshes"`

### [2026-08-19] Energy-flow storage power follows MILP execution replay

**Type:** dashboard energy-flow data-source correction

**Change**
- The simulator's `mp_storage_power` telemetry remains the stage-one standby baseline and is therefore zero by design.
- The energy-flow endpoint now overlays the latest completed execution point from the current day's published MILP plan, using `actual_kw` and the simulation clock as the cutoff.
- When no current-day execution point exists, the endpoint keeps the telemetry fallback and displays zero rather than borrowing another day's plan.

**Verification**
- `uv run pytest tests/unit/test_dashboard_energy_flow.py tests/unit/test_telemetry_repository.py -q`
- `uv run ruff check apps/api/src/energy_api/modules/dashboard/router.py tests/unit/test_dashboard_energy_flow.py`

### [2026-08-20] Align overview power chart with energy collaboration chart

**Type:** overview dashboard chart presentation alignment

**Change**
- Kept the overview power-curve card layout, dimensions, and data source unchanged.
- Aligned the chart content with the Energy page's energy-collaboration chart: load, PV, grid, and storage-power legend order; top-right legend placement; kW axis; matching line weights; PV area fill; and storage bar series.

**Verification**
- `npm --prefix apps/web exec vitest run src/overview-panel-contract.test.ts -t "overview power chart matches"`
- `npm --prefix apps/web run build`

### [2026-08-20] Add current-day plan continuation to overview power chart

**Type:** overview chart data-source and presentation enhancement

**Change**
- Removed the standalone `kW` label from the overview power-card body; the y-axis remains the single unit label.
- Dashboard loading now includes the existing current-day `energy-day-view` timeline.
- Overview and Energy pages share the same power-chart option, showing actual execution up to the current time and dashed forecast-plan values after the current time.
- If the energy-day request is unavailable, overview falls back to the existing measured display series.

**Contract impact**
- No backend contract change. The frontend consumes the existing `energy-day-view` endpoint and adds the data to its local dashboard view model.

**Verification**
- `npm --prefix apps/web exec vitest run src/overview-panel-contract.test.ts -t "overview power chart"`
- `npm --prefix apps/web run build`

---

### [2026-08-18] 策略页支持按策略编辑配置并生成独立优化快照

**类型**：前后端功能扩展 + 优化请求契约补充
**提出人**：用户
**审核人**：用户确认

**变更内容**
- 将策略页“策略依据”卡片调整为“策略配置”；四种策略均可分别维护本次生成计划使用的配置。
- 通用配置包含储能容量、SOC 下限/上限、期末 SOC 回到初始值（`EQUAL_INITIAL`，容差 1%）及充、放电效率；配置仅写入本次优化快照，不覆盖储能主数据、历史计划或预测版本。
- 经济最优无独立项；需量与容量控制至少启用购电峰值上限或需量价格；需求响应配置时段、响应功率、目标电量和执行成本；综合价值同时要求购电峰值上限、需量价格与完整需求响应配置。
- 后端在创建优化任务前校验策略参数、SOC 范围和 DR 目标电量上限，计划数值仍全部由 MILP 求解器生成。

**验证**
- `uv run pytest tests/contract/test_optimization_contract.py -q`
- `uv run ruff check apps/api/src/energy_api/modules/optimization/router.py tests/contract/test_optimization_contract.py`
- `npm --prefix apps/web exec vitest run src/strategyConfig.test.ts src/viewModel.test.ts`
- `npm --prefix apps/web run build`

---

### [2026-08-17] 策略页 SOC 曲线改为 97 个状态点

**类型**：后端展示口径修正 + 契约测试补充
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- 确认后端跨天执行链路没有断：上一日执行结束 SOC 会作为下一日优化初始 SOC。
- 修正策略日视图中 SOC 曲线的展示口径：SOC 是状态量，不再按 96 个 15 分钟区间点展示。
- `soc_plan` 和 `soc_actual` 改为 97 个点：00:00 初始 SOC + 96 个区间结束 SOC，最后一个点为次日 00:00。
- 功率、负荷、光伏、电价仍保持 96 个 15 分钟区间点，不改变 MILP 计算与执行回放逻辑。
- 新增契约测试，验证相邻两日策略页中“上一日最后 SOC 点”和“下一日第一个 SOC 点”一致。

**抽查结果**
- `2026-08-13` 最新计划 `plan_20260813_ac86af3b_v17`：SOC 计划/实际曲线均为 97 点，00:00 与次日 00:00 均为 90.0。
- `2026-08-14` 最新计划 `plan_20260814_357ed748_v14`：SOC 计划/实际曲线均为 97 点，00:00 与次日 00:00 均为 90.0。

**验证**
- `uv run pytest tests/contract/test_business_api_contract.py -q`

---

### [2026-08-19] Versioned device parameters on strategy page

**Type:** device configuration lifecycle + strategy-page information architecture

**Change**
- Replaced the former operating-boundary card with editable device parameters, stored as append-only effective-dated versions.
- Kept strategy configuration for daily optimization choices only; capacity, SOC range, efficiency, power limits, and grid limits are no longer sent from that card.
- Optimization resolves device parameters at the plan start time and stores the resolved values in its immutable Snapshot.
- Existing plans and historical data are not rerun automatically after a device edit; users create a new plan version to evaluate a new configuration.

**Verification**
- `uv run pytest tests/unit/test_park_repository.py tests/contract/test_park_configuration_contract.py tests/contract/test_optimization_contract.py -q`
- `npm --prefix apps/web run build`
- `uv run ruff check apps/api/src/energy_api/modules/dashboard/router.py tests/contract/test_business_api_contract.py`
- `npm --prefix apps/web run build`

---

### [2026-08-19] Energy day view selection and synchronized snapshots

**Type**: Dashboard day-view contract and frontend interaction

**Changes**
- Added `GET /api/v1/parks/{park_id}/energy-day-view?day=YYYY-MM-DD&slot=HH:MM`.
- The response provides a 96-slot timeline and a selected-slot snapshot for history, today, and next-day views.
- Actual telemetry is shown only for completed intervals. Future intervals use the forecast snapshot and the published MILP plan bound to that snapshot.
- The energy screen lets the user choose a day, select a chart interval, and keeps every energy-flow, PV, and storage panel synchronized with the selected interval.
- A manually selected interval remains fixed during today-view refreshes.

**Verification**
- `uv run pytest tests/unit/test_dashboard_display_service.py tests/unit/test_dashboard_energy_day_view.py -q`
- `uv run pytest tests/contract/test_business_api_contract.py -q -k energy_day_view`
- `npm --prefix apps/web exec vitest run -- src/overview-panel-contract.test.ts`
- `npm --prefix apps/web run build`

---

### [2026-08-15] 移除内置场景种子，日前 workflow 改为读预置遥测

**类型**：范围变更（场景机制退役）+ 数据流调整
**提出人**：用户要求
**审核人**：用户确认

**变更内容**
- 删除 6 个内置场景种子（`scn_S01`~`scn_S06`）：移除 `seed/default_park.py` 的
  `DEFAULT_SCENARIOS` 与 `seeder.py` 的 `_seed_missing_scenarios()`。
- `energy_simulator` 新增 `default_scenario()`：代码级固定 `id="sim_default"`、`seed=3101`，
  用于遥测生成（不再从数据库读场景）。
- 日前 workflow（`/workflows/day-ahead:run`）去掉 `scenario_id`/`history_days` 入参、
  `_run_scenario` 与响应中的 `scenario` 摘要字段；改为直接读取已预置的遥测。
- `scripts/prepare_realtime_2026_data.py` 与 `scripts/run_stage1_acceptance.py` 改用
  `default_scenario()` 生成遥测；验收脚本在临时库中先预置遥测再跑 workflow。
- `/scenarios` 系列接口与 `ScenarioRepository` 保留（支持自定义场景手动生成遥测），
  但不再有任何内置场景。

**边界说明**
- 遥测来源仍是 CityLearn `baeda_3dem`（`source` 标记变为 `CITYLEARN:baeda_3dem:sim_default`）；
  未改 MILP、收益口径、API 字段（仅 workflow 请求/响应去掉 scenario 相关字段）。
- `/scenarios` 接口契约未变，仅内置数据清零；前端不依赖内置场景。

**验证**
- 更新契约/单元测试：场景契约改为自定义场景、workflow/预测/优化/复盘/动态电价测试改用
  `seed_telemetry` 夹具预置遥测、验收报告测试改为按日列表评估。
- `ruff check` 通过；改动模块与脚本 import 冒烟通过。

---

### [2026-08-15] 光伏预测基线改为同类时刻均值（去除未来气象后见之明）

**类型**：算法调整（预测基线）
**提出人**：用户要求
**审核人**：用户确认

**变更内容**
- `energy_forecasting.forecast_pv_physical()` 替换为 `forecast_pv_same_time_average()`，
  与负荷基线同构：按同类时刻（小时:分钟）对历史 `mp_pv_power` 取均值，只消费历史实测。
- 移除原 `forecast_pv_physical()`：其消费 horizon 当日实测辐照度/温度，属于用未来信息反推光伏，
  造成预测虚准；同步删除仅被其使用的 `_values_by_ts()`。
- 抽取共享辅助函数 `_same_time_average()`，负荷/光伏两条基线共用同一取均值逻辑。
- 预测 API（`forecast/router.py`）与日前 workflow（`workflow/router.py`）的光伏分支改为查询
  horizon 前 14 天历史光伏；`model_name` 由 `pv_physical_irradiance` 改为 `pv_same_time_average`。
- 更新单元测试与契约测试：光伏基线断言夜间为 0、同类时刻均值正确、模型名锁定。

**边界说明**
- 仅改预测数据来源与模型名；MILP 快照结构、收益口径、API 字段、前端页面均不改。
- 光伏预测不再需要"未来气象"，与负荷预测同为纯历史基线，二者"是否含未来信息"恢复对称。
- `actuals` 仅用于误差指标（MAE/RMSE/WAPE），不参与预测值计算；这一点负荷/光伏现在一致。

**验证**
- 更新 `tests/unit/test_forecasting_baseline.py`、`tests/contract/test_forecast_contract.py`。
- 冒烟验证：96 点、夜间为 0、正午同类时刻均值正确；`ruff check` 通过。

---

### [2026-08-15] 执行器真实推进 SOC 并跨日衔接初始 SOC

**类型**：功能实现（执行器 + 多日 workflow）
**提出人**：用户要求
**审核人**：用户确认

**变更内容**
- `ExecutionRepository.upsert_from_plan()` 不再把 `actual_soc_percent` 直接拷贝为 `planned_soc_percent`，
  改为按储能物理模型（docs/03 §6.2）逐点独立演化 SOC：充/放两侧分别计入效率并在 SOC 上下限截断。
- 抽取纯函数 `evolve_storage_soc()`，供执行层复算实际 SOC，便于独立单测锁定能量平衡公式。
- `upsert_from_plan()` 新增 `storage_spec` 与 `initial_soc_percent` 入参，返回
  `ExecutionUpsertResult(point_count, final_soc_percent)`。
- 多日 workflow（`/workflows/day-ahead:run`）由并行列表推导改为顺序循环：每日前一日的
  `final_soc_percent` 作为次日的 `initial_soc_percent`，实现跨仿真日 SOC 衔接。
- `DayAheadWorkflowDayResult` 新增 `final_soc_percent` 字段。

**边界说明**
- 阶段一暂不叠加 ±2% 跟踪误差，故 `actual_kw` 仍与计划一致、状态恒 `ON_TRACK`；
  跟踪误差留待后续在 `evolve_storage_soc` 外层引入确定性偏差。
- 收益口径、API 字段（仅新增 `final_soc_percent`，无破坏性变更）、前端页面均不改。

**验证**
- 新增 `tests/unit/test_execution_repository.py`：锁定充放效率演化与 SOC 上下限截断的黄金样例。
- `ruff check` 通过；`evolve_storage_soc` 冒烟验证（50%→充 1000 kW→55.9375%，再放 1000 kW→49.358553%）通过。

---

### [2026-08-14] 动态电价切换为 ENTSO-E DE_LU 日前价格后移映射

**类型**：数据源替换（电价输入）
**提出人**：用户要求
**审核人**：用户确认

**变更内容**
- 后端动态电价从 CityLearn `pricing.csv` 切换为 ENTSO-E DE_LU day-ahead price 缓存。
- 已通过用户提供的 ENTSO-E token 拉取 `2025-10-11` 至 `2026-07-31` 源数据，落地为 `data/external/entsoe/de_lu_day_ahead_2025-10-11_2026-07-31.csv`。
- 日期映射规则：目标 `2026-01-01` 对应源 `2025-10-11`，后续目标日期按天顺序后移。
- ENTSO-E 原始单位 `EUR/MWh` 在适配层转换为 `EUR/kWh`；过渡期 API/数据库字段名仍保留 `yuan` 后缀，含义沿用欧洲口径。
- 欧洲夏令时切换日可能出现 92 或 100 个 15 分钟点，适配层按时间顺序重采样为 96 点，保证 MILP 输入满足阶段一红线。

**边界说明**
- 负荷、光伏和天气仍来自 CityLearn 欧洲数据；天气真实值暂作为预测值使用。
- 现有电价方案表与 `/tariffs/current` 保留，用于上网电价和后续人工电价方案兼容；MILP 购电价和前端动态电价图使用 `/tariffs/dynamic`。
- 本次不接入实时/日内电价，不实现滚动优化，不连接真实设备控制。

**验证**
- 新增契约测试覆盖 ENTSO-E 日期后移、MILP 快照使用动态价、DST 非 96 点归一化。
- 已验证 `2026-01-01`、`2026-01-16`、`2026-06-19`、`2026-08-15` 均返回 96 点动态电价。

---

### [2026-08-13] CityLearn 默认数据源切换为 baeda_3dem

**类型**：数据源替换（欧洲相关 CityLearn 数据）
**提出人**：用户要求
**审核人**：用户确认

**变更内容**
- 后端 CityLearn 默认目录从 `data/external/citylearn/citylearn_challenge_2022_phase_1` 切换为 `data/external/citylearn/baeda_3dem`。
- `scripts/prepare_citylearn_dataset.py` 默认下载/复制 `baeda_3dem`；仍可通过 `--dataset` 显式指定其他 CityLearn 数据集。
- `baeda_3dem` 原始数据为 2,928 小时，阶段一按确定性日期映射循环复用至 365 天历史数据，不改变 15 分钟 / 96 点日计划契约。
- 测试期望的 telemetry source 标记同步改为 `CITYLEARN:baeda_3dem:{scenario_id}`。

**边界说明**
- 本次不修改 MILP 优化模型、收益口径、API 字段、前端页面或真实设备边界。
- `baeda_3dem` 不包含当前 provider 需要读取的碳强度文件；阶段一优化链路未消费碳强度，暂不纳入默认 provider 输入。
- 旧 `citylearn_challenge_2022_phase_1` 数据文件已删除；当前工具策略拦截递归目录删除，空目录壳可能仍保留。默认代码路径与准备脚本已不再依赖该目录。

**验证**
- 已成功准备 `data/external/citylearn/baeda_3dem`。
- 新增/更新测试覆盖默认数据集名、`baeda_3dem` source 标记、365 天循环复用。

---

### [2026-08-13] 2026 全年实时演示数据与 REAL 时钟

**类型**：运行模式调整（实时演示）
**提出人**：用户要求
**审核人**：用户确认

**变更内容**
- 默认 Clock 从暂停仿真模式切换为 `REAL`，本地 `.env` 与 `.env.example` 同步更新，避免页面显示“仿真时钟已暂停”。
- 新增 `scripts/prepare_realtime_2026_data.py`，将 `baeda_3dem` 按 `scn_S01` 确定性循环映射为 2026 全年标准遥测并 upsert 落库。
- 已在当前 PostgreSQL 数据库写入 2026 全年遥测：365 天 × 96 点 × 9 测点 = 315,360 点。
- 为避免 2026 年 `Europe/Berlin` 夏令时切换造成 92/100 点日，全年预置遥测使用固定 `UTC+01:00` 演示时间轴落库，保持阶段一每天 96 点红线。

**边界说明**
- 未修改 CityLearn 原始 CSV 文件；“2026 时间戳”体现在后端标准遥测点落库时间戳。
- 未改变优化模型、收益口径、计划状态机或真实设备控制边界。
- REAL 时钟只用于展示/查询当前时间；业务代码仍通过统一 Clock 获取时间。

**验证**
- `scripts/prepare_realtime_2026_data.py` 成功写入 315,360 点。
- 新增测试覆盖默认 REAL Clock、2026 全年点数、时间范围和 `baeda_3dem` source 标记。

---

### [2026-08-13] 概览页电站评分维度与设备状态高度对齐

**类型**：前端概览页视觉与文案调整
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 概览页“电站评分”雷达图五个维度调整为：使用行为得分、电池寿命、一致性分数、数据质量、软硬件故障。
- “设备状态”和“电站评分”面板统一使用 `--overview-status-panel-height`，该高度绑定到电站评分图高度，保证两者水平高度一致。
- 设备状态内容区高度随统一面板高度计算，避免与电站评分高度调整脱节。

**数据与算法边界**
- 未修改后端 API、MILP、收益口径或权威评分模型；前端只对已有后端指标做展示映射。

**验证**
- 新增前端契约测试锁定五维名称。
- 前端测试与生产构建通过。

---

### [2026-08-13] 概览页设备状态改为当日故障统计

**类型**：前端概览页文案与布局调整
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 将概览页“设备状态”卡片改为“当日故障统计”。
- 统计类别固定为三项：逆变器、储能系统、其他。
- 无异常时圆环使用完整绿色闭合环；卡片内容改为居中排布。

**数据与算法边界**
- 当前仍使用后端资产状态做展示映射：PV 归入逆变器，STORAGE 归入储能系统，其余归入其他。
- 未新增后端故障统计接口，未伪造历史故障事件，待后端提供日故障事件后可替换数据源。

**验证**
- 前端契约测试覆盖三类故障文案与标题。
- 前端测试与生产构建通过。

---

### [2026-08-13] 概览页四图比例与节点电价面积图调整

**类型**：前端概览页图表调整
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 将概览页“分时电价”改为“节点电价”面积图。
- 功率曲线副标题改为“实时 · 5min”，图表仍只绘制后端返回的真实序列点，不在前端插值造 5min 权威数据。
- 收益统计、电量统计增加日/月/季度分段控件样式，当前展示默认选中“月”。
- 概览页四张图按上下两行统一高度：功率曲线与节点电价同高，收益统计与电量统计同高，避免同一水平线图表比例不一致。
- 调整坐标 grid 与图例底部留白，降低坐标轴、图像和图例重叠风险。

**数据与算法边界**
- 未修改后端 API、收益统计口径、能量统计口径或权威数值计算。
- 统计模式控件当前为展示样式；真正的日/月/季度聚合需后端提供对应聚合接口后再接入。

**验证**
- 前端 view model 测试覆盖统计模式与节点电价面积图序列映射。
- 前端测试与生产构建通过；本地前后端 HTTP 可访问。

---

### [2026-08-13] 正式前端确认为 apps/web（5196），Smart Solar 原型目录停用

**类型**：范围确认（前端主入口）
**提出人**：用户决策
**审核人**：用户确认

**变更内容**
- 用户确认：正式前端以 `apps/web`（dev 端口 5196）为准；仓库根目录的 `Smart Solar/` 独立原型即日起停用——不再启动 dev server、不再投入维护，仅作历史参考保留。
- `Smart Solar/` 目录仍为纯静态假数据实现（无 proxy、无 API 调用），与 2026-08-12 已落位 `apps/web` 的正式版无关；后续任何页面改动只发生在 `apps/web`。

**验证**
- 5196 由 `apps/web` 的 vite 进程提供服务，`/api → 127.0.0.1:8000` 代理实测返回后端 JSON；5173 已无进程监听。

---

### [2026-08-12] 概览页恢复电站评分面板（五维真实指标）与侧栏比例调节

**类型**：前端范围变更（面板恢复 + 口径说明）  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 右上恢复"电站评分"面板，雷达图由三维扩为五维；左右两侧图表面板按 `grow-lg` 比例调节（功率曲线、电量统计放大，收益统计次之，其余面板紧凑）。
- 五个维度全部取自后端真实指标，不展示虚构综合分：光伏自用率、供电自给率（= 100 − 电网依赖率，展示性换算）、负荷预测精度（= 1 − WAPE）、光伏预测精度（= 1 − WAPE）、储能可用率（资产状态 NORMAL=100）。
- 综合评分（如原 iSolarCloud 的"79 分"）无后端模型，按红线不予展示，待 Q-08 定义评分口径后再恢复总分。

**数据与算法边界**
- 未修改 API 契约与后端；雷达各维度为 API 数值的展示性换算，不构成权威评分。

**验证**
- `tsc` 通过，7 项测试通过，生产构建通过；2000×1052 与 2500×1440 截图复核右栏四面板（评分/电量统计/分时电价/系统状态）无溢出。

---

### [2026-08-12] 三屏前端整体替换为 Smart Solar 视觉版并接入后端

**类型**：架构调整（前端主入口替换）  
**工作包**：S1-07 / M1.4 页面集成  
**提出人**：用户决策  
**审核人**：用户确认

**背景**
- 旧 `apps/web`（5173）三屏布局不符合用户线框图要求；`Smart Solar/` 独立原型（5196）的视觉与布局已按线框图校准，但为纯静态假数据。
- 用户决策：不做合并，以 Smart Solar 前端为正式主入口接入后端，旧前端下线。

**变更内容**
- 旧 `apps/web` 归档至 `archive/frontend/apps-web-superseded-20260811`；新前端来自 `Smart Solar/src`，落位 `apps/web`，dev 端口 5196，hash 路由改为 `#/overview`、`#/energy`、`#/strategy`（原 `#/coordination` 更名）。
- 新增数据层 `src/api/client.ts`（Envelope 解包）+ `src/api/types.ts`（复用 OpenAPI 生成类型 `schema.ts`）+ `src/hooks/useDashboard.ts`；vite 代理 `/api → 127.0.0.1:8000`（`VITE_API_TARGET` 可覆盖）。
- 接线端点：`/parks`、`/simulation/clock`、`/parks/{id}/configuration`、`/overview`、`/energy-flow`、`/display-summary`、`/benefits/trend`、`/strategy-recommendation`、`/assets`、`/tariffs/current`、`/forecasts/runs`、`/dispatch-plans/{id}`、`/forecasts/runs/{id}`。
- `isolarModel.ts` 收缩为纯展示层：文案字典（策略档位/原因码/电价标签）、格式化、几何常量、`tariffToPriceSeries`/`tariffToSegments`/`planToWindows` 等纯映射函数；全部静态假数据序列已删除。
- 页面四态：加载中 / 加载失败（可重试）/ 空数据（如仿真日刚开始时时序为空）/ 仿真时钟暂停横幅。

**数据与算法边界**
- 未修改任何 API 契约、后端代码、MILP 求解、收益口径；前端不计算收益与能量平衡。
- 面板数值全部来自后端：KPI 装机容量←configuration，能流←energy-flow，SOC←overview，功率曲线与电量←display-summary，收益←benefits/trend，计划图←dispatch-plans，预测←forecasts/runs，电价←tariffs/current，运行边界←configuration。
- 展示性统计（计划最大购电功率、预测峰值/时刻、充放电时间窗分组）仅为对后端序列的读取与格式化，不改写数值；储能功率符号按约定放电为正、充电为负展示。
- 与原 iSolarCloud 复刻面板的差异（无后端数据源，按红线不造假）：当日故障统计→改为设备状态（/assets 真实状态）；电站评分、社会贡献、安全运行天数→下线；光伏预测日发电量→不展示（累计电量须后端积分）。对应待澄清问题 Q-07~Q-10。

**验证**
- `npx tsc -b` 通过；`vitest` 7 项通过（Tab、电价序列跨零点映射、时段色带拆分、计划时间窗分组、储能符号约定、轴刻度）。
- 生产构建通过；5196 代理实测 `/api/v1/health` 返回后端 JSON。
- 无头浏览器 2000×1052 逐屏截图复核：三屏均渲染真实后端数据（演示工商业园区、计划 2026-08-11、净收益 ¥1,994.41）。

---

### [2026-08-13] 首页能量流动线拓扑与流动段校准

**类型**：前端首页视觉微调  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 仅调整中央能量流动图的地面能量线，不修改设备模型、功率文字或标注竖线。
- 将电网、光伏、储能、负荷四条能量路径重绘为纯直线折线，并统一经过地面汇聚点，弱化旧版树状汇线观感。
- 调整灰蓝底线与青色流动段：底线更稳，青色发光段更短，保持沿折线路径循环移动。
- 新增前端路径测试，约束能量流路径保持四条业务支路、纯折线、不使用曲线命令，并经过共享地面汇聚点。
- 根据用户手工调线需求，临时移除光伏、负荷、储能三条支路，仅保留电网到储能的一条主干路径；主干路径包含两个拐点，便于先校准基准路线。
- 在用户手动校准主干线坐标后，保留四个关键点不变，改用自动圆角路径生成函数，使两个拐点形成更柔和的二次曲线过渡。
- 在已确认的电网到储能主干线上，新增光伏与负荷两条直线亮条支路，分别从设备方向接入主干，便于后续继续手工调节接入点。
- 在用户手动接好光伏与负荷支线后，不修改任何路径坐标，仅新增接点融合盖片与轻微光晕，弱化支线接入主干的硬边。

**数据与算法边界**
- 未修改 API 契约、后端、MILP 求解、收益口径或能量平衡计算。
- 未新增前端权威数值计算。

**验证**
- `src/viewModel.test.ts` 路径测试通过；完整测试与生产构建待本次验证。

---

### [2026-08-13] 首页能量流设备功率标注线锚点校准

**类型**：前端首页视觉微调  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 按参考能量流动图校准电网、光伏、负荷、储能四个设备功率标注线的位置。
- 电网与光伏标注线更贴近各自底座左侧锚点，负荷标注线更贴近厂房右侧锚点，储能标注线更贴近储能底座下侧锚点。
- 保持标注线原有粗细和可见程度，不做变淡或变细处理。
- 在用户手动校准锚点后，仅调整竖线公共样式：宽度加粗至 2px，并改为两端融入底座、中段更实的灰蓝渐变。
- 针对电网标注遮挡模型的问题，单独上移电网文字并延长电网竖线，其他设备标注位置不变。
- 进一步将电网文字纵向位置对齐负载标注水平线，并同步延长电网竖线保持底座连接。

**数据与算法边界**
- 未修改 API 契约、后端、MILP 求解、收益口径或能量平衡计算。
- 未新增前端权威数值计算。

**验证**
- 待本次前端测试与生产构建验证。

---

### [2026-08-13] 首页底部切换按钮视觉对齐

**类型**：前端首页视觉微调  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 将底部页面切换按钮文案从“运行概览 / 能源协同 / 智能策略”改为“概览 / 能源 / 策略”。
- 按参考截图调整底部胶囊按钮：深色半透明底座、轻微透视关系、选中项银灰高光与凸起阴影。
- 根据用户对比截图二次校准：放大整体胶囊宽高和选中块尺寸，增强选中项顶部高光、银灰凸起和暗色底座层次。
- 根据用户三次反馈降低选中块高光亮度，改为半透明磨砂玻璃质感。
- 根据用户四次反馈将选中块改为边缘较实、向中心逐渐透明的磨砂玻璃过渡。
- 保持原有三个页面路由与切换逻辑不变。

**数据与算法边界**
- 未修改 API 契约、后端、MILP 求解、收益口径或能量平衡计算。
- 未新增前端权威数值计算。

**验证**
- Dashboard tab 文案测试通过，前端测试 7 项通过，生产构建通过。
- 本地预览服务 `http://127.0.0.1:5196/` 可访问。

---

### [2026-08-12] 首页左右六图放大与同行对齐

**类型**：前端首页视觉校准  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 调整首页三列布局比例，适当放大左右两侧图表列，收紧中间列间距。
- 为左右六个侧边面板增加行号语义，保证同一水平线的两张图按行成对对齐。
- 放大运行功率、明日调度输入、收益统计、电量构成等图表主体，并压缩收益、策略推荐、储能指标等说明区高度。
- 将储能调度指标改为三列横排，避免图表和指标区纵向重叠。

**数据与算法边界**
- 未修改 API 契约、后端、MILP 求解、收益口径或能量平衡计算。
- 前端仍只展示后端返回的数据，不新增权威数值计算。

**验证**
- 视觉契约测试新增覆盖左右六个面板按三行成对对齐。
- 浏览器在 1280 x 720 下复核：三行左右面板顶部/底部对齐，所有侧边图表主体未越界，页面无横纵向滚动。
- 前端测试 17 项通过，TypeScript 类型检查通过，生产构建通过。

---

### [2026-08-11] 首页中央能源流独立节点与等距折线校准

**类型**：前端首页视觉校准  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 将中央能源流从单张合成设备图拆分为厂房、电网、光伏、储能 4 个独立透明模型节点。
- 按参考图规范重设视觉比例：厂房为最大主体，电网约 60%，储能约 55%，光伏约 40%。
- 针对用户反馈校准透视：储能高度压至约一半，电网高度缩减约三分之一，光伏更平躺，四个节点统一前侧略抬的等距视角。
- 按用户二次反馈，将电网、光伏、储能的倾斜角度统一为厂房角度，仅保留各自高度压缩。
- 按用户三次反馈调整标注线锚点：电网和光伏锚到矩形底座最左侧，厂房锚到最右侧，储能锚到底座下侧。
- 将能源线路从 Bézier 曲线改为等距折线路径，继续采用底层灰蓝静态线和上层青蓝发光动态线段。
- 按用户四次反馈完善能源流线，所有线段仅允许与设备底座横向边或纵向边平行，避免自由斜率。

**数据与算法边界**
- 未修改 API 契约、后端、MILP 求解、收益口径或能量平衡计算。
- 实时功率、SOC 与储能充放电方向继续来自后端数据，前端仅做展示。

**验证**
- 视觉契约测试新增覆盖 4 个独立设备节点、无整图设备场景、折线路径不使用 Bézier 命令、四个模型共享厂房等距倾斜角度、四类标注线锚点语义、能源流线与底座边平行。
- 前端测试 16 项通过，TypeScript 类型检查通过，生产构建通过。

---

### [2026-08-12] CityLearn 真实 CSV 数据集接入落地

**类型**：数据源纠偏 + 后端 Provider 替换

**背景**
- 之前的欧洲 Provider 只是 CityLearn + ENTSO-E 风格生成，并未在项目内落盘真实 CityLearn 数据集。
- 用户明确要求真实接入 CityLearn + ENTSO-E；当前先落地 CityLearn，ENTSO-E 因缺少 security token 暂不接入生产链路。

**变更内容**
- 新增 `scripts/prepare_citylearn_dataset.py`，把 `citylearn_challenge_2022_phase_1` 准备到 `data/external/citylearn/`。
- `energy_simulator.generate_scenario_telemetry()` 改为读取项目内 CityLearn CSV，不再静默退回算法生成数据。
- 缺少数据集时返回 `CITYLEARN_DATASET_NOT_FOUND`，提示准备脚本。
- 真实 CityLearn 大 CSV 由 `.gitignore` 排除，项目内保留 `data/external/citylearn/README.md` 说明。

**验证**
- 已在项目目录生成 `data/external/citylearn/citylearn_challenge_2022_phase_1`。
- `tests/unit/test_simulator_generator.py`、`tests/contract/test_scenario_contract.py`、`tests/contract/test_day_ahead_workflow_contract.py` 通过。
- 阶段一验收脚本已用 CityLearn 输入跑通 MILP，并输出 `.tmp/citylearn_stage1_acceptance.json`。

---

### [2026-08-11] 后端模拟数据源切换为欧洲 Provider

**类型**：数据源架构调整 + 后端契约口径更新  
**工作区**：S1-04 模拟器、S1-05 预测、S1-06/S1-11 日前优化闭环  
**提出人**：用户要求  
**审核人**：待确认

**变更内容**
- 后端默认时区从 `Asia/Shanghai` 切换为 `Europe/Berlin`，默认区域语义为 `DE_LU`。
- `energy_simulator` 包入口不再导出原始内置园区生成器，统一导出 `EuropeanSimulatorProvider` 风格实现。
- 场景运行从 5 类时序扩展为 9 类标准测点：天气、负荷、光伏、购电、上网、储能功率、SOC。
- 默认园区改为“德国 DE-LU 演示工商业园区”，默认演示电价改为 EUR/kWh 口径。
- 日前 workflow、场景 API、预测 API 与优化 API 均继续消费内部测点契约，前端接口暂不改。

**边界与过渡说明**
- 过渡期 API/数据库字段名仍保留 `yuan` 后缀，但字段值按 EUR 口径解释；后续前端同步时再统一做字段重命名或兼容层。
- 阶段一仍固定避开欧洲夏令时切换日，保持 96 点日计划；92/100 点市场日支持进入阶段二。
- 未引入 Rolling MILP、Emergency Controller、真实设备控制或多区域联合优化。

**验证**
- 新增/更新后端测试覆盖欧洲 provider 来源标记、Berlin 时区、9 类测点、workflow 替换旧生成器。
- 后端单元与契约测试通过：`tests/unit/test_simulator_generator.py`、`test_clock.py`、`test_timegrid.py`、`test_dashboard_display_service.py`，以及主要 API 契约测试。

---

### [2026-08-11] 首页实时能源流 80% 缩放居中

**类型**：前端首页视觉微调  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 首页中间“实时能源流”增加专用缩放容器。
- 仅在 Figma 复刻风格首页中，将实时能源流视觉内容按原始比例缩小至 80% 并居中显示。
- 左右六图、KPI、数据来源和页面结构不变。

**数据与算法边界**
- 未修改 API 契约、后端、MILP 求解、收益口径或能量平衡计算。
- 未在前端新增任何权威数值计算。

**验证**
- 新增视觉契约断言覆盖实时能源流缩放容器。
- 前端测试 13 项通过，TypeScript 类型检查通过，生产构建通过。

---

### [2026-08-11] 首页 Figma 复刻风格对齐

**类型**：前端首页视觉对齐  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 根据 Figma `iSolarCloud 能源看板复刻` 的视觉语言调整首页，不改变阶段一业务内容。
- 首页 KPI 从 6 项压缩为 3 项窄条：光伏装机、储能容量、当前负荷。
- 左右六图保留阶段一业务结构，但弱化面板边界、降低图表容器感、收紧字体和间距。
- 中心能量流保持现有业务数据来源，调整暗色层次、设备亮度和流线权重，使其更贴近复刻稿。

**数据与算法边界**
- 未修改 API 契约、后端、MILP 求解、收益口径或能量平衡计算。
- 未引入 Figma 中的告警中心、安全运行天数、社会贡献等暂无后端权威数据的内容。

**验证**
- 前端测试 13 项通过，TypeScript 类型检查通过，生产构建通过。
- 浏览器在 1280 x 720 下复核：3 个 KPI、单 KPI ribbon、左右各 3 个面板、中间 1 个能量流面板、无错误态、无横纵向滚动。

---

### [2026-08-11] 首页六图单页布局调整

**类型**：前端首页信息架构与视觉布局  
**工作区**：运行概览大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 首页沿用参考截图布局，改为左侧三图、中间能量流、右侧三图的单页结构。
- 左侧三图为运行功率曲线、明日调度输入、收益统计。
- 右侧三图为策略评分、储能调度计划、电量构成。
- 中间继续使用设备能量流场景，保留电网、负荷、光伏、储能锚点和流动效果。

**数据与算法边界**
- 未修改 API 契约、后端、MILP 求解、收益口径或能量平衡计算。
- 电价图仅按后端返回的电价方案做 96 点视觉展开；收益、功率、SOC、电量构成继续来自后端聚合数据。

**验证**
- 前端测试 12 项通过，TypeScript 类型检查通过，生产构建通过。
- 浏览器在 1280 x 720 下复核：左右各 3 个面板、中间 1 个能量流面板、无错误态、无横纵向滚动。

---

### [2026-08-11] 三屏前端 iSolarCloud 视觉对齐

**类型**：前端视觉重构 
**工作区**：运行概览、能源协同、智能策略三张大屏  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 保留三屏业务结构，将全局壳层改为连续深色画布、中央梯形标题、双组 KPI 浮带和底部胶囊导航
- 将概览页能源流改为设备图片叠加 SVG 导流线、方向虚线和运动粒子，功率标签固定到设备锚点
- 统一四类图表的紫、绿、蓝、青语义色，收紧坐标、图例、线宽和留白
- 将面板改为开放式数据区，并完成 1280 x 720 紧凑布局与窄屏纵向重排
- 增加视觉契约测试，覆盖壳层、KPI 分组、能源流结构、图表词汇和配色

**数据与算法边界**
- 未修改 API 契约、业务字段、MILP 求解、收益口径或能量平衡计算
- 页面继续只展示后端权威数据，储能功率和 SOC 均来自已落库求解结果

**验证**
- 前端单元测试 11 项通过，TypeScript 类型检查与生产构建通过
- 后端测试 146 项通过，mypy 与 Ruff 检查通过
- 浏览器验证刷新、三屏切换、策略选择和 1280 x 720 无遮挡布局

---

## 2026-08-11 · 三屏展示前端替换

**动作**：将旧 `apps/web` 完整迁移到 `archive/frontend/apps-web-legacy-20260811`，新建运行概览、能源协同、智能策略三张大屏。

**范围**

| 模块 | 内容 |
|---|---|
| 前端 | 三个 hash 路由、统一顶栏/底部导航、ECharts 曲线、能源流场景、加载/错误/空态/延迟态 |
| 展示 API | 新增 `display-summary`、`benefits/trend`、`strategy-recommendation`；优化详情补充 `objective_profile` |
| 收益口径 | 月度净收益由后端汇总已落库 MILP 日方案，来源固定标记 `SIMULATION_MILP` |
| 策略兼容 | 历史 `STAGE_1_ARBITRAGE` 只在可用性查询层归入经济最优，原计划不改写 |
| 测试 | 增加日聚合黄金样例、策略推荐、收益去重、API 契约、前端路由与符号约定测试 |

**边界**：未增加告警中心、应急保供、自定义规则、滚动优化或真实设备控制；前端不计算权威收益及能量平衡。

---

## 2026-08-11 · 后端调度策略切换小闭环

**动作**：将 `docs/dynamic-dispatch-experiments` 中的 4 类业务策略接入后端 MILP 与 API。

**范围**

| 模块 | 内容 |
|---|---|
| 领域枚举 | 新增 `ECONOMIC_OPTIMAL`、`DEMAND_CAPACITY_CONTROL`、`DEMAND_RESPONSE`、`COMPREHENSIVE_VALUE` |
| 优化模型 | 支持购电容量上限、日折算需量成本、DR 窗口/电量/执行成本、弃光可行性变量 |
| API 契约 | 优化创建请求新增需量/容量与 DR 参数；计划点新增 `pv_curtail_kw`、`dr_kw`；收益新增 `dr_execution_cost_yuan` |
| 持久化 | 调度点与收益结果落库字段同步扩展 |
| 测试 | 新增需量与容量控制、需求响应、综合评估、弃光可行性与 DR 收益勾稽测试 |

**边界说明**

- 阶段一主验收仍以 `STAGE_1_ARBITRAGE` 峰谷套利闭环为准。
- 后四类策略作为后端可选实验策略，不改变前端页面结构，不下发真实控制。
- “需量控制”按业务口径统一命名为“需量与容量控制”：容量上限是硬约束，需量价格是目标函数峰值成本项。

---

## 1. 本次生成内容

**日期**：2026-08-04
**动作**：建立阶段一文档体系
**触发**：可行性评审后确认两项决策（采用仿真时间、移除充电桩建模）

### 1.1 新增文件

| 文件 | 说明 |
|---|---|
| `README.md` | 项目入口、状态、文档索引 |
| `AGENTS.md` | 大模型/新成员第一入口，红线约束 |
| `docs/00-ENERGY_AI_PLATFORM_MASTER_SPEC.md` | 定位、阶段一范围与非范围、架构原则、里程碑、验收 |
| `docs/01-PRODUCT_MODULES_AND_PAGES.md` | 模块职责、页面结构、流转、可视化规范 |
| `docs/02-SYSTEM_ARCHITECTURE.md` | 分层、模块划分、仿真时钟、任务编排、部署 |
| `docs/03-DOMAIN_AND_API_CONTRACTS.md` | 领域模型、指标字典、原因码、API、优化模型契约 |
| `docs/04-MOCK_AND_DATA_STRATEGY.md` | Provider 抽象、场景、生成逻辑、Mock→Real 规则 |
| `docs/05-AI_COPILOT_AND_AGENT_ARCHITECTURE.md` | 解释层实现、AI 边界、未来 Copilot 结构 |
| `docs/06-DEVELOPMENT_RULES_AND_BOUNDARIES.md` | 禁止项、编码规范、测试要求、DoD |
| `docs/07-MAINTENANCE_LOG.md` | 本文件 |

### 1.2 对上位方案的修订

对 `../园区智慧能源预测与优化调度平台执行方案.md` 做了如下修改：

| 位置 | 修改 |
|---|---|
| §1.4 执行约定 | 新增第 7 条：全平台采用仿真时钟，禁止直接调用系统时间 |
| §1.3、§2.3、§4.1、§7.5 | 移除充电桩相关表述 |
| §7.7 | 原因码补充 `NO_ACTION_LOW_SPREAD` |
| §10.5 S1-11 | 输出增加"仿真时钟与可倍速回放" |
| §10.7、§11.7、§12.9、§11.6 S2-10 | "模拟日/模拟运行"统一为"仿真日" |
| §12.1、§12.2 | 阶段三资源列表移除充电桩，补充"充电桩与 V2G 不属于本方案范围"说明 |
| §12.4 | 删除"充电桩群"整节 |
| §12.6、§12.7、§12.8 | 页面增量、任务拆解（S3-01—S3-10 重编号）、验收标准同步移除充电桩 |
| §12.8 | 求解性能验收补充"MIP gap ≤ 1%"的明确阈值 |
| §15.3 | 阶段三排期由 16—20 周调整为 14—16 周，M3.2 改为 HVAC 接入 |
| §20.3 禁止事项 | 新增"不得直接调用系统当前时间" |

---

## 2. 架构决策记录（ADR）

### ADR-001 · 采用仿真时钟

**日期**：2026-08-04　**状态**：已采纳

**背景**
阶段一要求"连续 7 个仿真日运行"，阶段二 30 日，阶段三 30 日。
若按真实时间推进，仅验收环节就占用约 67 个日历日，排期不可能成立。

**决策**
全平台时间由可注入的 `Clock` 提供，支持 `RealClock` / `FixedClock` / `SimulationClock` 三种实现。
业务、算法、任务调度代码禁止直接调用系统时间。CI 加静态检查强制执行。

**影响**
- 所有验收中的"N 天运行"均指仿真日
- 时序数据 `ts` 用仿真时间，`received_at` 用真实时间
- 前端顶栏必须展示仿真时钟状态
- 单元测试可用 `FixedClock` 消除时间依赖，测试稳定性提升

**替代方案**
真实时间 + 缩短验收天数：被否决，会削弱稳定性验证的有效性。

---

### ADR-002 · 移除充电桩与 V2G

**日期**：2026-08-04　**状态**：已采纳

**背景**
原方案阶段三包含充电桩群调度，验收要求"100 个聚合充电任务 96 点求解 < 60 秒"。
若每车每时段引入二元变量，规模约 9600 个二元变量，叠加多储能与生产任务，
开源求解器难以在时限内收敛，性能验收存在实质风险。同时该资源类型缺少明确业务场景支撑。

**决策**
充电桩与 V2G 从全部阶段移除。阶段三资源接入顺序调整为：
多储能 → HVAC → 生产负荷 → 可选机组 → 需求响应。

**影响**
- 阶段三排期由 16—20 周缩短至 14—16 周
- 阶段三验收典型规模调整为：5 台储能、3 个 HVAC、20 个生产任务
- 领域模型不保留任何充电桩字段
- 若后续确有需求，通过 §12.3 统一可调资源接口作为独立需求接入，不回写方案

---

### ADR-003 · 模块化单体

**日期**：2026-08-04　**状态**：已采纳

**背景**
阶段一规模：1 园区、96 点、单储能、极低并发。

**决策**
一个 FastAPI 模块化单体 + 独立算法进程。不引入微服务、Kafka、Kubernetes。

**影响**
拆分需满足明确触发条件（多园区并发饱和 / 发布节奏冲突 / 团队规模），并新增 ADR 记录。

---

### ADR-004 · 阶段一预留 P10/P90 字段但不实现

**日期**：2026-08-04　**状态**：已采纳

**背景**
分位数预测属于阶段二，但 `forecast_point` 表结构若不提前预留，阶段二需要改表迁移。

**决策**
阶段一即建 `p10` / `p90` 字段，恒为 `null`，API 中出现但标注"阶段二启用"。

**影响**
建表成本极低，规避一次涉及历史数据的迁移。

---

### ADR-005 · 约束校验器独立于建模代码

**日期**：2026-08-04　**状态**：已采纳

**背景**
若校验复用建模代码，建模中的错误会被同样的错误"验证通过"。

**决策**
校验器独立按物理公式复算 SOC 演化、能量平衡、功率边界、充放互斥。
求解结果必须通过校验才能落库。

**影响**
少量重复代码，换取真正有效的正确性保证。这是刻意为之的重复，不得"优化"掉。

---

### ADR-006 · 采用 uv workspace 与 src 布局

**日期**：2026-08-04　**状态**：已采纳

**背景**
`docs/02` 的目录树把 `core/` 画在 `apps/api/` 下，但 Clock、配置、错误同样被
simulator / forecasting / optimizer 使用。若放在 api 内，算法进程会反向依赖业务层，
违反 `docs/02` §2 的跨层禁令。

**决策**
- 新增 `packages/platform-core`（包名 `energy_core`）承载 Clock、settings、logging、errors、timegrid
- Python 包统一 src 布局：`<模块>/src/<包名>/`
- 用 uv workspace 管理多包依赖，本地包通过 `[tool.uv.sources] ... workspace = true` 互引

**影响**
- `docs/02` §3 的目录树以本 ADR 为准
- 算法层可依赖 `energy_core` 与 `energy_domain`，但仍禁止依赖 `energy_api`

---

### ADR-007 · Windows 需显式依赖 tzdata

**日期**：2026-08-04　**状态**：已采纳

**背景**
Windows 无系统 IANA 时区数据库，`ZoneInfo("Europe/Berlin")` 等 IANA 时区会直接抛
`ZoneInfoNotFoundError`，工程初始化时即触发。

**决策**
`energy-core` 显式依赖 `tzdata`。

**影响**
跨平台一致；开发者无需手工安装系统时区包。

---

### ADR-008 · 分时电价与真实数据以接口预留方式接入

**日期**：2026-08-04　**状态**：已采纳

**背景**
Q-01（真实分时电价）与 Q-05（真实园区历史数据）原被列为阻断性问题。
业务方确认这两项由使用方后续自行接入，不作为开发前置条件。

**决策**
不等待数据，改为**先固化接入契约**：

| 需求 | 预留接口 |
|---|---|
| 分时电价 | `GET/POST /tariffs`、`PUT /tariffs/{id}`、`POST /tariffs/{id}:activate`、`GET /tariffs/current` |
| 真实时序数据 | `POST /telemetry:batch-ingest`（幂等 + 质量码 + 测点映射）、`GET /telemetry` |

配套约束：

1. 演示电价保留为种子数据，页面与 API 必须标注 `is_demo = true`，避免被当作结算依据
2. 电价方案带 `effective_from` / `effective_to`，新增不覆盖旧方案，历史计划仍按当时方案复算
3. 接入的真实数据一律经 `normalize()` 转换并打质量码，不得绕过适配层
4. `POST /telemetry:batch-ingest` 必须鉴权、限流、限制请求体大小并校验测点归属

**影响**
- S1-03 的交付范围增加上述两组接口
- Q-01、Q-05 关闭，不再阻塞排期
- **Q-02（收益口径）与 Q-04（衰减成本）无法用同样方式绕开**，仍须在 S1-06 前书面确认，
  否则收益数字没有解释依据

---

## 3. 当前落地状态

| 工作包 | 状态 | 负责人 | 备注 |
|---|---|---|---|
| S1-01 需求与口径冻结 | 🟡 进行中 | — | 契约已冻结；Q-01/Q-05 以接口预留关闭；Q-02/Q-04 仍待确认 |
| S1-02 工程基座 | 🟢 已完成 | — | uv workspace、Clock、日志、配置、错误、CI、compose、前后端骨架 |
| S1-03 主数据与时序 | 🟢 已完成 | — | ORM、Alembic 迁移、hypertable、仓储、种子、电价与时序接入接口 |
| S1-04 模拟器 | 🟢 小闭环完成 | — | S01-S06、确定性气象/负荷/光伏、`/scenarios` 与运行落库；365 天报告仍待增强 |
| S1-05 预测基线 | 🟢 小闭环完成 | — | 负荷同类时刻基线、光伏物理换算、`/forecasts/runs` 与预测落库 |
| S1-06 优化引擎 | 🟢 小闭环完成 | — | Pyomo + HiGHS MILP、独立校验器、无储能收益基线；API/持久化待接入 |
| S1-07 业务 API | 🟢 小闭环完成 | — | 优化任务、计划、发布、重算、收益、概览、能源流、资产能力 API 已接入 |
| S1-08 驾驶舱 | 🟢 小闭环完成 | — | 单页驾驶舱接入仿真时钟、概览、能源流、收益与 96 点计划；含加载/空/错误/延迟状态 |
| S1-09 调度页面 | 🟢 小闭环完成 | — | 计划列表、96 点详情、收益拆解、仿真发布、重算生成新版本已接入 |
| S1-10 预测与仿真页 | 🟢 小闭环完成 | — | 预测任务、96 点预测曲线、误差指标、S01-S06 场景与运行入口已接入 |
| S1-11 任务编排 | 🟢 小闭环完成 | — | `POST /workflows/day-ahead:run` 支持连续多日；已生成执行点并提供日复盘 API |
| S1-12 测试与验收 | 🟢 小闭环完成 | — | 阶段一验收脚本已覆盖 S01 7 日连续与 S02-S06 单日场景；JSON 报告通过 |

图例：⚪ 未开始　🟡 进行中　🟢 已完成　🔴 阻塞

### 3.1 M1.1 已交付内容

| 项 | 位置 |
|---|---|
| uv workspace（6 个包） | `pyproject.toml` |
| Clock 三种实现 + 状态模型 | `packages/platform-core/src/energy_core/clock.py` |
| 时间网格常量与 96 点校验 | `packages/platform-core/src/energy_core/timegrid.py` |
| 配置 / 结构化日志 / 错误分层 | `packages/platform-core/src/energy_core/` |
| 领域模型（含符号、互斥、勾稽校验） | `packages/domain-models/src/energy_domain/` |
| FastAPI 应用 + 统一响应封装 + trace_id | `apps/api/src/energy_api/` |
| 默认园区与演示分时电价 | `apps/api/src/energy_api/seed/default_park.py` |
| 红线静态检查（禁止系统时间） | `scripts/check_clock_usage.py` |
| CI（红线 / lint / 格式 / 类型 / 测试） | `.github/workflows/ci.yml` |
| 基础设施编排 | `deploy/docker-compose.yml` |
| 前端骨架（Vite + React + TS） | `apps/web/` |

验证结果：`pytest` 65 项通过、`ruff check` 通过、`ruff format --check` 通过、
`mypy` 30 个源文件无问题、时钟红线检查通过、API 实际启动并响应、前端构建成功。


---

## 4. 待澄清问题

登记后必须指定责任人与期望答复时间。**不得用假设代替答复。**

| # | 问题 | 影响 | 责任人 | 状态 |
|---|---|---|---|---|
| Q-01 | 园区实际执行的分时电价方案（时段、价格、季节差异） | 收益量级、演示可信度 | 产品/业务方 | 🟢 **以接口预留解决**：见 ADR-008，电价方案由 `/tariffs` 接口写入，无需事先确认 |
| Q-02 | 收益是否含税？基线是否含基本电费？ | 收益口径与财务勾稽 | 产品/财务 | 待答复（S1-06 前必须闭合） |
| Q-03 | 上网电价与并网政策（是否允许反送、限值多少） | 光伏消纳策略 | 业务方 | 部分解决：上网电价随电价方案一并配置；反送限值在园区配置中可改 |
| Q-04 | 储能单位吞吐衰减成本的取值依据 | 是否产生无效循环 | 算法/设备方 | 待答复（S1-06 前必须闭合） |
| Q-05 | 真实园区电表/光伏历史数据 | 数据层返工风险 | 产品/业务方 | 🟢 **以接口预留解决**：见 ADR-008，通过 `/telemetry:batch-ingest` 接入 |
| Q-06 | 期末 SOC 策略是否需要支持"指定区间"而非固定等于初始 | 优化模型灵活性 | 产品 | 待答复（模型已预留 `TerminalSocPolicy.RANGE`） |
| Q-07 | 告警/故障统计接口（原 iSolarCloud 面板"当日故障统计"需要） | 大屏设备面板目前用 /assets 状态替代，无告警计数 | 产品/后端 | 待答复（阶段一暂无告警模型，前端已按红线不造假） |
| Q-08 | 电站评分与社会贡献（CO₂ 减排/等效植树/节约标准煤）的口径与系数 | 原复刻面板已下线，是否需要阶段二恢复 | 产品/业务方 | 待答复 |
| Q-09 | 预测日累计电量（如光伏预测发电量 MWh）是否由后端积分提供 | 策略页"光伏预测"卡片目前只展示峰值/峰值时刻/WAPE | 后端/算法 | 待答复（前端按契约不复算累计电量） |
| Q-10 | 安全运行天数的统计口径 | 概览 KPI 第三位暂以"最新计划净收益"替代 | 产品 | 待答复 |

> Q-02 与 Q-04 直接决定收益数字与是否产生无效循环，**无法用接口预留绕开**，
> 必须在 S1-06 优化引擎产出收益前书面确认。

---

## 5. 已知限制

阶段一交付物的固有限制，必须在演示与汇报时明确说明：

1. **全部数据为模拟数据**，收益数字仅反映模型逻辑正确性，不构成对真实园区的收益承诺。
2. **预测精度不具代表性**，模拟数据的可预测性高于真实园区。
3. **不含需量电费**，实际园区若按最大需量计费，收益结构会显著不同。
4. **不含滚动优化**，日内偏差不会触发重算。
5. **不下发任何控制指令**，"发布"仅代表进入仿真执行态。
6. **演示电价为示例值**，非真实结算依据。

---

## 6. 维护记录模板

后续每次改动复制以下模板追加到第 7 节。

```markdown
### [YYYY-MM-DD] 变更标题

**类型**：契约变更 / 架构调整 / 范围变更 / 缺陷修复 / 文档更新
**工作包**：S1-XX
**提出人**：
**审核人**：

**背景**
（为什么要改，不改会怎样）

**变更内容**
- 
- 

**影响面**
| 对象 | 影响 |
|---|---|
| 数据模型 | |
| API 契约 | |
| 前端页面 | |
| 算法 | |
| 历史数据兼容 | |

**测试**
- 新增/修改的测试：
- 回归范围：

**文档同步**
- [ ] 03 契约
- [ ] OpenAPI
- [ ] 相关模块文档

**回滚方案**
（如何撤销）
```

---

## 7. 变更记录

### [2026-08-04] 建立阶段一文档体系

**类型**：文档更新 + 范围变更
**工作包**：S1-01
**提出人**：可行性评审
**审核人**：待确认

**背景**
可行性评审识别出三项阻断性风险：缺仿真时钟机制、阶段三充电桩建模规模风险、
缺真实数据前置验证。前两项已由决策解决，第三项转为待澄清问题 Q-05。
同时需要一套面向开发团队与大模型的阶段一执行文档。

**变更内容**
- 采纳 ADR-001 仿真时钟、ADR-002 移除充电桩
- 新增 10 份文档（见第 1.1 节）
- 修订上位执行方案 13 处（见第 1.2 节）

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 无充电桩相关实体；`forecast_point` 预留 p10/p90 |
| API 契约 | 新增 `/simulation/clock` 系列接口 |
| 前端页面 | 顶栏新增仿真时钟指示器；配置页新增时钟控制 |
| 算法 | 阶段三资源清单调整；求解性能验收补充 gap 阈值 |
| 历史数据兼容 | 无历史数据，不涉及 |

**测试**
- 待工程启动后补：Clock 注入测试、静态检查规则

**文档同步**
- [x] 全部新建文档
- [ ] OpenAPI（工程未启动）

**回滚方案**
文档层面变更，如需回滚可恢复执行方案 V1.0 并删除 docs 目录。

---

### [2026-08-04] M1.1 工程基座落地（S1-02）

**类型**：架构调整 + 功能实现
**工作包**：S1-02，附带推进 S1-07、S1-12
**提出人**：项目启动
**审核人**：待确认

**背景**
文档体系建立后启动工程实现。M1.1 的退出条件要求「工程骨架可跑、Clock 可注入、
默认园区入库、OpenAPI 草案」，其中 Clock 是后续所有仿真日验收的前提。

**变更内容**
- 建立 uv workspace，6 个 Python 包（platform-core、domain-models、api、simulator、forecasting、optimizer）
- 实现 `Clock` 协议与 RealClock / FixedClock / SimulationClock 三种实现
- 实现时间网格工具：96 点常量、`floor_to_interval`、`validate_day_grid`、`interval_index`
- 实现配置（pydantic-settings）、结构化日志（structlog + trace_id）、错误分层
- 实现领域模型，并在模型层强制三条不变量：功率符号、充放互斥、收益勾稽
- 搭建 FastAPI 应用：统一响应封装、trace_id 中间件、PlatformError 处理器
- 交付 health / simulation.clock / parks.configuration 三组接口
- 落地默认演示园区与分时电价（标注为演示值，待 Q-01 替换）
- 新增红线静态检查脚本并接入 CI 与测试
- 新增 docker-compose（TimescaleDB / Redis / MinIO）与 .env.example
- 新增前端骨架（Vite + React + TS），可展示仿真时钟并步进
- 采纳 ADR-006（uv workspace 与 src 布局）、ADR-007（tzdata 依赖）

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 领域模型已实现；DB 映射待 S1-03 |
| API 契约 | OpenAPI 已可从 `/api/v1/openapi.json` 自动产出 |
| 前端页面 | 仅骨架，正式页面待 M1.4 |
| 算法 | 仅包骨架，无实现 |
| 历史数据兼容 | 无历史数据，不涉及 |
| 文档 | `docs/02` §3 目录树以 ADR-006 为准 |

**测试**
- 新增：`tests/unit/test_clock.py`、`test_timegrid.py`、`test_domain_models.py`、`test_clock_usage_guard.py`
- 新增：`tests/contract/test_api_contract.py`
- 结果：65 项通过；ruff / ruff format / mypy 全通过；时钟红线检查通过
- 人工验证：API 实际启动并正确响应；前端 `npm run build` 成功

**文档同步**
- [x] README 快速开始与状态表更新为真实可执行内容
- [x] 07 落地状态与 ADR 更新
- [ ] `docs/02` §3 目录树文字待下次编辑时对齐 ADR-006

**回滚方案**
`git revert` 本次提交即可，无数据库变更、无外部副作用。

---

### [2026-08-04] S1-03 主数据与时序 + 真实数据接入点

**类型**：功能实现 + 契约变更
**工作包**：S1-03，附带推进 S1-07、S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
业务方确认分时电价与真实园区数据由使用方后续接入（ADR-008）。
因此不等待数据，先固化接入契约并落库，避免先做内存版再返工。

**变更内容**
- SQLAlchemy 2.0 ORM：10 张表（主数据、电价、时序、幂等批次）
- Alembic 迁移 `0001_initial`，PostgreSQL 下自动建 TimescaleDB hypertable，其他方言跳过
- 仓储层：ParkRepository / TariffRepository / TelemetryRepository
- 种子改为落库，`scripts/bootstrap.py` 一键迁移 + 写入默认园区（幂等）
- **电价接入点**：`GET/POST /tariffs`、`/tariffs/current`、`/tariffs/{id}`
- **时序接入点**：`POST /telemetry:batch-ingest`、`GET /telemetry`
- `/parks` 与 `/parks/{id}/configuration` 改为读库，新增 meter_points 字段
- 契约扩展：`TariffPlan` 增加 `is_demo`/`effective_from`/`effective_to`/`source`；
  `MeterPoint` 增加 `external_code`
- 新增 `to_storage` / `from_storage`，落实「存储 UTC、接口带偏移」的既有约定
- CI 增加 migration job，对真实 TimescaleDB 跑迁移与幂等校验

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 新增 4 个电价字段与 1 个测点字段；无破坏性变更 |
| API 契约 | 新增 6 个接口；`park configuration` 响应增加 `meter_points` |
| 前端页面 | 需依据 `is_demo` 提示"演示电价，非结算依据" |
| 算法 | 未涉及 |
| 历史数据兼容 | 首个迁移，不涉及 |

**测试**
- 新增 `tests/contract/test_integration_contracts.py`：22 项，锁定两个接入点的行为
- 结果：83 项通过，覆盖率 95%；ruff / ruff format / mypy 全通过
- 人工验证：真实 TimescaleDB 迁移成功、hypertable 已建、bootstrap 幂等、
  电价写入与自动截止正确、外部编码映射与 upsert 幂等正确

**过程中发现并修复的三个隐患**

1. **flush 顺序**：SQLAlchemy 的插入排序依赖 relationship 而非纯外键列。
   这些表之间只有外键，同一 flush 内会触发外键约束失败。
   已在 seeder 中分阶段 flush；SQLite 开启 `PRAGMA foreign_keys=ON` 是暴露该问题的关键。
2. **时区未落实**：`docs/03` 早已写明「存储 UTC」但代码未实现，SQLite 读回 naive 时间时暴露。
   已新增 `to_storage` / `from_storage` 统一归一，SQLite 与 PostgreSQL 行为一致。
3. **端口冲突**：开发机已有 PostgreSQL 占用 5432，容器端口被遮蔽。
   compose 宿主端口改为 15432 / 16379 / 19000，避免与本机服务冲突。

**文档同步**
- [x] `docs/03` §2.3 电价模型、§5.2 接口清单、§5.2.1 接入点契约
- [x] `docs/07` ADR-008、待澄清问题、落地状态
- [x] README 快速开始与状态表

**回滚方案**
`git revert` + `alembic downgrade base`。演示数据可由 bootstrap 重建。

**下一步（S1-04 模拟器）**
1. Scenario 落库与场景管理接口
2. 气象 → 光伏 → 负荷的因果生成链，固定随机种子
3. S01—S06 六个演示场景 + T01—T06 六个测试场景
4. 365 天历史数据生成，可复现性用哈希比对锁定

---

### [2026-08-05] S1-04 模拟器小闭环

**类型**：功能实现 + 契约扩展
**工作包**：S1-04，附带推进 S1-07、S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-03 已完成持久化层与真实数据接入点，下一步需要阶段一唯一数据源 `SimulatorProvider`
形成可运行小闭环。模拟数据必须由固定种子的 Scenario 生成器产生，且气象、负荷、光伏之间具备因果关系，
不能用互不相关的随机曲线替代。

**变更内容**
- 新增 `energy_simulator.generate_scenario_telemetry()`，输入 `Scenario + start_date + days`，
  输出标准 `TelemetryPoint` 与可复现指纹
- 生成天气、云量、辐照度、温度、园区总负荷、光伏出力 5 类时序；每类每天 96 点
- 新增 `scenarios` 表、`ScenarioRepository`、S01—S06 六个内置场景种子
- 默认园区测点新增 `weather.cloud_cover`
- 新增 `GET /scenarios`、`POST /scenarios`、`POST /scenarios/{id}:run`
- 场景运行结果通过既有 `TelemetryRepository.upsert_many()` 写入 `telemetry`，重复运行同一日不产生重复点
- `seed_default_park()` 支持旧库补齐新增场景与新增测点

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 新增 `scenarios` 表；默认测点从 8 个增加到 9 个 |
| API 契约 | 新增 `/scenarios` 系列接口；OpenAPI 自动暴露 |
| 前端页面 | 后续仿真中心可直接读取场景列表并触发运行 |
| 算法 | 暂不触碰预测与优化；模拟数据作为 S1-05 输入 |
| 历史数据兼容 | 旧默认库重复执行 bootstrap 可补齐 S01—S06 与 `mp_weather_cloud_cover` |

**测试**
- 新增 `tests/unit/test_simulator_generator.py`：可复现指纹、96 点完整性、夜间 PV 为 0、
  PV/辐照度相关性、高温负荷抬升、S04 光伏骤降与云量自相关
- 新增 `tests/contract/test_scenario_contract.py`：内置场景列表、自定义场景复制、场景运行落库、重复运行 upsert
- 回归范围：`pytest` 93 项通过；时钟红线、ruff、mypy、前端构建通过

**已知限制**
- 已完成 S1-04 的“分层小闭环”，尚未实现自动数据概况报告
- 尚未做 365 天批量生成的真实数据库性能计时
- T01—T06 为优化引擎必测场景，需在 S1-06 与黄金样例一起落地

**文档同步**
- [x] README 当前状态与接口清单
- [x] `docs/07` 落地状态与变更记录
- [ ] `docs/03` 如需细化 `/scenarios` 请求/响应示例，可单独补充

**回滚方案**
`git revert` 本次 S1-04 变更；数据库可删除 `scenarios` 表与 `mp_weather_cloud_cover` 种子测点。

---

### [2026-08-05] S1-05 预测基线小闭环

**类型**：功能实现 + 契约扩展 + 缺陷修复
**工作包**：S1-05，附带推进 S1-07、S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-04 已能生成并落库模拟实测时序。进入 S1-06 优化前，需要把时序转成可追溯的
`ForecastRun` 与 `ForecastPoint`，为后续 Snapshot 冻结提供干净输入。阶段一只实现朴素基线，
不引入 GBDT、分位数预测或滚动预测。

**变更内容**
- 新增 `energy_forecasting.forecast_load_same_time_average()`：
  用历史同一时刻负荷样本生成未来 24 小时 96 点 P50
- 新增 `energy_forecasting.forecast_pv_physical()`：
  用未来 24 小时辐照度与温度时序做光伏物理换算
- 新增 `forecast_runs`、`forecast_points` 表与 `ForecastRepository`
- 新增 `POST /forecasts/runs`、`GET /forecasts/runs/{id}`、`GET /forecasts/runs`
- 预测结果只写入 forecast 表，绝不写入 `telemetry`
- 顺手修复 `TelemetryRepository.upsert_many()` 大批量写入时单条 SQL 参数过多的问题，改为分块 upsert

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 新增预测任务表与预测点表；`p10/p90` 阶段一保持 `null` |
| API 契约 | 新增 `/forecasts/runs` 系列接口；OpenAPI 自动暴露 |
| 前端页面 | 后续预测中心可直接查询预测任务与 96 点结果 |
| 算法 | 暂不触碰优化器；S1-06 可读取预测结果组装 Snapshot |
| 历史数据兼容 | 首个未发布阶段迁移文件仍可直接建新表；既有 telemetry 不变 |

**测试**
- 新增 `tests/unit/test_forecasting_baseline.py`：
  96 点负荷同类时刻基线、PV 夜间为 0、PV 物理换算、MAE/RMSE/WAPE
- 新增 `tests/contract/test_forecast_contract.py`：
  创建负荷/PV 预测、查询预测详情、预测列表、预测不污染 telemetry
- 新增回归测试：15 天场景运行可分块写入 7200 个 telemetry 点
- 回归范围：`pytest` 100 项通过；时钟红线、ruff、mypy、前端构建通过

**已知限制**
- 阶段一只做 P50 基线预测，不做 GBDT 增强与 P10/P90 分位数
- 负荷基线当前按“同一时刻历史均值”实现，尚未细分工作日/周末同类日权重
- 预测任务尚未接入 Arq 编排，当前为同步 API 小闭环

**文档同步**
- [x] README 当前状态与接口清单
- [x] `docs/07` 落地状态与变更记录
- [ ] `docs/03` 如需细化 `/forecasts/runs` 请求/响应示例，可单独补充

**回滚方案**
`git revert` 本次 S1-05 变更；数据库可删除 `forecast_points` 与 `forecast_runs` 表。

---

### [2026-08-05] S1-06 优化引擎小闭环

**类型**：功能实现 + 算法验证
**工作包**：S1-06，附带推进 S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-05 已能产出负荷与光伏 96 点预测，阶段一闭环需要把预测、电价、储能能力冻结为
`SnapshotContent`，并由 MILP 求解器生成满足物理约束的日前储能计划。
按照 ADR-005，校验器必须独立于建模代码复算，不得与优化模型共用约束表达式。

**变更内容**
- 新增 `energy_optimizer.solve_dispatch()`，输入 `SnapshotContent`，输出 `OptimizationResult`
- 使用 Pyomo + HiGHS 实现单储能日前峰谷套利 MILP
- 约束包含功率平衡、SOC 演化、SOC 上下限、充放互斥、购售电互斥、期末 SOC
- 新增独立 `validate_dispatch_plan()`，按物理公式复算并拒绝不合规计划
- 新增 `calculate_dispatch_benefit()`，计算无储能基线、优化后成本、吞吐衰减和净收益
- 根工作区接入 `energy-optimizer` 依赖，测试可直接导入优化包
- 新增 S1-06 实施计划文档 `docs/superpowers/plans/2026-08-05-s1-06-optimizer-small-loop.md`

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 未修改 `docs/03` 契约字段；复用现有 `SnapshotContent`、`DispatchPlan`、`BenefitResult` |
| API 契约 | 暂未接入 `/optimization/runs` 与 `/dispatch-plans`，待下一小闭环 |
| 前端页面 | 暂无直接影响 |
| 算法 | 新增 MILP 求解、独立校验、收益基线 |
| 历史数据兼容 | 无落库与发布行为，不影响历史数据 |

**测试**
- 新增 `tests/unit/test_optimizer_engine.py`：12 项
- 覆盖：手工黄金样例、平价不动作、期末 SOC、零功率、衰减成本抑制循环、
  96 点求解性能、收益勾稽、校验器破坏测试
- 回归范围：`pytest` 112 项通过；`ruff check`、`mypy`、时钟红线、前端构建通过

**已知限制**
- 当前是纯算法小闭环，尚未落库创建 Snapshot / OptimizationRun / DispatchPlan
- 暂未实现不可行诊断结构化返回，后续接 API 时补齐
- `Q-02` 收益税费/基本电费口径与 `Q-04` 衰减成本取值依据仍待业务确认；
  目前按阶段一契约使用“电量费 - 上网收益 + 单位吞吐衰减成本”工程口径

**文档同步**
- [x] README 当前状态
- [x] `docs/07` 落地状态与变更记录
- [ ] `/optimization/runs` API 小闭环接入后更新接口示例

**回滚方案**
`git revert` 本次 S1-06 变更即可；无数据库迁移与外部副作用。

---

### [2026-08-05] S1-07 业务 API 小闭环

**类型**：功能实现 + 持久化扩展
**工作包**：S1-07，附带推进 S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-06 已完成纯算法优化内核，但计划、快照、收益尚未通过业务 API 落库和查询。
进入页面集成前，需要补齐从预测结果到优化任务、调度计划、收益摘要和驾驶舱聚合的主链路 API。

**变更内容**
- 新增 `snapshots`、`optimization_runs`、`dispatch_plans`、`dispatch_points`、`benefit_results` 表
- 新增 `OptimizationRepository`，集中处理快照、运行、计划、计划点和收益结果的持久化
- 新增 `POST /optimization/runs`：从 forecast 表读取负荷/PV 预测，组装 `SnapshotContent`，调用 MILP，并落库计划
- 新增 `GET /optimization/runs/{id}`、`GET /dispatch-plans/{id}`、`GET /dispatch-plans`
- 新增 `POST /dispatch-plans/{id}:publish`：只将计划置为 `PUBLISHED_SIMULATION`，不下发真实控制
- 新增 `POST /dispatch-plans/{id}:recalculate`：基于旧快照重算并新增版本，不覆盖原计划
- 新增 `GET /benefits/summary`、`GET /parks/{id}/overview`、`GET /parks/{id}/energy-flow`
- 新增 `GET /assets`、`PUT /assets/{id}/availability`，支持储能可用功率与状态更新
- 为本地算法包补充 `py.typed`，让 API 层类型检查可追踪 workspace 包
- 新增 S1-07 设计规格与实施计划文档

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 新增 5 张优化/计划/收益持久化表；不修改既有契约字段含义 |
| API 契约 | 补齐 S1-07 业务 API 小闭环；OpenAPI 自动暴露 |
| 前端页面 | S1-08 驾驶舱与 S1-09 调度页面已有可接入数据源 |
| 算法 | API 调用 S1-06 纯优化器，算法层仍不依赖业务层 |
| 历史数据兼容 | 当前未发布生产数据；重算和发布遵守只增不改，不覆盖旧计划 |

**测试**
- 新增 `tests/unit/test_optimization_repository.py`：仓储落库、列表版本倒序、发布幂等
- 新增 `tests/contract/test_optimization_contract.py`：创建优化任务、查询 run/plan/list、发布、重算、telemetry 隔离
- 新增 `tests/contract/test_business_api_contract.py`：收益摘要、overview、energy-flow、资产能力更新
- 回归范围：`pytest` 122 项通过；`ruff check`、`mypy`、时钟红线、前端构建通过

**已知限制**
- 优化任务仍是同步 API，尚未接入 Arq 编排
- 不可行诊断当前仍是预留字段，后续失败场景强化时补结构化诊断
- `overview` 与 `energy-flow` 为页面小闭环聚合接口，当前只展示最近 telemetry 与最近计划
- `Q-02` 收益税费/基本电费口径与 `Q-04` 衰减成本取值依据仍待业务确认

**文档同步**
- [x] README 当前状态与接口清单
- [x] `docs/07` 落地状态与变更记录
- [x] S1-07 设计规格：`docs/superpowers/specs/2026-08-05-s1-07-business-api-design.md`
- [x] S1-07 实施计划：`docs/superpowers/plans/2026-08-05-s1-07-business-api.md`

**回滚方案**
`git revert` 本次 S1-07 变更；数据库可删除新增的优化、计划、收益相关表。

---

### [2026-08-05] S1-08 驾驶舱小闭环

**类型**：前端页面实现 + API 集成验证
**工作包**：S1-08，附带推进 S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-07 已提供仿真时钟、园区概览、能源流、收益摘要与完整 96 点计划 API。
阶段一需要先形成一个可演示的首屏驾驶舱，让用户能在同一页面看清当前状态、未来 24 小时储能动作、
经济收益和风险提示。

**变更内容**
- 扩展前端 API client，新增 overview、energy-flow、benefit summary、dispatch plan list/detail 类型与方法
- 将 `apps/web` 首页替换为 S1-08 能源驾驶舱
- 接入 `/simulation/clock`、`/parks/{id}/overview`、`/parks/{id}/energy-flow`、`/benefits/summary`、`/dispatch-plans`
- 展示仿真时间、数据新鲜度、当前指标、能源流、当前/下一动作、24 小时调度时间轴、收益与风险提示
- 实现加载态、空态、错误态和数据延迟提示；前端仅格式化展示 API 数据，不计算权威收益或能量平衡
- 补充桌面、平板、手机单列响应式布局，避免窄屏裁切
- 新增 S1-08 设计规格与实施计划文档

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 无新增字段或表 |
| API 契约 | 复用 S1-07 已有接口，不修改契约 |
| 前端页面 | 首页成为 S1-08 驾驶舱；S1-09/S1-10 独立页面仍待后续 |
| 算法 | 无影响；调度数字仍全部来自 MILP 计划 API |
| 历史数据兼容 | 无写入行为，不影响历史计划 |

**测试**
- `npm run build` 通过；Vite 提示 ECharts chunk 超过 500 kB，未阻断构建
- 使用本地 API 生成 S01 场景、负荷/PV 预测和优化计划后，Chrome headless 截图验证桌面与移动端页面可正常渲染

**已知限制**
- 当前是单页驾驶舱，不包含调度计划详情页、预测页和仿真回放页
- 图表包体较大，后续可在页面拆分后做 ECharts 动态加载
- 页面默认读取 `park_demo_001`，多园区切换待后续工作包处理

**文档同步**
- [x] README 当前状态与前端说明
- [x] `docs/07` 落地状态与变更记录
- [x] S1-08 设计规格：`docs/superpowers/specs/2026-08-05-s1-08-dashboard-design.md`
- [x] S1-08 实施计划：`docs/superpowers/plans/2026-08-05-s1-08-dashboard.md`

**回滚方案**
`git revert` 本次 S1-08 前端与文档变更即可；无数据库迁移与外部副作用。

---

### [2026-08-05] S1-09 调度页面小闭环

**类型**：前端页面实现 + API 操作集成
**工作包**：S1-09，附带推进 S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-08 驾驶舱已经能展示计划摘要，但阶段一还需要一个可审阅计划细节的优化调度中心。
该页面需要让用户从计划版本进入完整 96 点明细，确认收益拆解和当前动作，并执行仿真发布或重算生成新版本。

**变更内容**
- 在 `apps/web` 增加“驾驶舱 / 调度中心”页面切换，并支持 `#/dispatch` 直达调度中心
- 新增调度 view model，集中处理状态文案、动作标签、发布按钮可用性和 96 点完整性提示
- 前端 API client 新增 `publishDispatchPlan()` 与 `recalculateDispatchPlan()`
- 调度中心展示计划版本列表、计划元信息、收益拆解、当前/下一动作、96 点联合曲线和 96 点明细表
- 发布按钮调用 `/dispatch-plans/{id}:publish`，只进入仿真执行状态，不下发真实控制
- 重算按钮调用 `/dispatch-plans/{id}:recalculate`，生成新计划版本并刷新列表
- 移动端改为单列审阅布局，宽表限制在表格滚动容器内
- 新增 S1-09 设计规格与实施计划文档

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 无新增字段或表 |
| API 契约 | 复用 S1-07 已有发布与重算接口，不修改契约 |
| 前端页面 | 首页新增调度中心模式；完整路由、预测页、仿真页仍待后续 |
| 算法 | 无影响；调度数字仍全部来自 MILP 计划 API |
| 历史数据兼容 | 重算生成新版本，不覆盖原计划 |

**测试**
- 新增 `tests/web/dispatch-view-model.test.ts`，覆盖动作标签、计划状态、发布按钮状态、当前点选择和 96 点完整性
- 新增 `npm run test:dispatch` 作为前端调度纯函数测试入口
- `npm run build` 通过；Vite 仍提示 ECharts chunk 超过 500 kB，未阻断构建
- 使用本地 API 数据完成桌面与移动端 Chrome headless 截图验证

**已知限制**
- 当前不做调度参数编辑表单，重算按原快照参数生成新版本
- 当前不做两版对比与 CSV 导出，`/dispatch-plans/{id}/export` 仍待后续
- 页面默认读取 `park_demo_001`，多园区切换待后续工作包处理

**文档同步**
- [x] README 当前状态与前端说明
- [x] `docs/07` 落地状态与变更记录
- [x] S1-09 设计规格：`docs/superpowers/specs/2026-08-05-s1-09-dispatch-page-design.md`
- [x] S1-09 实施计划：`docs/superpowers/plans/2026-08-05-s1-09-dispatch-page.md`

**回滚方案**
`git revert` 本次 S1-09 前端与文档变更即可；无数据库迁移与外部副作用。

---

### [2026-08-05] S1-10 预测与仿真页小闭环

**类型**：前端页面实现 + API 集成验证
**工作包**：S1-10，附带推进 S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-08/S1-09 已覆盖驾驶舱和调度中心，但阶段一页面集成还缺预测中心与场景仿真的最小形态。
进入 S1-11 自动编排前，需要能在页面上看到预测任务、预测曲线、场景列表，并能触发 1 个仿真日的场景运行。

**变更内容**
- 在 `apps/web` 增加“预测仿真”页面切换，并支持 `#/forecast` 直达
- 前端 API client 新增 forecast run、forecast detail、scenario list、scenario run 类型与方法
- 新增预测/场景 view model，集中处理目标文案、运行状态、96 点完整性、场景类型与运行摘要
- 页面展示预测任务列表、模型版本、预测区间、MAE/RMSE/WAPE、96 点预测曲线
- 页面展示 S01-S06 场景卡片、固定随机种子、版本和描述
- 场景按钮调用 `/scenarios/{id}:run`，按当前仿真日期运行 1 个仿真日
- 新增 S1-10 设计规格与实施计划文档

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 无新增字段或表 |
| API 契约 | 复用 S1-04/S1-05 已有场景与预测接口，不修改契约 |
| 前端页面 | 首页新增预测仿真模式；复杂参数编辑和异步队列页仍待后续 |
| 算法 | 无影响；预测值仍全部来自预测服务 API |
| 历史数据兼容 | 场景运行通过 simulator 固定种子生成 telemetry，重复运行保持幂等 upsert |

**测试**
- 新增 `tests/web/forecast-scenario-view-model.test.ts`，覆盖预测目标、运行状态、96 点完整性、场景类型和运行摘要
- 新增 `npm run test:forecast` 作为前端预测/场景纯函数测试入口
- `npm run build` 通过；Vite 仍提示 ECharts chunk 超过 500 kB，未阻断构建
- 使用本地 API 数据完成桌面与移动端 Chrome headless 截图验证

**已知限制**
- 当前不做场景参数编辑，只展示并运行已有场景
- 当前不做 P10/P90、GBDT 增强模型或多模型对比
- 当前场景运行是同步 API 入口，尚未接入 S1-11 自动任务编排

**文档同步**
- [x] README 当前状态与前端说明
- [x] `docs/07` 落地状态与变更记录
- [x] S1-10 设计规格：`docs/superpowers/specs/2026-08-05-s1-10-forecast-scenario-design.md`
- [x] S1-10 实施计划：`docs/superpowers/plans/2026-08-05-s1-10-forecast-scenario.md`

**回滚方案**
`git revert` 本次 S1-10 前端与文档变更即可；无数据库迁移与外部副作用。

---

### [2026-08-05] S1-11 单日日前任务编排小闭环

**类型**：后端编排 API + 契约测试
**工作包**：S1-11，附带推进 S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-04 到 S1-10 已经分别打通场景、预测、优化、发布和页面展示，但主链路仍需要人工逐个调用。
阶段一验收要求连续仿真运行，第一步是形成可被任务调度器调用的单日日前编排入口。

**变更内容**
- 新增 `POST /workflows/day-ahead:run`
- 编排步骤：运行确定性场景 → 创建负荷预测 → 创建 PV 预测 → 创建 MILP 优化计划 → 发布至仿真执行态
- 支持显式 `plan_date`，缺省时取仿真时钟当前日期
- 支持指定 `scenario_id`、`history_days` 与初始 SOC
- 返回场景运行摘要、预测任务 ID、优化任务 ID、计划 ID、计划状态、96 点数和净收益
- 新增 S1-11 设计规格与实施计划文档

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 无新增字段或表 |
| API 契约 | 新增 `/workflows/day-ahead:run`，已登记 `docs/03` |
| 前端页面 | 暂未新增页面入口，S1-10 场景页仍可手动运行单个场景 |
| 算法 | 编排调用既有预测器与 MILP 优化器，不改变算法 |
| 历史数据兼容 | 重复编排会新增计划版本，不覆盖旧计划；telemetry 仍 upsert 幂等 |

**测试**
- 新增 `tests/contract/test_day_ahead_workflow_contract.py`
- 覆盖：显式计划日成功编排并发布 96 点计划；缺省计划日来自仿真时钟

**已知限制**
- 当前是同步 API 小闭环，尚未接 Arq 或后台定时器
- 当前只编排 1 个计划日，尚未实现 7 个仿真日连续运行
- 当前不推进执行点与日终复盘，后续需补仿真执行器与收益复盘

**文档同步**
- [x] `docs/03` API 清单
- [x] README 当前状态与接口清单
- [x] `docs/07` 落地状态与变更记录
- [x] S1-11 设计规格：`docs/superpowers/specs/2026-08-05-s1-11-day-ahead-workflow-design.md`
- [x] S1-11 实施计划：`docs/superpowers/plans/2026-08-05-s1-11-day-ahead-workflow.md`

**回滚方案**
`git revert` 本次 S1-11 后端与文档变更即可；无数据库迁移与外部副作用。

---

### [2026-08-05] S1-11 连续运行与执行复盘小闭环

**类型**：后端编排增强 + 执行点持久化 + 复盘 API
**工作包**：S1-11，附带推进 S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
单日日前编排已能串起场景、预测、优化和仿真发布。阶段一验收还需要连续仿真日运行，
并能在日维度查看计划执行点与收益复盘。

**变更内容**
- `POST /workflows/day-ahead:run` 新增 `run_days`，支持 1—30 个连续仿真日
- 新增 `execution_points` 表，按 `(plan_id, ts)` 幂等 upsert
- 新增 `ExecutionRepository`，将已发布 MILP 计划点复制为仿真实际执行点
- 最小执行语义：`actual_kw = planned_kw`、`actual_soc_percent = planned_soc_percent`、`status = ON_TRACK`
- 新增 `GET /reviews/daily`，返回计划状态、96 点执行点和已落库收益摘要
- 更新 S1-11 设计规格与实施计划文档

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 新增 `execution_points` 表 |
| API 契约 | `/workflows/day-ahead:run` 支持 `run_days`；新增 `/reviews/daily` |
| 前端页面 | 暂未新增复盘页，API 已可供后续页面接入 |
| 算法 | 无影响；执行点来自已发布 MILP 计划 |
| 历史数据兼容 | 计划仍只增不改；执行点按 `(plan_id, ts)` 幂等 upsert |

**测试**
- 扩展 `tests/contract/test_day_ahead_workflow_contract.py`，覆盖 7 个连续仿真日
- 新增 `tests/contract/test_daily_review_contract.py`，覆盖 96 点执行点与收益复盘

**已知限制**
- 执行点当前等于计划点，尚未注入偏差、故障或未执行状态
- 复盘当前仅日维度，不做周/月与机会损失
- 尚未实现后台 scheduler；连续运行仍由 API 显式触发

**文档同步**
- [x] `docs/03` API 清单
- [x] README 当前状态与接口清单
- [x] `docs/07` 落地状态与变更记录
- [x] S1-11 连续运行设计规格：`docs/superpowers/specs/2026-08-05-s1-11-continuous-execution-design.md`
- [x] S1-11 连续运行实施计划：`docs/superpowers/plans/2026-08-05-s1-11-continuous-execution.md`

**回滚方案**
`git revert` 本次 S1-11 连续运行与复盘变更；数据库可删除新增的 `execution_points` 表。

---

### [2026-08-05] S1-12 阶段一验收脚本小闭环

**类型**：验收脚本 + 报告生成 + 回归验证
**工作包**：S1-12
**提出人**：项目推进
**审核人**：待确认

**背景**
S1-11 已支持连续仿真运行、执行点和日复盘。阶段一需要一个可重复运行的验收入口，
把关键场景一次性跑完并输出可归档报告。

**变更内容**
- 新增 `scripts/run_stage1_acceptance.py`
- 默认执行 `scn_S01` 连续 7 个仿真日
- 默认执行 `scn_S02`—`scn_S06` 各 1 个仿真日
- 验收检查：计划状态为 `PUBLISHED_SIMULATION`、计划 96 点、执行点 96 点、净收益为正
- 输出 JSON 报告，包含每个场景、每日计划 ID、状态、点数、执行点数、净收益和错误列表
- 新增 S1-12 设计规格与实施计划文档

**影响面**

| 对象 | 影响 |
|---|---|
| 数据模型 | 无新增字段或表 |
| API 契约 | 无新增接口，调用既有 workflow 与复盘能力 |
| 前端页面 | 无直接影响 |
| 算法 | 无影响；验收脚本不计算调度数字 |
| 历史数据兼容 | 默认使用临时 SQLite 数据库，不污染开发库 |

**测试**
- 新增 `tests/unit/test_acceptance_report.py`
- 实际运行：`uv run python scripts/run_stage1_acceptance.py --output .tmp/stage1_acceptance.json`
- 验收报告 `passed=true`

**已知限制**
- 当前只输出 JSON，不生成 PDF/Word
- 当前不做 UI 自动化截图
- 当前不注入执行偏差和故障，执行点仍为阶段一最小 `ON_TRACK` 语义

**文档同步**
- [x] README 快速开始与状态表
- [x] `docs/07` 落地状态与变更记录
- [x] S1-12 设计规格：`docs/superpowers/specs/2026-08-05-s1-12-acceptance-runner-design.md`
- [x] S1-12 实施计划：`docs/superpowers/plans/2026-08-05-s1-12-acceptance-runner.md`

**回滚方案**
`git revert` 本次 S1-12 脚本、测试与文档变更即可；无数据库迁移与外部副作用。

---

### [2026-08-06] 前端预测仿真页闭环与电价展示优化

**类型**：前端体验 + 一阶段闭环入口优化
**工作包**：阶段一页面补强
**提出人**：项目推进
**审核人**：待确认

**背景**
预测仿真页原先点击 S01-S06 场景只调用场景时序生成接口，不会自动创建新的负荷预测、
光伏预测和调度计划，导致用户切换场景后看到的预测曲线不变化。同时页面未展示当前生效电价，
用户无法从页面确认峰谷套利计划使用了哪套电价输入。

**变更内容**
- 预测仿真页场景按钮改为调用 `POST /workflows/day-ahead:run`
- 工作流完成后自动刷新并选中新生成的负荷预测任务
- 刷新按钮在加载中显示“刷新中...”并禁用
- 新增当前电价输入展示，显示电价方案、演示/正式标识、购电价范围、上网电价和时段价格
- 新增前端类型：日前工作流结果、电价方案、电价时段
- 新增视图模型摘要函数：工作流结果摘要、电价方案摘要

**影响面**

| 对象 | 影响 |
|---|---|
| API 契约 | 无新增接口，复用既有 workflow 与 tariff API |
| 前端页面 | 预测仿真页从“只运行场景”升级为“运行场景并生成日前计划” |
| 优化算法 | 无影响，电价仍由后端快照进入 MILP |
| 数据模型 | 无新增字段或表 |

**测试**
- 扩展 `tests/web/forecast-scenario-view-model.test.ts`
- 验证工作流运行摘要与电价摘要

**已知限制**
- 页面运行工作流后默认选中新生成的负荷预测；光伏预测可在预测任务列表中切换查看
- 电价当前只展示生效方案，不提供页面写入电价方案
- 仍是一阶段日前闭环，不实现滚动优化或真实设备控制

---

### [2026-08-06] 预测仿真页三输入并列图与方案切换

**类型**：前端体验 + 本地联调修复
**工作包**：阶段一页面补强
**提出人**：项目推进
**审核人**：待确认

**背景**
用户反馈预测仿真页刷新后点击方案出现 404，且页面希望按业务输入组织为：
左侧切换 S01-S06 场景方案，右侧并列展示负荷、光伏、电价三张输入曲线。

**变更内容**
- 预测仿真页左侧改为“场景方案”列表，点击方案直接运行完整日前闭环
- 右侧固定展示三图：负荷预测曲线、光伏预测曲线、电价输入曲线
- 新增最新负荷/PV预测配对选择逻辑，刷新后自动显示最新成对输入
- 电价从时段方案展开为 96 个 15 分钟点并以柱状图展示
- 新增 `POST /workflows/day-ahead/run` 作为无冒号别名，前端改用该路径以规避开发代理 404
- 本地 8000 端口旧 API 进程未暴露 workflow/tariff 接口，已重启为当前项目 API 并指向 `.tmp/dev-api.db`

**测试**
- 扩展并通过 `tests/web/forecast-scenario-view-model.test.ts`
- 本地接口复测：`GET /api/v1/tariffs/current` 返回 200
- 本地接口复测：`POST /api/v1/workflows/day-ahead:run` 返回 201

**已知限制**
- 页面当前展示最近一组负荷/PV预测；不提供历史预测版本对比
- 电价仅展示当前生效方案，不在页面编辑电价

---

### [2026-08-10] Smart Solar iSolarCloud Overview 视觉校准

**类型**：独立前端原型视觉改造
**工作包**：Smart Solar 大屏 Overview
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 重做中央电网、厂房、光伏与储能等距设备场景
- 固定展示流向为电网与储能供给负荷，光伏 0 W 支路保持未激活
- 新增青色方向虚线与运动粒子，仅表达本地演示状态
- 收紧三栏、图表、故障环、KPI 指标带和底部四页导航比例
- 增加 1280 x 720 紧凑视口适配，避免右栏裁切与页面滚动

**数据与控制边界**
- 全部数值为本地原型展示数据，不做前端权威收益或能量计算
- 不连接真实设备，不包含充电桩或 V2G

**验证**
- `Smart Solar` 单元测试 4 项通过
- `Smart Solar` 生产构建通过
- 浏览器验证四页切换、设备素材加载、流动动画和无横纵向滚动

---

### [2026-08-11] Smart Solar Overview 能量流折线校准

**类型**：独立前端原型视觉修复
**工作包**：Smart Solar 大屏 Overview
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 将自由坐标折线改为设备锚点驱动的线路模型
- 电网与光伏接入中央汇流点，中央汇流点短接负荷
- 储能从右侧底座出线，经右下回路接入负荷
- 移除穿过储能区域的长斜线和厂房右侧垂直落线
- 保持电网、储能向负荷流动，光伏 0 W 支路不激活

**验证**
- 新增线路起止锚点拓扑测试
- 在 1560 x 816 参考尺寸下完成原图对比

---

### [2026-08-13] Overview 统计图比例与周期切换

**类型**：前端展示修复 + 后端仿真链路运行
**工作包**：Smart Solar 大屏 Overview
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- 删除概览页“系统状态”卡片，右侧保留“电站评分 / 节点电价 / 电量统计”，与左侧三块内容保持同一高度节奏
- 将收益统计、电量统计的“日 / 月 / 季度”从静态标签改为可点击切换按钮
- 收益统计按后端 `benefits/trend` 返回的 MILP 日收益记录做日、月、季度展示聚合
- 电量统计切换控件已接入页面状态；当前数值仍使用后端概览电量口径，不在前端伪造月/季度权威电量
- 运行 `2026-08-13` 起连续 7 天日 ahead 链路，生成并发布仿真计划，单日计划均为 96 点

**验证**
- `npm --prefix apps/web exec vitest run -- src/viewModel.test.ts src/overview-panel-contract.test.ts`
- `npm --prefix apps/web run build`
- `POST /api/v1/workflows/day-ahead/run` 返回 7 天计划，首日净收益 829.01 元
- `GET /api/v1/benefits/trend?park_id=park_demo_001&days=30` 返回 `source=SIMULATION_MILP`

---

### [2026-08-13] Overview 左右列卡片放大与间距调整

**类型**：前端布局修复
**工作包**：Smart Solar 大屏 Overview
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- 左右两列从固定高度堆叠改为三行网格布局，让 6 张卡片共同吃满列高度
- 放大电站评分、当日故障统计、节点电价、功率曲线、收益统计、电量统计卡片尺寸
- 增加左右列卡片之间的垂直间距，并略微加宽左右列宽度
- 移除图表容器内联最小高度，让图表跟随卡片空间自适应填充
- 保留 760px 以下高度窗口的紧凑适配，避免小屏重叠

**验证**
- `npm --prefix apps/web exec vitest run -- src/viewModel.test.ts src/overview-panel-contract.test.ts`
- `npm --prefix apps/web run build`

---

### [2026-08-14] 策略页历史/今日/明日曲线分层展示

**类型**：后端只读聚合接口 + 前端策略页展示重构
**工作包**：Smart Solar 大屏 Strategy
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- 新增 `GET /api/v1/parks/{park_id}/strategy-day-view?day=YYYY-MM-DD`
- 后端按 `day_status=HISTORY/TODAY/FUTURE` 返回策略页所需曲线：负荷、光伏、电价、储能功率、SOC
- 历史日返回完整实际曲线与预测/计划曲线；今日返回完整预测/计划曲线与截止当前 15 分钟的实际曲线；未来日不返回实际值
- 策略页左侧改为输入曲线：负荷实际/预测、光伏实际/预测、电价
- 策略页右侧改为储能执行与计划：计划/实际储能功率、计划/实际 SOC
- 前端只渲染后端返回的 `null` 断点，不补未来实际值，不计算权威收益或电量
- 策略页定时刷新策略日视图，由后端 Clock 决定今日实际曲线的 15 分钟截断点

**契约影响**
- `docs/03-DOMAIN_AND_API_CONTRACTS.md` 已新增策略日视图接口与实际曲线截断规则
- `tests/contract/test_business_api_contract.py` 新增历史/今日/未来三状态契约测试

**验证**
- `uv run pytest tests/contract/test_business_api_contract.py -q`
- `npm --prefix apps/web exec vitest run -- src/viewModel.test.ts src/overview-panel-contract.test.ts`
- `npm --prefix apps/web run build`
### [2026-08-17] 撤回轻微偏差型执行仿真器
**类型**：架构决策撤回
**提出人**：用户反馈
**审核人**：用户确认
**撤回内容**
- 删除轻微偏差型执行仿真器、历史回填脚本和对应说明文档。
- 执行层暂时恢复为计划功率跟随模式：`actual_kw = planned_kw`，SOC 仍按储能物理公式独立演化。
- 后续正确方向改为“基于真实负荷、真实光伏和计划并网目标的执行重放”，详见执行层重构计划文档。
**边界说明**
- 本次撤回不修改 MILP 输入、优化目标、收益口径或 API 字段。
- 本次不连接真实设备控制通道，不实现滚动优化，不引入需求响应或多储能。

---

### [2026-08-17] 执行层改为计划基准与显式策略修正
**类型**：后端执行语义调整 + 前端策略页文案同步
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- 新增执行控制器：默认以已发布日前 MILP 储能功率 `P_plan` 作为执行基准。
- 只有显式执行策略触发时才偏离计划，包括购电上限、终端 SOC 保护、设备功率/SOC/可用能力边界。
- 新增 96 点执行回放服务，使用当天真实负荷与真实光伏作为执行层输入；缺少真实遥测时不把预测值写作实测值，退回计划跟随兼容语义。
- `execution_points.actual_kw` 当前语义明确为执行功率，等同 `P_actual = P_command`；后续真实 PCS 接入后再拆分命令与反馈。
- 工作流请求新增可选 `execution_grid_import_cap_kw`，用于执行层限购目标测试，不改变 MILP 计划本身。
- 策略页右侧曲线文案从“实际储能功率/实际 SOC”调整为“执行功率/执行 SOC”。

**验证**
- `uv run pytest tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py -q`
- `uv run pytest tests/contract/test_daily_review_contract.py tests/contract/test_day_ahead_workflow_contract.py tests/contract/test_business_api_contract.py -q`

---

### [2026-08-17] 储能切换惩罚与 15 分钟电价平滑
**类型**：优化模型抗抖调整 + 历史回测刷新
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- `OptimizationParameters` 新增 `storage_switch_cost_yuan_per_transition`，默认每次充/放方向切换惩罚 25。
- MILP 新增相邻时段 `storage_mode` 切换变量，并在目标函数中加入切换成本。
- 动态电价进入统一 96 点曲线后，增加 3 点中心滑动平均，减少 15 分钟电价毛刺导致的短周期套利。
- 日前 workflow 参数版本更新为 `opt-param-v2`，并将求解上限提高到 180 秒，以适配新增切换变量后的模型规模。
- 已用新模型重跑 `2026-01-15` 至 `2026-08-17` 历史计划；其中 `2026-06-14` 至 `2026-08-17` 在 `opt-param-v2` 下补跑完成。

**抽查结果**
- `2026-08-13`：最新计划 `plan_20260813_ac86af3b_v17`，计划相邻充/放直接切换次数 0，执行偏离计划 45 点。
- `2026-08-14`：最新计划 `plan_20260814_357ed748_v14`，计划相邻充/放直接切换次数 0，执行偏离计划 41 点。
- `2026-08-17`：最新计划 `plan_20260817_13901876_v6`，计划相邻充/放直接切换次数 0，执行偏离计划 53 点。

**验证**
- `uv run pytest tests/unit/test_optimizer_engine.py tests/contract/test_dynamic_tariff_contract.py tests/contract/test_day_ahead_workflow_contract.py tests/contract/test_daily_review_contract.py tests/contract/test_business_api_contract.py -q`
- `uv run ruff check packages/domain-models/src/energy_domain/optimization.py apps/optimizer/src/energy_optimizer/model.py apps/simulator/src/energy_simulator/dynamic_tariff.py apps/api/src/energy_api/modules/optimization/router.py tests/unit/test_optimizer_engine.py tests/contract/test_dynamic_tariff_contract.py`
- `npm --prefix apps/web run build`

---

### [2026-08-17] 历史执行回放按真实负荷/光伏重跑
**类型**：执行层语义修正 + 历史回测刷新
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- 修正执行控制器默认语义：以 `P_plan` 为基准，但默认使用当日真实负荷/光伏校验并跟踪日前计划对应的并网业务目标。
- 当实际负荷/光伏偏差导致计划业务目标不可完全满足时，执行层在功率、SOC、终端目标等边界内修正执行功率，并用 `DEVIATED` 标记不可达点。
- 显式购电上限比计划并网目标更严格时，购电上限覆盖计划并网目标，不因原并网目标偏离而误判失败。
- 已在正式库重跑 `2026-01-15` 至 `2026-08-17` 共 215 个历史/当日计划与执行点。

**抽查结果**
- `2026-08-13`：最新计划 `plan_20260813_f854a988_v16`，58 个点执行功率偏离计划，50 个点 `DEVIATED`。
- `2026-08-14`：最新计划 `plan_20260814_dbfffb05_v13`，44 个点执行功率偏离计划，65 个点 `DEVIATED`。
- `2026-08-17`：最新计划 `plan_20260817_6171da86_v5`，54 个点执行功率偏离计划，55 个点 `DEVIATED`。

**验证**
- `uv run pytest tests/unit/test_execution_controller.py tests/unit/test_execution_replay.py tests/unit/test_execution_repository.py -q`
- `uv run pytest tests/contract/test_daily_review_contract.py tests/contract/test_day_ahead_workflow_contract.py tests/contract/test_business_api_contract.py -q`
---
### [2026-08-18] 策略页所有曲线统一 97 点并补充日内修正文档

**类型**：后端展示口径修正 + 前端图表样式调整 + 中文学习文档
**提出人**：用户反馈
**审核人**：待确认

**变更内容**
- `/parks/{park_id}/strategy-day-view` 中负荷、光伏、电价、储能功率和 SOC 曲线统一返回 97 个展示点，使所有图表横轴对齐到次日 00:00。
- 负荷、光伏、电价、储能功率底层仍为 96 个 15 分钟区间量；第 97 点仅复制最后一个区间值用于展示对齐，不改变 MILP、预测、遥测或电价底层语义。
- 今日实际曲线仍遵守 cutoff 规则：未发生区间返回 `null`，不伪造未来实际值；只有当一天 96 个区间全部发生后才补齐第 97 个实际点。
- 策略页电价曲线和 SOC 曲线由阶梯线改为普通点线；储能功率仍保留区间功率的柱状/阶梯展示语义。
- 横轴刻度支持 97 点曲线，真正的 `24` 刻度显示在最后一个展示点。
- 新增详细中文文档 `docs/09-INTRADAY_EXECUTION_ADJUSTMENT_GUIDE_ZH.md`，系统说明日前计划、日内执行修正、终端 SOC 保护、执行偏差和 97 点展示口径。

**验证**
- `uv run pytest tests/contract/test_business_api_contract.py::test_strategy_day_view_splits_history_today_and_future_curves tests/contract/test_business_api_contract.py::test_strategy_day_view_soc_curve_is_continuous_across_days -q`
- `npm --prefix apps/web exec vitest run src/viewModel.test.ts`

---
---

### [2026-08-19] 能源页今日汇总改为截至当前仿真时刻

**类型**：后端展示口径修正  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- `/parks/{park_id}/display-summary?day=今日` 不再返回整天 96 点累计，而是按当前仿真时刻对应的策略页 TODAY 截止点聚合。
- 能源页“今日能源协同运行”“今日能量流向”“光伏去向”“今日循环”等继续使用同一个后端聚合结果，因此会随今日截止点同步变化。
- 历史日期仍按整天 96 点汇总；未来日期不提前生成实际累计。
- 截止点复用阶段一固定 96 点演示日网格，保证与 `/parks/{park_id}/strategy-day-view?day=今日` 的 `cutoff_index` 一致。

**验证**
- `uv run pytest tests/contract/test_business_api_contract.py::test_display_summary_for_today_stops_at_strategy_today_cutoff -q`
- `uv run pytest tests/contract/test_business_api_contract.py -q`

---

### [2026-08-19] 实时曲线按德国本地时间显示并增加 15 分钟刷新

**类型**：后端展示口径修正 + 前端刷新与图表格式调整  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 修正能源页今日汇总的截止时间：今日数据按后端 Clock 当前德国时间截止，不再因固定演示网格与夏令时偏移混用而落后一小时。
- 策略页仍保持阶段一固定 96 点底层展示网格，前端时间标签统一转换为 `Europe/Berlin` 本地显示时间，确保悬浮/横轴时间跟右上角时间一致。
- 概览、能源、策略页面共享的主数据增加 15 分钟自动刷新；后台刷新不切回整屏加载态。
- 概览、能源、策略的实时曲线 tooltip 数值统一显示为整数；电价和收益等非实时曲线不强制取整。
- 概览页实时曲线标识从 `5min` 修正为 `15min`。

**现场核对**
- 右上角时间 `05:11` 时，曲线应显示到最近完成的 15 分钟点 `05:00`。
- 5196 实测：能源页最后点显示 `05:00`，策略页最后实际点按德国本地时间显示 `05:00`。

**验证**
- `uv run pytest tests/contract/test_business_api_contract.py -q`
- `npm --prefix apps/web exec vitest run -- src/overview-panel-contract.test.ts`
- `uv run ruff check apps/api/src/energy_api/modules/dashboard/router.py tests/contract/test_business_api_contract.py`
- `npm --prefix apps/web run build`

---

### [2026-08-20] 策略页设备参数卡片可读性改造与前端输入校验

**类型**：前端 UI/UX 优化（不含后端口径变更）  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 设备参数卡片增加前端输入校验：储能容量/充放电功率/并网容量必须大于 0，SOC 上下限限定在阶段一约定的 10%~90% 且下限必须小于上限，充放电效率限定 0%~100%，上网限额不得为负且不得超过并网容量；校验失败时对应输入框标红、卡片内联显示首条错误并禁用保存按钮。
- SOC 上下限非法（越出 10%~90% 或下限不小于上限）时，两个 SOC 输入框同时标红提示。
- 修复充放电效率浮点显示问题（`0.95 * 100` 原显示为 `95.00000000000001`，现归整为一位小数）。
- 清空输入框产生的 `NaN` 不再写入受控组件 value，统一由校验提示“存在未填写或非数字的参数”。
- 隐藏数字输入框原生增减箭头（`.config-input input[type="number"]`）。
- 设备参数卡片字号从 10px 提升至 12px；输入框统一为 64px 等宽并右对齐；表单与网格间距收紧并隐藏细微滚动条（webkit/Firefox 均处理，内容仍可滚动以防极端小屏裁切），卡片内容一屏内完整显示；保存按钮降级为描边次级样式，与“生成并应用计划”主按钮区分权重。
- 上述可读性样式提升到 `.strategy-config-form` 层级，策略配置卡片与设备参数卡片保持一致：12px 标签、64px 等宽右对齐输入框（含时间输入框）、开关与注释字号同步提升、同样隐藏滚动条；“查看已有计划”“生成并应用计划”“保存设备参数”三个按钮统一为描边次级样式。

**验证**
- `npm --prefix apps/web run build`
- `npm --prefix apps/web exec vitest run`（3 个失败为用例自身遗留问题：`overview-panel-contract.test.ts` 的 `readFileSync(new URL(...))` 环境报错、`viewModel.test.ts` 两条与本次改动无关的既有断言差异）

---

### [2026-08-20] 单日日前计划跨日接续执行 SOC

**类型**：后端工作流物理状态连续性修复
**问题**：分开触发相邻日期的日前工作流时，默认初始 SOC 会把下一日重置为 50%。
**修复**：优先读取上一日最新执行终点 SOC；只有不存在上一日计划时才使用请求中的初始 SOC。历史计划不覆盖，重跑产生新版本。
**验证**：`uv run pytest tests/contract/test_business_api_contract.py::test_separate_day_ahead_runs_continue_from_previous_execution_soc -q`

---

### [2026-08-20] 跨日 SOC 修复后的全量日前计划重优化

**类型**：正式库历史计划重跑
**范围**：`park_demo_001`，2026-01-01 至 2026-10-21，共 294 天
**结果**：按日期顺序新增 294 个阶段一峰谷套利计划版本；原有版本保留。每个新计划含 96 个计划点和 96 个执行点，跨日初始 SOC 与上一日执行终点一致。
**边界**：2026-10-22 至 2026-12-31 暂未重跑，当前 ENTSO-E 动态电价缓存仅覆盖至 2026-10-21；未使用替代电价或修改模型口径。
**验证**：数据库连续性校验无异常；2026-08-17 与 2026-08-18 策略接口的 0 点计划/实际 SOC 均为 10%，并与前一日终点匹配。

---

### [2026-08-20] 恢复实际负荷/光伏驱动的日内执行修正

**类型**：执行控制器语义修复 + 历史执行回放刷新
**问题**：重优化后执行层未启用日前计划并网目标跟踪，实际负荷/光伏偏差被电网直接吸收，执行功率和执行 SOC 与计划曲线重叠。
**修复**：在执行承诺快照中显式启用 `track_planned_grid`；执行层按 `实际负荷 - 实际光伏 - 日前计划并网净功率` 计算目标储能功率，并继续服从物理边界、终端 SOC 保护和其他承诺约束。修正点记录 `PLANNED_GRID_CORRECTION`。
**结果**：正式库 2026-01-01 至 2026-10-21 共 294 天重新生成执行结果；294 天均出现计划/执行 SOC 差异，共 22,157 个区间触发计划并网目标修正。原计划版本仍保留。
**验证**：执行控制器、执行回放和日前工作流回归测试通过；策略接口 2026-08-17 / 2026-08-18 返回修正原因码，跨日 SOC 连续性无异常。

---

### [2026-08-20] 历史执行记录按储能 P_plan 口径全量回放

**类型**：执行语义纠偏 + 历史派生数据重算  
**提出人**：用户反馈  
**审核人**：用户确认

**变更内容**
- 历史回放以日前储能功率 `P_plan` 为默认跟随目标；不再继承历史快照中的 `track_planned_grid=true`，因此不会再产生 `PLANNED_GRID_CORRECTION`。
- 新生成计划的执行承诺默认不启用并网计划跟随；需量购电上限、需求响应承诺及日末 SOC 目标/容差仍按统一执行控制器生效。
- 全量重算只覆盖每个日期最新计划的 `execution_points` 派生结果；遥测、预测、输入快照和已发布计划版本均保持不变。
- 分月事务回放时，每月首日读取上一个自然日最新执行终点 SOC，保证跨月状态连续。

**验证**
- `tests/unit/test_historical_execution_replay.py` 覆盖历史快照关闭旧并网跟随开关。
- 全量回放后核验每个日期最新计划均有 96 个执行点，并核验相邻日执行 SOC 连续性。

---

### [2026-08-21] 永久删除计划并网功率跟随并统一四层决策解释

**类型**：执行控制语义修正 + 策略解释增强
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 删除 `track_planned_grid` 与 `planned_grid_deadband_kw` 配置及其控制分支；第四层固定为“日前储能计划跟随”，不再跟随计划电网功率。
- 实际负荷/光伏偏差由电网功率吸收；电网计划/实际字段继续保留用于展示和审计，但不再作为储能控制目标。
- 历史执行记录若含旧的 `PLANNED_GRID_CORRECTION`，自动重新按日前储能功率 `P_plan` 回放，避免旧语义继续出现在页面。
- 日前策略原因码改为专门中文解释并携带数值证据；`PV_CURTAILMENT` 展示预测光伏、预测负荷、储能吸收、计划上网和计划弃光。
- 实际执行解释区分“修正发起层”和“最终限制层”：第 1 层物理安全、第 2 层业务承诺、第 3 层期末 SOC；第 4 层仅作为基准层展示。

**验证**
- 控制器、历史回放、策略点解释、日前工作流和业务接口契约测试通过。
- 前端策略点解释测试与 TypeScript 类型检查通过。
- 正式模拟库按 `2026-01-01` 至 `2026-12-31` 回放最新 365 个计划日，共更新 35,040 个执行点；最新计划中 `PLANNED_GRID_CORRECTION` 为 0。

---

### [2026-08-21] 精简策略点实际执行展示

**类型**：前端策略解释信息分层

**变更内容**
- 正常执行点仅展示实测负荷、实测光伏、实测净负荷、实际储能、实际 SOC 和计划偏差，并用一句话说明负荷/PV 偏差由电网吸收。
- 请求功率、实际购电、物理功率边界、期末 SOC 边界和业务目标偏差移入可折叠的“约束详情”。
- 发生储能功率偏差时，约束详情默认展开，突出修正发起层和最终限制层；正常点默认收起，减少视觉噪声。

**验证**
- 前端全量 49 项测试通过，TypeScript 检查通过，生产构建通过。

---

### [2026-08-21] 策略点解释细节进一步收敛

**类型**：策略页面信息展示调整

**变更内容**
- 移除选择策略日期旁的“96点”辅助数字，解释面板不展示额外点序号。
- 日前策略保留电价，移除“计划弃光”展示项。
- 缩小策略点解释区域的最小高度、内边距、列间距和标题间距。

**验证**
- 前端全量 50 项测试通过，TypeScript 检查和生产构建通过。

---

### [2026-08-21] 暂时隐藏策略点解释区域

**类型**：前端展示开关调整

**变更内容**
- 暂时从策略页隐藏时点解释整块区域，页面保留调度计划、图表和策略摘要。
- `StrategyPointExplanationPanel`、解释数据 hook、接口类型和后端解释逻辑均保留，后续可通过页面开关恢复。

**验证**
- 前端全量 50 项测试通过，TypeScript 检查和生产构建通过。

---

### [2026-08-21] 隐藏策略图表选中虚线的点序号

**类型**：策略图表交互展示调整

**变更内容**
- 双击或点击策略图表时间点后保留选中虚线。
- 关闭 ECharts 选中线默认显示的 `xAxis` 点序号，避免出现类似 `10`、`19` 的数字标签。

**验证**
- 前端全量 50 项测试通过，TypeScript 检查和生产构建通过。

---

### [2026-08-21] 调度计划图表与德国时区展示修正

**类型**：策略页面图表与交互调整
**提出人**：用户反馈
**变更内容**
- 将调度计划中的执行功率和计划功率统一为折线图，并新增电网功率图，展示计划/实际购电与上网功率。
- 移除策略页面图表的点击选点、双击选点、选中虚线和点序号；解释组件及相关代码保留。
- 删除日期选择器右侧的状态说明文字。
- 策略摘要、计划窗口和曲线时间统一按 `Europe/Berlin` 解析，兼容德国夏令时。
- 策略日视图的实际储能与执行记录按当前选择的计划版本读取，避免切换计划后仍显示旧计划执行数据。
**验证**
- 前端 51 项测试、TypeScript 检查、生产构建通过。
- 策略日视图契约测试、策略解释单元测试和后端 lint 通过。

---

### [2026-08-21] 电网功率图改为正负功率展示

**类型**：策略页面图表口径调整
**变更内容**
- 电网功率图仅展示一条实际电网功率曲线。
- 后端返回带符号的 `power_actual`：购电为正值，上网为负值。
- 计划购电、计划上网字段继续保留在接口中供审计，但不在该图中展示。

---

### [2026-08-21] 电价与金额统一为人民币口径

**类型**：电价契约修正 + 计费数据版本迁移 + 策略页展示增强
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 动态购电价统一按 `ENTSO-E EUR/MWh ÷ 1000 × 7.80 = CNY/kWh` 换算；动态电价 API 的 `unit` 改为 `CNY/kWh`，并返回可追溯的 `conversion` 说明。
- 优化快照、MILP 购电成本、收益核算和策略页电价曲线均使用同一组元/kWh价格；策略页电价曲线右端显示换算公式。
- 默认储能衰减成本、分时购电价和上网电价统一换算为元口径。
- 新增电价方案版本 `tariff_eu_de_lu_demo_2026_cny_v2`，生效日为 `2026-01-01`；旧 EUR 方案仅截止有效期并保留，历史计划、快照和收益结果未被覆盖。
- 契约与后端数据类型文档删除 EUR 过渡口径，明确所有 `*_yuan_*` 字段对应人民币单位。

**验证**
- `uv run pytest tests/contract/test_dynamic_tariff_contract.py -q`
- `uv run pytest tests/contract/test_day_ahead_workflow_contract.py -q --maxfail=1`
- `uv run ruff check apps/simulator/src/energy_simulator/dynamic_tariff.py apps/api/src/energy_api/modules/tariff/router.py apps/api/src/energy_api/seed/default_park.py migrations/versions/0008_cny_tariff_unification.py tests/contract/test_dynamic_tariff_contract.py`
- `npm --prefix apps/web exec vitest run src/strategyConfig.test.ts`
- `npm --prefix apps/web exec vite build`

---

### [2026-08-21] 全量历史计划级 SOC 级联重算
**类型**：历史回测与跨日状态连续性修正

**变更内容**
- 从 2026-01-01 起按日期顺序重新生成全年日前计划，每天使用前一日新的实际执行末 SOC 作为当天初始 SOC。
- 同步更新当天终端 SOC 承诺目标，保留原计划版本并创建新的级联重算版本。
- 每个新计划均使用实际负荷、实际光伏通过当前执行控制器回放。
- 将求解器小于 1e-6 的非负变量浮点残差归零，保留真实负值供领域校验拒绝。

**验证**
- 全年 365 天、35,040 个执行点完成回放。
- 365 个最新计划均有 96 个执行点。
- 364 个相邻日期的 SOC 连接全部连续，最大偏差 0。
- 实际末 SOC 与计划初始 SOC 的 ±5% 约束全年无超限。
- 原有日前计划版本未覆盖。

**已知遗留**
- `npm --prefix apps/web run build` 仍被既有 `overview-panel-contract.test.ts` 的 `statisticsAnchors` 缺失及 `EnergyStatistics` 参数类型不匹配阻断；本次策略页电价改动的聚焦测试和 Vite 应用打包均通过。

---

### [2026-08-21] 策略输入曲线峰值右对齐

**类型**：策略页展示一致性调整
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 负荷、光伏和电价曲线共用标题行布局：标题在左，峰值指标右对齐。
- 电价曲线的换算公式继续位于标题行最右侧。
- 不修改曲线数据、优化计算或接口。

**验证**
- `npm --prefix apps/web exec vitest run src/strategyConfig.test.ts`
- `npm --prefix apps/web exec vite build`

---

### [2026-08-21] 明日策略电网功率显示计划值

**类型**：策略页图表口径修正
**提出人**：用户反馈
**审核人**：用户确认

**变更内容**
- 历史日和今日的电网图继续显示实际带符号并网功率。
- 明日没有实际遥测时，电网图显示 `计划购电功率 - 计划上网功率`，正值表示购电、负值表示上网。
- 图例随日期状态显示“实际电网功率”或“计划电网功率”。

**验证**
- `npm --prefix apps/web exec vitest run src/strategyConfig.test.ts`
- `npm --prefix apps/web exec vite build`
