# 实验 E：光伏自发自用 + 需求响应

> 子业务场景：在已经有光伏和储能的情况下，只加入需求响应事件，不加入需量成本，也不设置削峰硬约束。观察 DR 本身能带来多少增量价值。

![实验 E 需求响应结果](assets/experiment-e-demand-response-result.svg)

## 1. 场景定位

实验 E 与 C/D 的区别是：

- C/D 关注削峰和需量控制。
- E 不考虑需量成本，不限制最大购电功率。
- E 只回答：如果明天有 DR 事件，参与是否比 B 的经济最优更有价值？

因此 E 的对比基线是实验 B：

| 对比项 | 含义 |
|---|---|
| B | 光伏 + 峰谷套利，未参与 DR |
| E | 光伏 + 峰谷套利 + DR，未考虑需量成本 |

## 2. 模型公式

公共功率平衡：

\[
P^{grid}_t + P^{pv}_t + P^{dis}_t + P^{dr}_t
= P^{load}_t + P^{ch}_t + P^{exp}_t + P^{curt}_t
\]

DR 约束：

\[
0 \le P^{dr}_t \le 180,\quad t \in [18:00,21:00]
\]

\[
\sum_t P^{dr}_t \Delta t = 360
\]

目标函数：

\[
\min
\sum_t
\left(
c_t P^{grid}_t\Delta t
- c^{exp}P^{exp}_t\Delta t
\right)
+ c^{deg}\sum_t(P^{ch}_t+P^{dis}_t)\Delta t
+ c^{dr}\sum_tP^{dr}_t\Delta t
\]

这里没有 \(c^{demand}P^{peak}\)，也没有 \(P^{grid}_t \le 1200\) 的硬约束。

## 3. 输入样例

```json
{
  "scenario": "PV_SELF_USE_WITH_DEMAND_RESPONSE_ONLY",
  "dr_window": "18:00-21:00",
  "dr_max_kw": 180,
  "dr_energy_kwh": 360,
  "dr_execution_cost_yuan_per_kwh": 0.65,
  "demand_cost_enabled": false,
  "grid_import_cap_kw": null
}
```

## 4. 求解结果

| 指标 | B：未参与 DR | E：参与 DR |
|---|---:|---:|
| 优化后成本 | 9980.69 元 | 9782.69 元 |
| 增量价值 | - | 198.00 元 |
| DR 执行电量 | 0.0 kWh | 360.0 kWh |
| DR 执行成本 | 0.00 元 | 234.00 元 |
| 峰值购电功率 | 1973.3 kW | 1948.7 kW |
| 期末 SOC | 50.0% | 50.0% |

## 5. 图表解释

图中第二个子图是电网净功率，蓝色为 E 的调度结果，蓝绿色虚线为 B 的经济最优对比。

可以看到，DR 主要发生在 18:00-21:00 晚高峰。由于 E 不考虑需量成本，也没有 1200 kW 硬上限，所以它不会主动把全天电网功率压成低平台；它的价值主要来自晚高峰削减负荷后减少购电费用。

## 6. 业务解释

E 适合回答：

> 明天如果只有 DR 邀约，没有需量考核压力，参与是否划算？

本实验结果为：

\[
V^{dr}=9980.69-9782.69=198.00 \text{ 元/日}
\]

因此，在当前参数下，单独参与 DR 是正收益，但它不是需量控制策略。
