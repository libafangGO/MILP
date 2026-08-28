# 后端 API 接口数据类型与内容说明

> 范围：阶段一“峰谷套利闭环”当前后端 API。
> 基础路径：`/api/v1`。
> 统一响应：所有业务接口均返回 `Envelope<T>`。

## 策略时点解释接口

`GET /parks/{park_id}/strategy-day-view?day=YYYY-MM-DD&plan_id={plan_id}` 返回指定计划版本的策略曲线，并回显 `plan_id`、`plan_version` 和 `snapshot_id`。

`GET /parks/{park_id}/strategy-point-explanation?day=YYYY-MM-DD&slot=HH:MM&plan_id={plan_id}` 返回一个 15 分钟区间的日前计划解释和执行解释。`slot` 只允许 `00:00` 至 `23:45` 的 15 分钟边界；`24:00` 是展示终点，不是可选区间。

执行解释的 `source` 分为 `ACTUAL_EXECUTION_REPLAY`、`PLAN_FOLLOW_COMPATIBILITY` 和 `LEGACY_UNKNOWN`。只有第一种允许展示真实执行偏差与执行原因；兼容记录和历史未知记录必须明确显示缺少真实执行证据。

## 1. 统一响应结构

```json
{
  "request_id": "req_xxx",
  "data": {},
  "error": null
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `request_id` | string | 请求追踪 ID |
| `data` | object/null | 成功时返回业务数据 |
| `error` | object/null | 失败时返回错误 |
| `error.code` | string | 错误码 |
| `error.message` | string | 错误说明 |
| `error.details` | object | 错误上下文 |

## 2. 基础枚举与约定

| 枚举 | 值 | 说明 |
|---|---|---|
| `ClockMode` | `REAL` / `FIXED` / `SIMULATION` | 时钟模式 |
| `AssetType` | `STORAGE` / `PV` / `LOAD` | 阶段一资产类型 |
| `AssetStatus` | `NORMAL` / `DERATED` / `OUTAGE` | 设备状态 |
| `ForecastTarget` | `LOAD` / `PV` / `PRICE` | 预测对象；阶段一不实现电价预测模型 |
| `RunStatus` | `PENDING` / `RUNNING` / `SUCCEEDED` / `FAILED` | 任务状态 |
| `TariffLabel` | `VALLEY` / `FLAT` / `PEAK` / `SHARP` | 谷、平、峰、尖 |
| `ObjectiveProfile` | `STAGE_1_ARBITRAGE` / `ECONOMIC_OPTIMAL` / `DEMAND_CAPACITY_CONTROL` / `DEMAND_RESPONSE` / `COMPREHENSIVE_VALUE` | 调度策略；后四类为实验策略切换 |
| `TerminalSocPolicy` | `EQUAL_INITIAL` 等 | 期末 SOC 策略，阶段一默认回到初始 SOC |

核心符号：

| 项 | 约定 |
|---|---|
| 时间粒度 | 15 分钟，一天 96 点 |
| 时区 | `Europe/Berlin` |
| 负荷 | 正值用电，单位 kW |
| 光伏 | 正值发电，单位 kW |
| 储能功率 | `storage_power_kw` 正值放电，负值充电 |
| 电网购电 | `grid_import_kw` 非负 |
| 电网上网 | `grid_export_kw` 非负 |
| SOC | 0-100%，阶段一约束 10%-90% |
| 电价 | 元/kWh |
| 金额 | 元 |

## 3. 健康检查

### `GET /health`

用途：检查后端服务、环境和仿真时钟状态。

响应 `HealthData`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `status` | string | 当前固定为 `ok` |
| `environment` | string | 运行环境，如 `dev` / `test` |
| `clock_mode` | string | 当前时钟模式 |
| `sim_time` | string | 当前仿真时间，ISO 8601 带偏移量 |

## 4. 仿真时钟

### `GET /simulation/clock`

响应 `ClockState`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `mode` | `ClockMode` | 时钟模式 |
| `now` | string | 当前时间 |
| `speed` | number | 仿真倍速；0 表示手动步进 |
| `is_running` | boolean | 是否运行中 |
| `interval_minutes` | number | 阶段一固定 15 |

### `POST /simulation/clock:control`

请求 `ClockControlRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `action` | string | 是 | `START` / `PAUSE` / `SET_SPEED` / `STEP` / `ADVANCE` / `RESET` |
| `speed` | number/null | 否 | `SET_SPEED` 使用 |
| `steps` | integer/null | 否 | `STEP` 使用，前进多少个 15 分钟点 |
| `minutes` | integer/null | 否 | `ADVANCE` 使用 |
| `start` | string/null | 否 | `RESET` 目标时间 |

响应：`ClockState`。

## 5. 园区基础配置

### `GET /parks`

响应 `ParkList`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `items` | `Park[]` | 园区列表 |
| `total` | integer | 数量 |

### `GET /parks/{park_id}/configuration`

用途：读取园区、并网、资产、规格、测点、电价完整配置。

响应 `ParkConfiguration`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `park` | `Park` | 园区主数据 |
| `grid_connection` | `GridConnection` | 并网容量与上网限制 |
| `assets` | `Asset[]` | 资产列表 |
| `storage_spec` | `StorageSpec` | 储能规格 |
| `pv_spec` | `PvSpec` | 光伏规格 |
| `meter_points` | `MeterPoint[]` | 测点定义 |
| `tariff_plan` | `TariffPlan` | 当前生效电价方案 |

### `Park`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 园区 ID |
| `code` | string | 园区编码 |
| `name` | string | 园区名称 |
| `timezone` | string | 默认 `Europe/Berlin` |
| `status` | string | 园区状态 |

当前默认示例：`park_demo_001` / `EU-DE-LU-001` / `德国 DE-LU 演示工商业园区`。

### `GridConnection`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 并网点 ID |
| `park_id` | string | 园区 ID |
| `capacity_kw` | number | 变压器/并网容量 |
| `export_limit_kw` | number | 上网功率限制 |

当前默认示例：`capacity_kw=6000`，`export_limit_kw=500`。

### `Asset`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 资产 ID |
| `park_id` | string | 园区 ID |
| `type` | `AssetType` | `STORAGE` / `PV` / `LOAD` |
| `name` | string | 资产名称 |
| `rated_power_kw` | number | 额定功率 |
| `status` | `AssetStatus` | 设备状态 |
| `effective_from` | string | 生效起始时间 |
| `effective_to` | string/null | 生效结束时间 |

当前默认资产：

| ID | 类型 | 名称 | 额定功率 |
|---|---|---|---|
| `asset_storage_001` | `STORAGE` | 储能系统 #1 | 2000 kW |
| `asset_pv_001` | `PV` | 屋顶光伏 | 2000 kW |
| `asset_load_001` | `LOAD` | 园区总负荷 | 5000 kW |

### `StorageSpec`

| 字段 | 类型 | 说明 |
|---|---|---|
| `asset_id` | string | 储能资产 ID |
| `capacity_kwh` | number | 储能容量 |
| `soc_min_percent` | number | SOC 下限 |
| `soc_max_percent` | number | SOC 上限 |
| `eta_charge` | number | 充电效率 |
| `eta_discharge` | number | 放电效率 |
| `max_charge_kw` | number | 最大充电功率 |
| `max_discharge_kw` | number | 最大放电功率 |
| `degradation_cost_per_kwh` | number | 单位吞吐衰减成本，元/kWh |

当前默认示例：`4000 kWh`，SOC `10%-90%`，充/放效率 `0.95`，最大充/放电 `2000 kW`，衰减成本 `0.117 元/kWh`。

### `PvSpec`

| 字段 | 类型 | 说明 |
|---|---|---|
| `asset_id` | string | 光伏资产 ID |
| `installed_kwp` | number | 光伏装机容量 |
| `inverter_limit_kw` | number | 逆变器限功率 |

当前默认示例：`installed_kwp=2000`，`inverter_limit_kw=1800`。

### `MeterPoint`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 内部测点 ID |
| `asset_id` | string | 所属资产 ID |
| `code` | string | 业务编码 |
| `metric` | string | 指标枚举 |
| `unit` | string | 单位 |
| `external_code` | string/null | 外部系统编码 |

当前默认测点：

| `id` | `code` | 单位 | 外部编码示例 |
|---|---|---|---|
| `mp_load_total` | `park.load.total` | kW | `EMS.PARK.LOAD.TOTAL` |
| `mp_pv_power` | `pv.power.active` | kW | `EMS.PV.P` |
| `mp_grid_import` | `grid.power.import` | kW | `METER.GRID.IMPORT` |
| `mp_grid_export` | `grid.power.export` | kW | `METER.GRID.EXPORT` |
| `mp_storage_power` | `storage.power` | kW | `BMS.P` |
| `mp_storage_soc` | `storage.soc` | % | `BMS.SOC` |
| `mp_weather_irradiance` | `weather.irradiance` | W/m2 | `WEATHER.GHI` |
| `mp_weather_temperature` | `weather.temperature` | C | `WEATHER.TEMP` |
| `mp_weather_cloud_cover` | `weather.cloud_cover` | % | `WEATHER.CLOUD` |

## 6. 电价接口

### `GET /tariffs?park_id={park_id}`

响应 `TariffPlanList`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `items` | `TariffPlan[]` | 电价方案列表 |
| `total` | integer | 数量 |

### `GET /tariffs/current?park_id={park_id}&on_date={date}`

用途：读取指定日期生效的电价方案。`on_date` 不传时使用当前仿真日。

响应：`TariffPlan`。

### `GET /tariffs/dynamic?park_id={park_id}&day={date}`

用途：读取日前优化实际采用的 96 点动态购电价。`unit` 固定为 `CNY/kWh`，每个 `points[].price_yuan_per_kwh` 均为元/kWh；`conversion` 固定说明 `ENTSO-E EUR/MWh ÷ 1000 × 7.80 = CNY/kWh`。

### `GET /tariffs/{plan_id}`

响应：`TariffPlan`。

### `POST /tariffs`

用途：写入真实电价方案。方案只增不改，新增方案会关闭上一生效版本。

请求 `TariffPlanInput`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | string | 是 | 电价方案 ID，1-64 字符 |
| `park_id` | string | 是 | 园区 ID |
| `name` | string | 是 | 方案名称 |
| `export_price_yuan_per_kwh` | number | 是 | 上网电价 |
| `effective_from` | date | 是 | 生效日期 |
| `effective_to` | date/null | 否 | 失效日期 |
| `periods` | `TariffPeriodInput[]` | 是 | 分时电价时段，必须覆盖全天 96 点 |

### `TariffPlan`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 电价方案 ID |
| `park_id` | string | 园区 ID |
| `name` | string | 方案名称 |
| `periods` | `TariffPeriod[]` | 分时电价时段 |
| `export_price_yuan_per_kwh` | number | 上网电价 |
| `is_demo` | boolean | 是否演示电价 |
| `effective_from` | date | 生效日期 |
| `effective_to` | date/null | 失效日期 |
| `source` | string | `SEED` / `API` / `IMPORT` |

### `TariffPeriod`

| 字段 | 类型 | 说明 |
|---|---|---|
| `plan_id` | string | 电价方案 ID |
| `label` | `TariffLabel` | `VALLEY` / `FLAT` / `PEAK` / `SHARP` |
| `start_time` | time | 起始时刻 |
| `end_time` | time | 结束时刻 |
| `price_yuan_per_kwh` | number | 购电电价 |
| `season` | string/null | 季节标签 |

当前默认演示电价：谷 `0.624`、平 `0.936-1.248`、峰 `1.872-2.184`、尖 `2.808` 元/kWh，上网 `0.468` 元/kWh。动态购电价来自 ENTSO-E，按 `EUR/MWh ÷ 1000 × 7.80` 换算为元/kWh；响应中的 `conversion` 字段返回该规则。

## 7. 时序数据接口

### `POST /telemetry:batch-ingest`

用途：真实园区历史/实时数据接入。支持内部 `point_id` 或外部 `external_code` 映射。

请求头：

| Header | 说明 |
|---|---|
| `Idempotency-Key` | 可选；同一键重复提交直接返回首次结果 |

请求 `IngestRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `source` | string | 否 | 数据来源，默认 `EXTERNAL` |
| `points` | `IngestPoint[]` | 是 | 1 到 20000 个点 |

`IngestPoint`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `point_id` | string/null | 二选一 | 内部测点 ID |
| `external_code` | string/null | 二选一 | 外部系统编码 |
| `ts` | string | 是 | 时序时间，ISO 8601 带偏移量 |
| `value` | number | 是 | 测点值 |
| `quality` | string | 否 | 数据质量，默认 `GOOD` |

响应 `IngestResult`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `accepted` | integer | 接收点数 |
| `rejected` | integer | 拒绝点数 |
| `rejections` | array | 拒绝原因列表 |
| `is_replay` | boolean | 是否命中幂等重放 |

### `GET /telemetry`

查询参数：

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `point_ids` | string[] | 是 | 测点 ID，可重复传入 |
| `start` | string | 是 | 起始时间，含 |
| `end` | string | 是 | 结束时间，不含 |

响应 `TelemetryQueryResult`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `items` | `TelemetryPoint[]` | 时序点 |
| `total` | integer | 返回点数 |
| `truncated` | boolean | 是否因上限截断 |

`TelemetryPoint`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `point_id` | string | 内部测点 ID |
| `ts` | string | 仿真时间，15 分钟区间起始 |
| `value` | number | 数值 |
| `quality` | string | 质量码 |
| `source` | string | 数据来源 |
| `received_at` | string | 平台接收时间 |

## 8. 场景仿真接口

### `GET /scenarios`

响应 `ScenarioListResult`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `items` | `Scenario[]` | 场景列表 |
| `total` | integer | 数量 |

### `POST /scenarios`

请求 `CreateScenarioRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | string | 是 | 场景 ID |
| `name` | string | 是 | 场景名称 |
| `description` | string | 否 | 描述 |
| `created_from` | string/null | 否 | 来源场景 |
| `seed` | integer | 是 | 固定随机种子 |
| `parameters` | `ScenarioParameters` | 否 | 场景参数 |

响应：`Scenario`。

### `POST /scenarios/{scenario_id}:run`

请求 `RunScenarioRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `start_date` | date | 是 | 仿真起始日期 |
| `days` | integer | 否 | 天数，1-365，默认 1 |

响应 `RunScenarioResult`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `scenario_id` | string | 场景 ID |
| `start_date` | date | 起始日期 |
| `days` | integer | 天数 |
| `generated_points` | integer | 生成点数 |
| `accepted_points` | integer | 写入点数 |
| `fingerprint` | string | 数据指纹 |

### `Scenario`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 场景 ID |
| `name` | string | 名称 |
| `description` | string | 描述 |
| `is_builtin` | boolean | 是否内置 |
| `seed` | integer | 固定随机种子 |
| `parameters` | object | 场景参数 |
| `version` | integer | 版本 |
| `created_from` | string/null | 来源 |

当前内置场景：

| ID | 名称 | 说明 |
|---|---|---|
| `scn_S01` | 正常工作日 | 常规负荷、晴间多云 |
| `scn_S02` | 高温高负荷 | 温度抬升，负荷增加 |
| `scn_S03` | 晴天光伏大发 | 低云量，光伏接近满发 |
| `scn_S04` | 阴雨骤降 | 光伏短时下降 |
| `scn_S05` | 晚高峰价格异常 | 高价电价方案演示预留 |
| `scn_S06` | 储能降容/故障 | 储能容量与功率下降 |

## 9. 预测接口

### `POST /forecasts/runs`

用途：创建负荷或光伏预测任务。

请求 `CreateForecastRunRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `park_id` | string | 是 | 园区 ID |
| `target` | `ForecastTarget` | 是 | `LOAD` 或 `PV`；`PRICE` 阶段一拒绝 |
| `horizon_start` | string | 是 | 预测起始时间，必须带时区 |

响应 `ForecastRunDetail`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `run` | `ForecastRun` | 预测任务元数据 |
| `points` | `ForecastPoint[]` | 96 点预测 |

### 阶段二日内滚动优化

`POST /workflows/intraday:run` 的请求包含 `park_id` 和可选的带时区 `issue_time`。响应至少返回：
`base_plan_id`、`issue_time`、`data_cutoff_time`、`intraday_run_id`、`request_source`、
`requested_storage_kw`、`commanded_storage_kw` 与可空 `fallback_reason`。

`GET /intraday-runs/{id}` 返回不可变快照摘要、求解状态、基础日前计划、短期预测运行 ID、
剩余提案点和首点执行请求。提案点单独存储，不复用 `DispatchPoint`，且 `points` 数量为当前
时点至日末的 `1..96` 点。

### `GET /forecasts/runs?park_id={park_id}&purpose={purpose}`

`purpose` 可选，取值 `DAY_AHEAD` 或 `INTRADAY`。不传时保持兼容并返回全部预测运行；大屏初始化传 `DAY_AHEAD`，避免读取逐 15 分钟保存的日内预测运行。

`StrategyDayView` 的 `intraday_storage_power_kw`、`intraday_storage_soc_percent`、`intraday_grid_power_kw` 分别是日内滚动的储能功率、区间边界 SOC、区间净电网功率。功率长度为 96，SOC 长度为 97；净电网功率为购电正、上网负。

响应 `ForecastRunList`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `items` | `ForecastRun[]` | 预测任务列表 |
| `total` | integer | 数量 |

### `GET /forecasts/runs/{run_id}`

响应：`ForecastRunDetail`。

### `ForecastRun`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 预测任务 ID |
| `park_id` | string | 园区 ID |
| `target` | `ForecastTarget` | 预测对象 |
| `issue_time` | string | 签发时间，仿真时钟 |
| `horizon_start` | string | 预测起始 |
| `horizon_end` | string | 预测结束 |
| `interval_minutes` | integer | 固定 15 |
| `model_name` | string | 模型名称 |
| `model_version` | string | 模型版本 |
| `baseline_model` | string | 对照基线 |
| `status` | `RunStatus` | 状态 |
| `metrics` | `ForecastMetrics` | 误差指标 |
| `metrics_baseline` | `ForecastMetrics` | 基线指标 |
| `created_at` | string | 创建时间 |

### `ForecastPoint`

| 字段 | 类型 | 说明 |
|---|---|---|
| `run_id` | string | 预测任务 ID |
| `ts` | string | 时间点 |
| `p50` | number | P50 预测值 |
| `p10` | number/null | 阶段二启用，当前为 null |
| `p90` | number/null | 阶段二启用，当前为 null |
| `confidence` | string | 置信等级 |
| `confidence_score` | number | 0-1 置信分 |

### `ForecastMetrics`

| 字段 | 类型 | 说明 |
|---|---|---|
| `mae` | number/null | 平均绝对误差 |
| `rmse` | number/null | 均方根误差 |
| `wape` | number/null | 加权绝对百分比误差 |
| `sample_count` | integer | 样本数 |

## 10. 优化与调度计划接口

### `POST /optimization/runs`

用途：根据负荷预测、光伏预测、电价和设备配置创建 96 点日前优化计划。

请求 `CreateOptimizationRunRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `park_id` | string | 是 | 园区 ID |
| `mode` | string | 是 | 阶段一固定 `DAY_AHEAD` |
| `start_time` | string | 是 | 优化起始时间 |
| `interval_minutes` | integer | 否 | 固定 15 |
| `forecast_run_ids.load` | string | 是 | 负荷预测任务 ID |
| `forecast_run_ids.pv` | string | 是 | 光伏预测任务 ID |
| `tariff_plan_id` | string | 是 | 电价方案 ID |
| `objective_profile` | `ObjectiveProfile` | 否 | 默认 `STAGE_1_ARBITRAGE` |
| `parameter_version` | string | 否 | 默认 `opt-param-v3` |
| `initial_soc_percent` | number | 是 | 初始 SOC，0-100 |
| `terminal_soc_policy` | `TerminalSocPolicy` | 否 | 默认回到初始 SOC |
| `terminal_soc_tolerance_percent` | number | 否 | 默认 1.0 |
| `dispatch_reserve_ratio` | number | 否 | 日前 PCS 连续功率预留比例，范围 0-1，默认 0；日前额定上限乘以 `(1-ratio)` |
| `min_charge_kw` | number | 否 | 最小充电调度功率，默认 0；不是 PCS 固定物理参数 |
| `min_discharge_kw` | number | 否 | 最小放电调度功率，默认 0；不是 PCS 固定物理参数 |
| `charge_start_cost_yuan_per_start` | number/null | 否 | 充电启动真实成本，元/次；未提供时回退兼容的统一启动成本 |
| `discharge_start_cost_yuan_per_start` | number/null | 否 | 放电启动真实成本，元/次；未提供时回退兼容的统一启动成本 |
| `storage_switch_cost_yuan_per_transition` | number/null | 否 | 兼容字段；未分别提供方向启动成本时，作为两类启动成本的共同取值 |
| `grid_import_cap_kw` | number/null | 否 | 购电容量上限，用于需量与容量控制 |
| `demand_price_yuan_per_kw_day` | number/null | 否 | 日折算需量价格，计入峰值购电成本 |
| `dr_start_time` | string/null | 否 | DR 开始时刻，格式 `HH:MM` |
| `dr_end_time` | string/null | 否 | DR 结束时刻，格式 `HH:MM` |
| `dr_max_kw` | number/null | 否 | DR 单点最大削减功率 |
| `dr_energy_kwh` | number/null | 否 | DR 窗口内总削减电量 |
| `dr_execution_cost_yuan_per_kwh` | number/null | 否 | DR 执行成本 |

响应：`OptimizationDetailResponse`。

### `GET /optimization/runs/{run_id}`

响应：`OptimizationDetailResponse`。

### `GET /dispatch-plans?park_id={park_id}&plan_date={date}`

响应 `DispatchPlanListResponse`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `items` | `OptimizationDetailResponse[]` | 计划列表 |
| `total` | integer | 数量 |

### `GET /dispatch-plans/{plan_id}`

响应：`OptimizationDetailResponse`。

### `POST /dispatch-plans/{plan_id}:publish`

用途：发布计划至仿真执行。阶段一不下发真实设备。

响应：`OptimizationDetailResponse`。

### `POST /dispatch-plans/{plan_id}:recalculate`

请求 `RecalculateDispatchPlanRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `initial_soc_percent` | number/null | 否 | 覆盖初始 SOC |
| `terminal_soc_tolerance_percent` | number/null | 否 | 覆盖期末 SOC 容差 |
| `solver_time_limit_seconds` | number/null | 否 | 求解时间上限 |
| `mip_gap` | number/null | 否 | MIP gap |

响应：新版本 `OptimizationDetailResponse`。

### `OptimizationDetailResponse`

| 字段 | 类型 | 说明 |
|---|---|---|
| `run_id` | string | 优化任务 ID |
| `snapshot_id` | string | 优化快照 ID |
| `plan_id` | string | 调度计划 ID |
| `park_id` | string | 园区 ID |
| `plan_date` | date | 计划日期 |
| `version` | integer | 计划版本 |
| `objective_profile` | `ObjectiveProfile` | 本次求解使用的目标策略 |
| `status` | string | 求解任务状态 |
| `plan_status` | string | 计划状态 |
| `solver` | string | 求解器 |
| `gap` | number/null | 求解 gap |
| `solve_seconds` | number | 求解耗时 |
| `summary` | `BenefitSummaryResponse` | 收益摘要 |
| `points` | `DispatchPointResponse[]` | 96 点计划 |

### `DispatchPointResponse`

| 字段 | 类型 | 说明 |
|---|---|---|
| `time` | string | 时间点 |
| `charge_kw` | number | 充电功率，非负 |
| `discharge_kw` | number | 放电功率，非负 |
| `storage_power_kw` | number | 储能净功率，正放电、负充电 |
| `planned_soc_percent` | number | 计划 SOC |
| `grid_import_kw` | number | 购电功率 |
| `grid_export_kw` | number | 上网功率 |
| `pv_curtail_kw` | number | 弃光功率 |
| `dr_kw` | number | 需求响应削减功率 |
| `reason_codes` | string[] | 调度原因码 |
| `marginal_benefit_yuan` | number | 边际收益 |

### `BenefitSummaryResponse`

| 字段 | 类型 | 说明 |
|---|---|---|
| `baseline_cost_yuan` | number | 无储能基线成本 |
| `optimized_cost_yuan` | number | 优化后成本 |
| `energy_cost_yuan` | number | 购电成本 |
| `export_revenue_yuan` | number | 上网收益 |
| `dr_execution_cost_yuan` | number | 需求响应执行成本 |
| `gross_benefit_yuan` | number | 毛收益 |
| `degradation_cost_yuan` | number | 储能衰减成本 |
| `charge_start_count` | integer | 充电启动次数 |
| `discharge_start_count` | integer | 放电启动次数 |
| `charge_start_cost_yuan` | number | 充电启动成本（元） |
| `discharge_start_cost_yuan` | number | 放电启动成本（元） |
| `storage_start_cost_yuan` | number | 总启动成本（元） |
| `net_benefit_yuan` | number | 净收益 |
| `throughput_kwh` | number | 储能吞吐量 |
| `equivalent_cycles` | number | 等效循环次数 |

## 11. 驾驶舱与收益接口

### `GET /benefits/summary?park_id={park_id}&period=today&day={date}`

响应 `BenefitSummary`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `plan_id` | string | 计划 ID |
| `park_id` | string | 园区 ID |
| `period_start` | date | 统计日期 |
| `baseline_cost_yuan` | number | 基线成本 |
| `optimized_cost_yuan` | number | 优化后成本 |
| `energy_cost_yuan` | number | 购电成本 |
| `export_revenue_yuan` | number | 上网收益 |
| `dr_execution_cost_yuan` | number | 需求响应执行成本 |
| `gross_benefit_yuan` | number | 毛收益 |
| `degradation_cost_yuan` | number | 衰减成本 |
| `charge_start_count` | integer | 充电启动次数 |
| `discharge_start_count` | integer | 放电启动次数 |
| `charge_start_cost_yuan` | number | 充电启动成本（元） |
| `discharge_start_cost_yuan` | number | 放电启动成本（元） |
| `storage_start_cost_yuan` | number | 总启动成本（元） |
| `net_benefit_yuan` | number | 净收益 |
| `throughput_kwh` | number | 吞吐量 |
| `equivalent_cycles` | number | 等效循环 |
| `calculation_note` | string | 计算说明 |

### `GET /parks/{park_id}/overview`

响应 `ParkOverview`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `park_id` | string | 园区 ID |
| `sim_time` | string | 当前仿真时间 |
| `latest_plan_id` | string/null | 最新计划 ID |
| `load_kw` | number | 当前负荷 |
| `pv_kw` | number | 当前光伏 |
| `grid_import_kw` | number | 当前购电功率 |
| `grid_export_kw` | number | 当前上网功率 |
| `soc_percent` | number | 当前 SOC |
| `net_benefit_yuan` | number/null | 最新计划净收益 |
| `data_freshness_seconds` | number/null | 数据新鲜度 |
| `risk_notes` | string[] | 风险提示 |

### `GET /parks/{park_id}/energy-flow`

响应 `EnergyFlow`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `park_id` | string | 园区 ID |
| `branches` | `EnergyFlowBranch[]` | 能源流分支 |

`EnergyFlowBranch`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 分支 ID |
| `from_node` | string | 起点：`pv` / `grid` / `storage` / `bus` 等 |
| `to_node` | string | 终点 |
| `power_kw` | number | 功率 |
| `direction` | string | `OUT` / `IMPORT` / `CHARGE` / `DISCHARGE` / `LOAD` |

### `GET /parks/{park_id}/display-summary?day={date}`

`day` 可选，默认使用注入仿真时钟的当前日期。响应 `DisplaySummary`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `park_id` | string | 园区 ID |
| `period_start` | datetime | 当日 00:00，带 `Europe/Berlin` 偏移 |
| `period_end` | datetime | 次日 00:00，左闭右开 |
| `as_of` | datetime | 聚合截止仿真时刻 |
| `interval_minutes` | integer | 固定 15 |
| `weather` | `DisplayWeather` | 当前天气摘要 |
| `energy` | `DailyEnergyTotals` | 后端积分得到的当日电量 |
| `pv_allocation` | `PvAllocation` | 光伏去向 |
| `indicators` | `DisplayIndicators` | 峰值、比例、循环与削峰指标 |
| `series` | `DisplaySeriesPoint[]` | 最多 96 点运行序列 |

`DailyEnergyTotals` 全部使用 kWh：`load_kwh`、`pv_generation_kwh`、`grid_import_kwh`、
`grid_export_kwh`、`storage_charge_kwh`、`storage_discharge_kwh`。

`DisplaySeriesPoint`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `ts` | datetime | 15 分钟区间起点 |
| `load_kw` | number | 园区负荷，非负 |
| `pv_kw` | number | 光伏出力，非负 |
| `grid_import_kw` | number | 购电功率，非负 |
| `grid_export_kw` | number | 上网功率，非负 |
| `storage_power_kw` | number | 正放电、负充电 |
| `soc_percent` | number | SOC 百分数 |

### `GET /parks/{park_id}/energy-statistics?period={period}&anchor={date}`

按 `Europe/Berlin` 自然日边界，读取后端预先计算并持久化的日、月或季度电量快照。该接口只服务于看板统计展示，不提供收益结算。

快照由 `dashboard_snapshot_builder` 在遥测批量写入、历史数据准备或显式重建时生成：日快照由 15 分钟遥测聚合，月/季度快照由日快照汇总。查询接口只读 `energy_statistics_snapshots`，不会在请求时重新扫描遥测或执行计划。

| 参数/字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `period` | `day` / `month` / `quarter` | 否 | 统计周期，默认 `month` |
| `anchor` | date | 否 | 周期锚点日期，默认使用仿真 Clock 当前日期 |
| `park_id` | string | - | 园区 ID |
| `period_start` | datetime | - | 周期起点，带 `Europe/Berlin` 偏移 |
| `period_end` | datetime | - | 周期终点，左闭右开 |
| `as_of` | datetime | - | 后端仿真 Clock 的聚合截止时间 |
| `source` | `TELEMETRY_AGGREGATION` | - | 后端遥测聚合来源标识 |
| `energy` | `DailyEnergyTotals` | - | 周期内按 15 分钟遥测积分得到的电量 |

`energy` 仍包含 `load_kwh`、`pv_generation_kwh`、`grid_import_kwh`、`grid_export_kwh`、`storage_charge_kwh`、`storage_discharge_kwh`；前端不得自行累加时间线或跨周期补值。无数据时接口返回资源不可用错误。

### `GET /benefits/trend?park_id={park_id}&days={days}`

`days` 默认 30、最大 400。响应 `BenefitTrend`。数据只读 `dashboard_benefit_snapshots`，新 MILP 计划落库时同步更新，历史数据通过 `scripts/rebuild_dashboard_snapshots.py` 回填：

| 字段 | 类型 | 说明 |
|---|---|---|
| `park_id` | string | 园区 ID |
| `days` | integer | 查询窗口天数 |
| `source` | string | 模拟输入时为 `SIMULATION_MILP` |
| `simulated_month_net_benefit_yuan` | number | 后端汇总的区间净收益，单位元 |
| `items` | `BenefitTrendItem[]` | 按日期升序的已落库收益 |

同一日期存在多版计划时只返回最新版本。缺失日期不补值。

`BenefitTrendItem` 包含 `period_start`、`plan_id`、`objective_profile`、
`gross_benefit_yuan`、`degradation_cost_yuan`、`net_benefit_yuan`。

### `GET /parks/{park_id}/strategy-recommendation`

响应 `StrategyRecommendation`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `park_id` | string | 园区 ID |
| `recommended_profile` | `ObjectiveProfile` | 推荐策略 |
| `reason_codes` | string[] | 确定性推荐原因码 |
| `profiles` | `StrategyProfileAvailability[]` | 四类策略的最新已有结果 |

`StrategyProfileAvailability` 包含 `objective_profile`、`plan_id`、`plan_date`、
`net_benefit_yuan`；没有求解结果时后三项为 `null`。

## 12. 设备能力接口

### `GET /assets?park_id={park_id}`

响应 `AssetListResponse`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `items` | `AssetItem[]` | 资产列表 |
| `total` | integer | 数量 |

`AssetItem`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 资产 ID |
| `park_id` | string | 园区 ID |
| `type` | `AssetType` | 资产类型 |
| `name` | string | 名称 |
| `rated_power_kw` | number | 额定功率 |
| `status` | `AssetStatus` | 状态 |
| `storage_spec` | `StorageSpec/null` | 储能资产返回规格，其它资产为 null |

### `PUT /assets/{asset_id}/availability`

用途：更新储能可用状态与充放电功率上限。

请求 `UpdateAssetAvailabilityRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `status` | `AssetStatus` | 是 | 设备状态 |
| `max_charge_kw` | number | 是 | 最大充电功率 |
| `max_discharge_kw` | number | 是 | 最大放电功率 |

响应：`AssetItem`。

## 13. 日前闭环工作流

### `POST /workflows/day-ahead:run`

### `POST /workflows/day-ahead/run`

两个路径能力相同。第二个是前端开发代理友好的无冒号别名。

用途：运行完整日前链路：

```text
场景生成 → 负荷预测 → 光伏预测 → 电价读取 → MILP 优化 → 发布至仿真 → 生成执行点
```

请求 `DayAheadWorkflowRequest`：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `park_id` | string | 是 | 园区 ID |
| `scenario_id` | string | 否 | 默认 `scn_S01` |
| `plan_date` | date/null | 否 | 不传则使用当前仿真日 |
| `history_days` | integer | 否 | 15-365，默认 15 |
| `initial_soc_percent` | number | 否 | 默认 50 |
| `run_days` | integer | 否 | 1-30，默认 1 |

响应 `DayAheadWorkflowResult`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `park_id` | string | 园区 ID |
| `plan_date` | date | 首日计划日期 |
| `scenario` | `ScenarioRunSummary` | 首日场景运行摘要 |
| `load_forecast_run_id` | string | 负荷预测任务 ID |
| `pv_forecast_run_id` | string | 光伏预测任务 ID |
| `optimization_run_id` | string | 优化任务 ID |
| `plan_id` | string | 调度计划 ID |
| `plan_status` | string | 计划状态 |
| `point_count` | integer | 计划点数，应为 96 |
| `execution_point_count` | integer | 执行点数，应为 96 |
| `net_benefit_yuan` | number | 净收益 |
| `run_days` | integer | 连续运行天数 |
| `days` | `DayAheadWorkflowDayResult[]` | 每日结果 |

`ScenarioRunSummary`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `scenario_id` | string | 场景 ID |
| `start_date` | date | 场景生成起始日期 |
| `days` | integer | 生成天数 |
| `generated_points` | integer | 生成点数 |
| `accepted_points` | integer | 写入点数 |
| `fingerprint` | string | 数据指纹 |

## 14. 日复盘接口

### `GET /reviews/daily?park_id={park_id}&day={date}`

用途：查询某日计划、执行点和收益。

响应 `DailyReviewResponse`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `park_id` | string | 园区 ID |
| `day` | date | 复盘日期 |
| `plan_id` | string | 计划 ID |
| `plan_status` | string | 计划状态 |
| `execution_points` | `ExecutionPointResponse[]` | 执行点 |
| `benefit` | `ReviewBenefitResponse` | 收益复盘 |

`ExecutionPointResponse`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `time` | string | 时间点 |
| `planned_kw` | number | 计划储能功率 |
| `actual_kw` | number | 实际储能功率；阶段一等于计划值 |
| `planned_soc_percent` | number | 计划 SOC |
| `actual_soc_percent` | number | 实际 SOC；阶段一等于计划值 |
| `status` | string | 当前默认 `ON_TRACK` |

`ReviewBenefitResponse`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `baseline_cost_yuan` | number | 无储能基线成本 |
| `optimized_cost_yuan` | number | 优化后成本 |
| `dr_execution_cost_yuan` | number | 需求响应执行成本 |
| `gross_benefit_yuan` | number | 毛收益 |
| `degradation_cost_yuan` | number | 衰减成本 |
| `net_benefit_yuan` | number | 净收益 |
| `throughput_kwh` | number | 吞吐量 |
| `equivalent_cycles` | number | 等效循环 |
| `calculation_note` | string | 计算说明 |

## 15. 当前前端已使用的 API

当前 `apps/web/src/api/client.ts` 已接入：

| 前端方法 | 后端接口 |
|---|---|
| `clockState()` | `GET /simulation/clock` |
| `stepClock()` | `POST /simulation/clock:control` |
| `overview()` | `GET /parks/{id}/overview` |
| `energyFlow()` | `GET /parks/{id}/energy-flow` |
| `benefitSummary()` | `GET /benefits/summary` |
| `dispatchPlans()` | `GET /dispatch-plans` |
| `dispatchPlan()` | `GET /dispatch-plans/{id}` |
| `publishDispatchPlan()` | `POST /dispatch-plans/{id}:publish` |
| `recalculateDispatchPlan()` | `POST /dispatch-plans/{id}:recalculate` |
| `forecastRuns()` | `GET /forecasts/runs` |
| `forecastRun()` | `GET /forecasts/runs/{id}` |
| `scenarios()` | `GET /scenarios` |
| `runScenario()` | `POST /scenarios/{id}:run` |
| `runDayAheadWorkflow()` | `POST /workflows/day-ahead/run` |
| `currentTariff()` | `GET /tariffs/current` |

## 16. 接入真实数据建议

真实数据不建议直接写业务表，建议走标准适配：

```text
外部数据库 / CSV / Excel / 第三方 API
  → normalize()
  → 映射 external_code / point_id
  → /telemetry:batch-ingest 或 /tariffs
  → 预测 / 优化 / 驾驶舱统一读取标准模型
```

适合接入的数据：

| 数据 | 当前接入口 | 说明 |
|---|---|---|
| 负荷历史/实时 | `/telemetry:batch-ingest` | 映射到 `mp_load_total` |
| 光伏历史/实时 | `/telemetry:batch-ingest` | 映射到 `mp_pv_power` |
| 天气历史/预测 | `/telemetry:batch-ingest` | 映射到 `mp_weather_*` |
| 储能 BMS | `/telemetry:batch-ingest` | 映射到 `mp_storage_power` / `mp_storage_soc` |
| 电表购售电 | `/telemetry:batch-ingest` | 映射到 `mp_grid_import` / `mp_grid_export` |
| 分时电价 | `/tariffs` | 必须覆盖全天 96 点 |
| 设备能力 | `/assets/{id}/availability` | 当前支持储能功率能力更新 |

前端只展示后端返回的数据；权威收益、SOC 演化、功率平衡、调度计划均由后端与优化器负责。
