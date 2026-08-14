# 园区储能优化调度 MILP 第一版模型设计与开发说明

> 文档用途：交给大模型或开发人员直接实现第一版园区储能日前优化调度模型。
>
> 模型定位：在已知第二日负荷预测、光伏预测、电价、储能参数和业务任务的情况下，自动生成全天充放电计划，并支持峰谷套利、并网功率控制、需量降低、需求响应和综合优化等策略。

---

## 1. 第一版建设目标

第一版不追求覆盖所有真实运行细节，而是优先验证以下核心能力：

1. 储能物理模型是否正确；
2. 同一套模型能否通过策略配置支持不同业务目标；
3. 模型能否自动生成全日最优充放电计划；
4. 模型结果是否满足 SOC、功率、能量守恒和并网限制；
5. 模型是否能够解释高价不放电、低价不充电、提前充电、提前释放容量等非直观决策；
6. 模型是否能够输出业务缺口，而不是仅返回“无解”。

第一版采用 MILP（Mixed-Integer Linear Programming，混合整数线性规划）。

---

## 2. 第一版简化范围

### 2.1 已确认的简化

1. **备用保供与运行电量下限合并。**
   
   模型只使用一个运行电量下限：

   \[
   E_{min,t}^{op}=\max(E_{min}^{safety},E_{reserve,t})
   \]

   数学模型中只保留：

   \[
   E_{min,t}^{op}\le E_t\le E_{max}
   \]

   但配置层仍建议分别保存“设备安全最低 SOC”和“业务备用 SOC”，便于后续动态调整。

2. **削峰约束与并网点功率约束使用同一约束模块。**

   统一形式：

   \[
   P_{buy,t}\le P_{grid,t}^{limit}+S_{grid,t}
   \]

   其中 `P_grid_limit` 可表示变压器上限、并网点上限或业务削峰目标。配置层应保留“物理硬上限”和“业务目标线”的区别。

3. **第一版暂不设置弃光惩罚。**

   光伏预测作为输入，但仍保留光伏实际利用变量：

   \[
   0\le P_{pv,t}^{used}\le P_{pv,t}^{forecast}
   \]

   未使用光伏量可在结果层计算：

   \[
   P_{curt,t}=P_{pv,t}^{forecast}-P_{pv,t}^{used}
   \]

   但 `P_curt` 暂不进入目标函数。

4. **第一版暂不加入频繁切换约束。**

   暂不考虑最小持续时间、最小停机时间、功率爬坡和切换惩罚，只保留“禁止同时充放电”。

### 2.2 第一版暂不实现

- 电力上网和售电收益；
- 光伏弃电惩罚；
- 充放电切换惩罚；
- 功率爬坡限制；
- 最小持续时间；
- 多场景随机优化；
- 鲁棒优化；
- 滚动优化；
- 预测误差在线修正；
- 电池温度、DOD 分段衰减和精细寿命模型；
- 辅助服务和现货市场复杂申报约束。

---

## 3. 模型核心思想

MILP 模型由四部分组成：

1. **输入参数**：第二日负荷、光伏、电价、设备参数、初始 SOC 和业务任务；
2. **决策变量**：模型需要决定的充电功率、放电功率、储能电量、电网购电功率等；
3. **物理与业务约束**：限定哪些充放电方案是可执行的；
4. **目标函数**：在所有可执行方案中选出综合成本最低或业务效果最优的方案。

可以理解为：

```text
预测数据和设备参数
        ↓
建立所有可能的充放电方案
        ↓
物理约束排除不可执行方案
        ↓
业务约束排除不符合要求的方案
        ↓
目标函数从剩余方案中选择最优方案
        ↓
输出全天充放电计划
```

### 3.1 决策变量如何参与优化

模型不会预先规定“02:00 充电、18:00 放电”，而是让求解器自行决定每个时段的：

- 充电功率；
- 放电功率；
- 电网购电功率；
- 储能剩余电量；
- 是否处于充电状态；
- 是否处于放电状态；
- 是否存在并网目标缺口；
- 是否存在需求响应缺口。

例如，`P_charge[2]` 和 `P_discharge[2]` 都是求解器需要确定的变量。求解器会综合全日电价、未来负荷、未来光伏、SOC 上下限和日末要求，决定 02:00 应当充多少电。

### 3.2 物理约束如何参与优化

物理约束定义“可行域”。例如：

- 储能不能超过最大充电功率；
- 储能不能低于最低 SOC；
- 储能不能同时充电和放电；
- 当前充放电会影响后续所有时段的 SOC；
- 园区每个时段必须满足功率平衡。

由于电量状态方程将所有时段连接起来，模型不是逐时贪心判断，而是进行全周期优化。

例如，18:00 虽然电价已经较高，但模型可能不放电，因为 20:00 电价更高，或者 19:00 存在削峰任务，需要为后续保留电量。

### 3.3 目标函数如何参与优化

目标函数给每个可执行方案计算一个总成本。求解器选择总成本最小的方案。

例如峰谷套利模式下：

\[
\min(C_{energy}+C_{deg})
\]

低价充电会增加当前购电成本，但可能减少后续高价购电成本。求解器会对比全日总成本后决定是否充电。

---

## 4. 时间集合与单位

定义时段集合：

\[
t\in T=\{1,2,\ldots,N\}
\]

第一版建议：

- 学习和调试阶段：24 个时段，1 小时粒度；
- 平台正式版本：96 个时段，15 分钟粒度。

时间长度：

\[
\Delta t=\begin{cases}
1,&1\text{ 小时粒度}\\
0.5,&30\text{ 分钟粒度}\\
0.25,&15\text{ 分钟粒度}
\end{cases}
\]

### 4.1 单位约定

| 名称 | 单位 |
|---|---|
| 功率 | MW |
| 电量 | MWh |
| SOC | 0～1 或百分比，模型内部建议使用 0～1 |
| 电价 | 元/MWh |
| 需量单价 | 元/kW·月，进入模型前需统一单位 |
| 时间 | 小时 |
| 成本 | 元 |

必须保证所有功率进入能量和成本计算时乘以 `Δt`。

---

## 5. 输入参数

### 5.1 时序输入

| 参数 | 类型 | 单位 | 含义 |
|---|---|---:|---|
| `load[t]` | 连续参数 | MW | 园区负荷预测 |
| `pv_forecast[t]` | 连续参数 | MW | 光伏可用功率预测 |
| `buy_price[t]` | 连续参数 | 元/MWh | 电网购电价格 |
| `grid_limit[t]` | 连续参数 | MW | 并网点或削峰控制线 |
| `dr_baseline[t]` | 连续参数 | MW | 需求响应基线，可选 |
| `dr_required[t]` | 连续参数 | MW | 需求响应要求，可选 |
| `max_charge_power[t]` | 连续参数 | MW | BMS/PCS 当前允许最大充电功率 |
| `max_discharge_power[t]` | 连续参数 | MW | BMS/PCS 当前允许最大放电功率 |
| `reserve_soc[t]` | 连续参数 | 0～1 | 业务备用 SOC，可为常数或时变 |

### 5.2 储能固定参数

| 参数 | 类型 | 单位 | 含义 |
|---|---|---:|---|
| `capacity` | 连续参数 | MWh | 当前有效容量，而非仅铭牌容量 |
| `initial_soc` | 连续参数 | 0～1 | 调度起始 SOC |
| `safety_min_soc` | 连续参数 | 0～1 | 设备最低安全 SOC |
| `max_soc` | 连续参数 | 0～1 | 最高运行 SOC |
| `target_end_soc` | 连续参数 | 0～1 | 日末目标 SOC |
| `charge_efficiency` | 连续参数 | 0～1 | 充电效率 |
| `discharge_efficiency` | 连续参数 | 0～1 | 放电效率 |
| `degradation_cost` | 连续参数 | 元/MWh | 单位吞吐量衰减成本 |
| `history_max_demand` | 连续参数 | MW | 当前计费周期历史最大需量 |
| `demand_price` | 连续参数 | 元/MW 或元/kW | 需量价格，必须统一口径 |
| `max_cycles` | 连续参数 | 次/日 | 最大等效循环次数，可选 |

### 5.3 配置层派生参数

运行电量下限：

\[
E_{min,t}^{op}=capacity\times\max(safety\_min\_soc,reserve\_soc_t)
\]

运行电量上限：

\[
E_{max}=capacity\times max\_soc
\]

初始电量：

\[
E_0=capacity\times initial\_soc
\]

日末目标电量：

\[
E_{target}=capacity\times target\_end\_soc
\]

---

## 6. 决策变量

### 6.1 核心变量

| 变量 | 类型 | 单位 | 含义 |
|---|---|---:|---|
| \(P_{charge,t}\) | 连续变量 | MW | 时段 `t` 的充电功率 |
| \(P_{discharge,t}\) | 连续变量 | MW | 时段 `t` 的放电功率 |
| \(E_t\) | 连续变量 | MWh | 时段 `t` 结束时的储能电量 |
| \(P_{buy,t}\) | 连续变量 | MW | 时段 `t` 从电网购入的功率 |
| \(P_{pv,t}^{used}\) | 连续变量 | MW | 时段 `t` 实际利用的光伏功率 |
| \(u_{charge,t}\) | 二进制变量 | 0/1 | 是否处于充电状态 |
| \(u_{discharge,t}\) | 二进制变量 | 0/1 | 是否处于放电状态 |

### 6.2 按策略启用的变量

| 变量 | 类型 | 单位 | 含义 |
|---|---|---:|---|
| \(P_{demand}^{max}\) | 连续变量 | MW | 优化后计费周期最大需量 |
| \(S_{grid,t}\) | 连续变量 | MW | 并网或削峰目标未完成量 |
| \(S_{dr,t}\) | 连续变量 | MW | 需求响应未完成量 |

### 6.3 不在第一版中设置的变量

- 上网功率 `P_sell[t]`；
- 弃光惩罚变量；
- 切换状态变量；
- 功率爬坡变量；
- 应急备用缺口变量。

---

## 7. 物理约束

### 7.1 储能电量状态更新

定义 `E[t]` 为时段 `t` 结束时的电量：

\[
E_t=E_{t-1}+\eta_cP_{charge,t}\Delta t-\frac{P_{discharge,t}\Delta t}{\eta_d}
\]

其中：

- \(\eta_c\) 为充电效率；
- \(\eta_d\) 为放电效率。

初始条件：

\[
E_0=capacity\times initial\_soc
\]

SOC 仅作为结果展示：

\[
SOC_t=\frac{E_t}{capacity}
\]

### 7.2 储能电量上下限

\[
E_{min,t}^{op}\le E_t\le E_{max}
\]

其中：

\[
E_{min,t}^{op}=capacity\times\max(safety\_min\_soc,reserve\_soc_t)
\]

该约束同时实现设备安全下限和备用保供要求。

### 7.3 充电功率限制

\[
0\le P_{charge,t}\le u_{charge,t}P_{charge,t}^{max}
\]

### 7.4 放电功率限制

\[
0\le P_{discharge,t}\le u_{discharge,t}P_{discharge,t}^{max}
\]

### 7.5 禁止同时充放电

\[
u_{charge,t}+u_{discharge,t}\le1
\]

解释：

- `(0,0)`：待机；
- `(1,0)`：充电；
- `(0,1)`：放电；
- `(1,1)`：禁止。

### 7.6 光伏使用范围

\[
0\le P_{pv,t}^{used}\le P_{pv,t}^{forecast}
\]

第一版不设置弃光惩罚，但必须允许 `pv_used` 小于预测值，否则在光伏过剩且不允许上网时可能无解。

### 7.7 园区功率平衡

第一版不允许反向上网，因此：

\[
P_{buy,t}+P_{pv,t}^{used}+P_{discharge,t}=P_{load,t}+P_{charge,t}
\]

等价于：

\[
P_{buy,t}=P_{load,t}-P_{pv,t}^{used}+P_{charge,t}-P_{discharge,t}
\]

同时：

\[
P_{buy,t}\ge0
\]

### 7.8 并网点或削峰控制约束

统一形式：

\[
P_{buy,t}\le P_{grid,t}^{limit}+S_{grid,t}
\]

并且：

\[
S_{grid,t}\ge0
\]

#### 硬约束模式

如果 `grid_limit` 是变压器绝对物理上限：

\[
S_{grid,t}=0
\]

#### 软约束模式

如果 `grid_limit` 是业务削峰目标：

允许 `S_grid[t] > 0`，并在目标函数中设置高额惩罚。

建议配置层区分：

```yaml
physical_grid_limit: 8.0
strategy_grid_target: 7.0
grid_target_is_hard: false
```

即使数学结构共用，也不要在业务含义上把两者完全混为一谈。

### 7.9 日末电量约束

第一版建议使用：

\[
E_T=E_{target}
\]

若需要更灵活，可使用：

\[
E_T\ge E_{target}
\]

为了公平比较每日收益，默认推荐：

\[
E_T=E_0
\]

---

## 8. 业务约束

### 8.1 月度最大需量约束

需量模式下增加变量：

\[
P_{demand}^{max}
\]

约束：

\[
P_{demand}^{max}\ge P_{buy,t},\quad\forall t
\]

\[
P_{demand}^{max}\ge P_{history}^{max}
\]

需量成本：

\[
C_{demand}=c_{demand}P_{demand}^{max}
\]

必须加入上述关联约束，否则求解器会将 `P_demand_max` 取为 0，导致需量模型失效。

### 8.2 需求响应约束

响应时段内：

\[
P_{buy,t}\le P_{baseline,t}-R_t^{req}+S_{dr,t}
\]

其中：

\[
S_{dr,t}\ge0
\]

`S_dr[t]` 表示未完成的响应功率。

实际响应量方向应为：

\[
R_{delivered,t}=P_{baseline,t}-P_{buy,t}
\]

不能写成 `P_buy - P_baseline`。

第一版可以只最小化响应缺口，不必计算需求响应收益。

### 8.3 循环次数限制（可选）

如果第一版需要限制每日循环次数，建议按照电池侧放电能量近似：

\[
\sum_t\frac{P_{discharge,t}\Delta t}{\eta_d}\le N_{cycle}^{max}E_{cycle}
\]

其中：

\[
E_{cycle}=E_{max}-\min_tE_{min,t}^{op}
\]

若希望进一步简化，第一版可以暂不启用循环次数硬约束，只保留衰减成本，并在结果中统计等效循环次数。

---

## 9. 成本项

### 9.1 电量购电成本

\[
C_{energy}=\sum_t\pi_{buy,t}P_{buy,t}\Delta t
\]

第一版不允许上网，因此不含售电收入。

### 9.2 电池衰减成本

第一版按总吞吐量计算：

\[
C_{deg}=c_{deg}\sum_t(P_{charge,t}+P_{discharge,t})\Delta t
\]

必须在项目中明确：`degradation_cost` 是按“总吞吐量”计价，不能同时再按放电量重复计费。

### 9.3 并网目标缺口惩罚

\[
C_{grid}^{penalty}=c_{grid}^{penalty}\sum_tS_{grid,t}\Delta t
\]

### 9.4 需求响应缺口惩罚

\[
C_{dr}^{shortfall}=c_{dr}^{penalty}\sum_tS_{dr,t}\Delta t
\]

---

## 10. 策略模型

统一物理模型不变，只切换目标函数、业务约束和优先级。

### 10.1 峰谷套利模式 `economic`

目标：

\[
\min(C_{energy}+C_{deg})
\]

保留：

- 电量状态约束；
- SOC/备用约束；
- 功率限制；
- 禁止同时充放电；
- 功率平衡；
- 变压器物理上限；
- 日末 SOC。

不主动优化需量。

### 10.2 削峰或并网控制模式 `peak_shaving`

推荐分层求解。

第一层：

\[
\min\sum_tS_{grid,t}
\]

第二层：固定第一层最优缺口后：

\[
\min(C_{energy}+C_{deg})
\]

含义：先尽可能完成削峰，再在不恶化削峰结果的前提下降低成本。

### 10.3 需量降低模式 `demand_control`

第一层：

\[
\min P_{demand}^{max}
\]

得到最优值 \(P_{demand}^{max,*}\) 后增加：

\[
P_{demand}^{max}\le P_{demand}^{max,*}+\varepsilon
\]

第二层：

\[
\min(C_{energy}+C_{deg})
\]

注意：次级目标不再重复最小化 `C_demand`。

### 10.4 需求响应模式 `demand_response`

第一层：

\[
\min\sum_tS_{dr,t}
\]

第二层：固定响应缺口最优值后：

\[
\min(C_{energy}+C_{deg})
\]

### 10.5 综合优化模式 `comprehensive`

第一版可以使用加权目标：

\[
\min\left[
C_{energy}+C_{demand}+C_{deg}+C_{grid}^{penalty}+C_{dr}^{shortfall}
\right]
\]

更推荐实际开发使用分层优化：

1. 满足物理安全；
2. 最小化需求响应缺口；
3. 最小化并网目标缺口；
4. 最小化最大需量；
5. 最小化购电成本与衰减成本。

---

## 11. 优化层级

### 第一层：物理安全层

必须满足：

- 储能能量守恒；
- SOC 安全和备用边界；
- PCS/BMS 充放电功率；
- 禁止同时充放电；
- 园区功率平衡；
- 变压器绝对物理上限；
- 日末 SOC。

### 第二层：强制业务任务层

优先处理：

- 需求响应缺口；
- 外部调度任务；
- 应急任务。

### 第三层：策略目标层

根据模式选择：

- 削峰；
- 需量降低；
- 峰谷套利；
- 综合优化。

### 第四层：经济运行层

优化：

- 购电成本；
- 电池衰减；
- 后续版本可增加切换和平滑成本。

第一版暂不把新能源消纳作为独立优化层，只将其作为功率平衡输入和结果指标。

---

## 12. 求解器为什么能自动找到最优充放电计划

假设一天有 24 个时段，模型需要同时决定：

- 24 个充电功率；
- 24 个放电功率；
- 24 个储能电量状态；
- 24 个购电功率；
- 24 个光伏使用功率；
- 48 个充放电二进制状态；
- 可能还包括最大需量和业务缺口。

求解器执行过程可以理解为：

1. 枚举或搜索充电、放电和待机状态组合；
2. 对每种状态组合计算连续变量最优值；
3. 用物理约束排除不可行方案；
4. 用业务约束排除或惩罚不符合要求的方案；
5. 计算每个方案的目标函数值；
6. 找到目标函数值最小的可行方案。

真正让模型具有“全局判断能力”的关键，是储能电量状态更新：

\[
E_t=E_{t-1}+\eta_cP_{charge,t}\Delta t-\frac{P_{discharge,t}\Delta t}{\eta_d}
\]

该公式将所有时段连接起来。当前时段充放电不仅影响当前购电成本，也会改变后续所有时段可用 SOC。因此求解器会自动权衡：

- 现在是否充电；
- 现在是否放电；
- 是否为后续高价时段保留电量；
- 是否为光伏过剩预留容量；
- 是否为削峰或需求响应提前准备 SOC；
- 是否值得为一个较小价差消耗电池寿命。

---

## 13. 非直观结果示例

### 13.1 高价时不放电

可能原因：

- 后续价格更高；
- 后续存在削峰或需求响应任务；
- 当前 SOC 接近备用下限；
- 日末 SOC 约束要求保留电量；
- 当前价差不足以覆盖效率和衰减成本。

### 13.2 低价时不充电

可能原因：

- 后续存在光伏过剩，需要预留容量；
- SOC 已接近上限；
- 充电会导致并网功率超过限制；
- 日末 SOC 已足够；
- 未来价差不足以覆盖损耗和衰减。

### 13.3 普通价格时放电

可能原因：

- 需要为之后光伏预留容量；
- 当前需要削峰；
- 当前存在需求响应任务；
- 当前负荷峰值决定月度最大需量。

---

## 14. 推荐的开发架构

```text
storage_optimization/
├── config/
│   ├── default.yaml
│   └── strategy_profiles.yaml
├── data/
│   ├── schemas.py
│   └── validators.py
├── model/
│   ├── variables.py
│   ├── battery_constraints.py
│   ├── power_balance.py
│   ├── grid_constraints.py
│   ├── demand_constraints.py
│   ├── demand_response.py
│   ├── objectives.py
│   └── model_builder.py
├── solver/
│   ├── solve.py
│   └── hierarchical_solver.py
├── result/
│   ├── extractor.py
│   ├── validator.py
│   ├── metrics.py
│   └── explainer.py
├── tests/
│   ├── test_energy_balance.py
│   ├── test_soc_limits.py
│   ├── test_no_simultaneous_charge_discharge.py
│   ├── test_peak_shaving.py
│   ├── test_demand_control.py
│   └── test_demand_response.py
└── main.py
```

### 14.1 推荐技术栈

优先选择：

- Python；
- pandas；
- NumPy；
- Pyomo + HiGHS；

也可使用：

- PuLP + CBC/HiGHS；
- OR-Tools；
- Gurobi（有许可证时）。

第一版更推荐 Pyomo 或 PuLP，便于清晰表达变量、目标和约束。

---

## 15. 模型构建伪代码

```python
from enum import Enum


class Strategy(str, Enum):
    ECONOMIC = "economic"
    PEAK_SHAVING = "peak_shaving"
    DEMAND_CONTROL = "demand_control"
    DEMAND_RESPONSE = "demand_response"
    COMPREHENSIVE = "comprehensive"


def build_model(data, battery, config):
    model = create_milp_model()

    # 1. 创建决策变量
    add_core_variables(model, data, battery)

    # 2. 添加物理约束
    add_energy_state_constraints(model, data, battery)
    add_energy_bounds(model, data, battery, config)
    add_charge_discharge_power_limits(model, data, battery)
    add_mutual_exclusion_constraints(model, data)
    add_pv_usage_constraints(model, data)
    add_power_balance_constraints(model, data)
    add_grid_constraints(model, data, config)
    add_terminal_energy_constraint(model, battery, config)

    # 3. 根据策略添加业务约束
    if config.strategy in {
        Strategy.DEMAND_CONTROL,
        Strategy.COMPREHENSIVE,
    }:
        add_demand_charge_constraints(model, data, config)

    if config.strategy in {
        Strategy.DEMAND_RESPONSE,
        Strategy.COMPREHENSIVE,
    }:
        add_demand_response_constraints(model, data, config)

    if config.enable_cycle_limit:
        add_cycle_limit(model, data, battery, config)

    # 4. 添加目标函数
    add_objective(model, data, battery, config)

    return model
```

---

## 16. 分层求解伪代码

```python
def solve_hierarchical(model_factory, data, battery, config):
    if config.strategy == "peak_shaving":
        model_1 = model_factory(data, battery, config, objective="grid_shortfall")
        result_1 = solve(model_1)
        best_shortfall = value(model_1.total_grid_shortfall)

        model_2 = model_factory(
            data,
            battery,
            config,
            objective="economic",
            fixed_grid_shortfall=best_shortfall,
        )
        return solve(model_2)

    if config.strategy == "demand_control":
        model_1 = model_factory(data, battery, config, objective="max_demand")
        result_1 = solve(model_1)
        best_max_demand = value(model_1.max_demand)

        model_2 = model_factory(
            data,
            battery,
            config,
            objective="economic",
            max_demand_upper_bound=best_max_demand + config.epsilon,
        )
        return solve(model_2)

    if config.strategy == "demand_response":
        model_1 = model_factory(data, battery, config, objective="dr_shortfall")
        result_1 = solve(model_1)
        best_shortfall = value(model_1.total_dr_shortfall)

        model_2 = model_factory(
            data,
            battery,
            config,
            objective="economic",
            fixed_dr_shortfall=best_shortfall,
        )
        return solve(model_2)

    model = model_factory(data, battery, config)
    return solve(model)
```

---

## 17. 配置文件示例

```yaml
model:
  time_step_hours: 1.0
  strategy: comprehensive
  terminal_soc_mode: equal_initial
  allow_grid_export: false
  enable_cycle_limit: false
  use_hierarchical_optimization: true
  epsilon: 0.0001

battery:
  capacity_mwh: 4.0
  initial_soc: 0.50
  safety_min_soc: 0.10
  max_soc: 0.90
  reserve_soc: 0.20
  target_end_soc: 0.50
  max_charge_power_mw: 2.0
  max_discharge_power_mw: 2.0
  charge_efficiency: 0.95
  discharge_efficiency: 0.95
  degradation_cost_yuan_per_mwh_throughput: 50.0
  max_cycles_per_day: 1.5

grid:
  physical_grid_limit_mw: 8.0
  strategy_grid_target_mw: 7.0
  strategy_grid_target_is_hard: false
  grid_shortfall_penalty_yuan_per_mwh: 10000.0

demand:
  history_max_demand_mw: 7.5
  demand_price_yuan_per_mw_month: 40000.0

demand_response:
  enabled: true
  shortfall_penalty_yuan_per_mwh: 20000.0
```

---

## 18. 输入数据格式示例

```csv
time,load_mw,pv_forecast_mw,buy_price_yuan_per_mwh,grid_limit_mw,dr_baseline_mw,dr_required_mw
00:00,3.2,0.0,220,7.0,0.0,0.0
01:00,3.0,0.0,200,7.0,0.0,0.0
02:00,2.8,0.0,180,7.0,0.0,0.0
...
14:00,8.0,1.0,420,7.0,7.5,1.0
15:00,8.2,0.8,450,7.0,7.6,1.0
...
23:00,3.5,0.0,260,7.0,0.0,0.0
```

---

## 19. 输出结果格式

### 19.1 时段级结果

| 字段 | 含义 |
|---|---|
| `time` | 时段 |
| `load_mw` | 负荷 |
| `pv_forecast_mw` | 光伏预测 |
| `pv_used_mw` | 实际利用光伏 |
| `buy_price` | 电价 |
| `charge_power_mw` | 充电功率 |
| `discharge_power_mw` | 放电功率 |
| `grid_buy_power_mw` | 电网购电功率 |
| `energy_mwh` | 储能电量 |
| `soc` | SOC |
| `grid_shortfall_mw` | 削峰或并网目标缺口 |
| `dr_shortfall_mw` | 需求响应缺口 |
| `curtailed_pv_mw` | 未利用光伏 |
| `decision_reason` | 决策原因 |

### 19.2 汇总指标

- 无储能购电成本；
- 优化后购电成本；
- 电量成本节省；
- 电池衰减成本；
- 净节省；
- 调度前最大购电功率；
- 调度后最大购电功率；
- 本月计费最大需量；
- 并网目标缺口；
- 需求响应缺口；
- 光伏利用量；
- 未利用光伏量；
- 初始 SOC；
- 最低 SOC；
- 最高 SOC；
- 日末 SOC；
- 总充电量；
- 总放电量；
- 等效循环次数；
- 充放电切换次数，仅统计不约束。

---

## 20. 结果解释规则

结果解释不依赖大语言模型也应先生成结构化原因。

### 20.1 高价不放电

可依次检查：

1. SOC 是否接近运行下限；
2. 后续是否存在更高价格；
3. 后续是否存在并网控制任务；
4. 后续是否存在需求响应任务；
5. 日末 SOC 是否限制放电；
6. 当前价差是否不足以覆盖效率和衰减成本。

### 20.2 低价不充电

可依次检查：

1. SOC 是否接近上限；
2. 充电后是否导致并网功率越限；
3. 后续是否存在光伏过剩，需要预留空间；
4. 后续高价是否不足以覆盖损耗和衰减；
5. 日末 SOC 是否已满足。

### 20.3 普通价格时放电

可依次检查：

1. 是否需要削峰；
2. 是否触发需求响应；
3. 是否需要降低月度最大需量；
4. 是否需要为后续光伏预留容量。

---

## 21. 求解结果校验

求解器返回最优解后必须二次校验。

### 21.1 功率平衡

每个时段验证：

\[
P_{buy,t}+P_{pv,t}^{used}+P_{discharge,t}-P_{load,t}-P_{charge,t}=0
\]

### 21.2 电量状态

每个时段重新计算：

\[
E_t^{check}=E_{t-1}+\eta_cP_{charge,t}\Delta t-\frac{P_{discharge,t}\Delta t}{\eta_d}
\]

检查与求解结果差异是否在容差范围内。

### 21.3 SOC 边界

\[
E_{min,t}^{op}\le E_t\le E_{max}
\]

### 21.4 充放电互斥

不得出现：

```text
charge_power > tolerance 且 discharge_power > tolerance
```

### 21.5 功率边界

检查充放电功率是否超过 PCS/BMS 限制。

### 21.6 日末 SOC

检查是否满足目标。

### 21.7 单位校验

重点检查：

- 15 分钟是否乘以 0.25；
- 电价是否为元/MWh；
- 需量单位是否正确换算；
- 充放电效率是否重复计算；
- 衰减成本是否重复计算。

---

## 22. 必须编写的单元测试

### 22.1 无价差测试

所有时段电价相同，并设置衰减成本。

预期：储能不应进行无意义充放电。

### 22.2 明确峰谷价差测试

低价时段和高价时段清晰，日末 SOC 等于初始 SOC。

预期：低价充电、高价放电。

### 22.3 SOC 上限测试

初始 SOC 接近上限。

预期：充电功率被自动限制。

### 22.4 SOC 下限测试

初始 SOC 接近运行下限。

预期：放电功率被自动限制。

### 22.5 禁止同时充放电测试

检查所有时段充电和放电不能同时大于容差。

### 22.6 光伏过剩测试

光伏大于负荷且不允许上网。

预期：优先使用光伏充电；储能满后允许出现未利用光伏，模型仍有解。

### 22.7 削峰能力充足测试

净负荷超过控制线，但储能功率和电量充足。

预期：`grid_shortfall = 0`。

### 22.8 削峰能力不足测试

净负荷超过控制线，储能最大功率不足。

预期：模型有解，并输出 `grid_shortfall > 0`。

### 22.9 需量历史值测试

本月历史最大需量高于当天所有购电功率。

预期：需量模式不应为了降低当日峰值进行无经济意义的放电。

### 22.10 需求响应测试

响应任务需要提前准备电量。

预期：模型在响应前充电，并在响应时段减少购电。

### 22.11 需求响应不可完成测试

设备容量不足。

预期：模型有解，输出明确的响应缺口。

### 22.12 时间粒度一致性测试

使用同一物理场景分别以 1 小时和 15 分钟建模。

预期：累计能量和成本结果在合理误差内一致。

---

## 23. 第一版验收标准

模型应满足：

1. 能完成峰谷套利、削峰、需量控制、需求响应和综合优化模式；
2. 所有模式共用同一物理模型；
3. 策略切换只改变目标、业务约束和优先级；
4. 不允许同时充放电；
5. SOC、电量和功率平衡正确；
6. 日末 SOC 可配置；
7. 光伏过剩时模型不会因禁止上网而无解；
8. 削峰或需求响应不能完全完成时，能够输出业务缺口；
9. 需量模式正确关联当日购电功率和历史最大需量；
10. 输出时段级调度计划和汇总经济指标；
11. 输出结构化决策原因；
12. 所有核心公式均有单元测试。

---

## 24. 开发顺序建议

### 第一步：仅实现峰谷套利

保留：

- 负荷；
- 电价；
- 储能；
- SOC；
- 购电成本；
- 衰减成本；
- 日末 SOC。

### 第二步：加入光伏

增加：

- 光伏预测；
- 光伏使用变量；
- 不允许反向上网；
- 未利用光伏统计。

### 第三步：加入并网功率控制

增加：

- 并网目标；
- 目标缺口；
- 削峰分层求解。

### 第四步：加入需量模式

增加：

- 历史最大需量；
- 最大需量变量；
- 需量分层求解。

### 第五步：加入需求响应

增加：

- 基线；
- 响应要求；
- 响应缺口；
- 响应分层求解。

### 第六步：实现统一策略配置和结果解释

---

## 25. 第一版最终范围总结

第一版模型保留：

> 储能电量状态、SOC/备用边界、充放电功率、充放电互斥、光伏使用、园区功率平衡、并网功率控制、日末 SOC、购电成本、电池衰减、月度需量和需求响应。

第一版暂不考虑：

> 售电、弃光价值、频繁切换、功率爬坡、复杂电池寿命、滚动优化和不确定性优化。

模型的核心优化逻辑是：

> 决策变量描述“每个时段可以做什么”，物理约束限定“哪些方案能够执行”，业务约束限定“哪些方案符合运行要求”，目标函数从所有可执行方案中选择综合成本最低或业务效果最优的全天充放电计划。

