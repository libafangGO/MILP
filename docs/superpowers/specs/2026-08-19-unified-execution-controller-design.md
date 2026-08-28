# 统一日内执行修正模型设计

## 1. 目标与边界

日内执行层以日前 MILP 的 `P_plan` 为基准，在每个 15 分钟时段按真实负荷、光伏、SOC、设备能力和已生效执行承诺，计算安全、可解释且可复现的 `P_execution`。日前 MILP 仍是唯一的计划生成器；本设计不引入滚动优化、MPC、真实 PCS/BMS 控制，也不覆盖已发布计划或历史快照。

经济最优、需量与容量控制、需求响应、综合价值均使用同一控制器。策略差异只能通过数据化的承诺表达，控制器不得按策略名称分支。

## 2. 真实优先级

```text
物理安全与硬边界
    → 执行业务承诺（Commitments）
    → 日末 SOC 可达性
    → 与日前 P_plan 偏差最小化
```

- SOC 上下限、设备额定/实时可用充放电功率属于第一层，绝不放宽。
- 日末 SOC 回到日初 SOC `±5` 个百分点属于第三层目标，不能与物理 SOC 边界混淆。
- Commitment 与日末 SOC 目标冲突时，保留物理安全，优先减少 Commitment 缺口，并显式记录日末 SOC 偏差。

## 3. ExecutionCommitments

每个时段从不可变计划快照解析当前生效承诺：

```text
grid_import_cap_kw: number | null
dr_baseline_grid_import_kw: number | null
dr_required_reduction_kw: number | null
dr_baseline_source: EXTERNAL | REFERENCE_PLAN
reserve_soc_percent: number | null
terminal_soc_target_percent: number
terminal_soc_tolerance_percent: 5
```

| 策略 | 当前有效承诺 |
|---|---|
| 经济最优 | 无额外业务承诺 |
| 需量与容量控制 | 启用时的购电上限 |
| 需求响应 | 响应窗口内的 DR 承诺 |
| 综合价值 | 当前有效购电上限与 DR 承诺的并集 |

## 4. DR 基线

DR 基线不得默认使用已经包含 DR 动作的最终 `Grid_plan`，否则会产生重复削减。

`dr_baseline_grid_import_kw` 仅可来自：

1. 外部 DR 平台确认的基线（`EXTERNAL`）；或
2. 同日同时段、显式标记为“无 DR 承诺”的独立参考计划（`REFERENCE_PLAN`）。

数值、来源、参考计划 ID（如有）和版本必须写入快照。响应窗口内：

```text
DR 目标购电功率 = DR 基线购电功率 - DR 要求削减功率
P_execution ≥ 实际负荷 - 实际光伏 - DR 目标购电功率
```

购电上限和 DR 同时生效时，均转换为储能功率下界并取最大值；窗口外不施加 DR 承诺。

## 5. 可行域构造

储能功率正值为放电、负值为充电。

### 5.1 物理可行域

实时 SOC、SOC 上下限、效率、额定功率和实时可用充放电能力决定：

```text
F_physical = [p_min, p_max]
```

### 5.2 Commitment 可行域

```text
p_commitment_min = max(所有当前有效承诺下界)
F_commitment = [p_commitment_min, +∞)
```

### 5.3 日末 SOC 可达域

日末目标区间：

```text
[day_start_soc - 5%, day_start_soc + 5%]
```

基于当前能量、剩余可用充电能力和剩余可用放电能力，同时计算：

```text
p_terminal_min：避免日末 SOC 高于上限时，当前至少需要的放电功率
p_terminal_max：避免日末 SOC 低于下限时，当前最多允许的放电功率
F_terminal = [p_terminal_min, p_terminal_max]
```

这样既处理“不能放太多”，也处理“当前不能继续充电、甚至需适度放电”的情形。

## 6. 选点与降级规则

完整可行域：

```text
F_all = F_physical ∩ F_commitment ∩ F_terminal
```

若 `F_all` 非空：

```text
P_execution = projection(P_plan, F_all)
```

即选择完整可行域中与日前计划最接近的功率。

若 `F_all` 为空，进入 `DEGRADED`，按以下词典序选择唯一的 `P_execution`：

1. 始终满足 `F_physical`；
2. 在物理可行域内最小化业务承诺未达成量；
3. 在业务承诺未达成量相同的候选中，最小化日末 SOC 目标区间偏差；
4. 前三项相同时，最小化 `abs(P_execution - P_plan)`。

控制器不得以后续修正静默覆盖前序决策。

## 7. 状态与解释

| 状态 | 含义 |
|---|---|
| `NORMAL` | `P_execution = P_plan`。 |
| `RECOVERY` | 已修正且物理边界、承诺、日末 SOC 均可达。 |
| `DEGRADED` | 物理可行域内无法同时满足所有承诺与日末 SOC 目标。 |

原因码包括：

```text
PLAN_FOLLOWED
GRID_IMPORT_CAP_CORRECTION
DR_COMMITMENT_CORRECTION
TERMINAL_SOC_GUARD
GRID_IMPORT_CAP_UNREACHABLE
DR_COMMITMENT_UNREACHABLE
COMMITMENT_TERMINAL_SOC_CONFLICT
TERMINAL_SOC_UNREACHABLE
```

执行点记录计划/执行功率、实时购电与上网、各承诺目标和缺口、日末 SOC 预测偏差、状态和原因码。页面据此统一解释修正，不使用策略专属模板。

## 8. 契约、快照与验证

- 默认终端 SOC 容差由 `±1%` 变更为相对日初 SOC 的 `±5` 个百分点，并同步至优化请求、领域模型、快照、MILP 终端约束和执行判断。
- `ExecutionCommitments`、DR 基线及来源必须存入快照；历史计划和执行记录不可覆盖。
- 使用 `REFERENCE_PLAN` 时，必须保存独立的无 DR 参考计划，禁止从最终含 DR 计划反推。
- 新字段先更新领域/API 契约和 Web schema，再实现服务代码。

测试覆盖：硬边界；购电上限；外部/参考计划 DR 基线；综合承诺交集；日末 SOC `±5%`；`p_terminal_min` 与 `p_terminal_max`；Commitment/SOC 冲突的词典序降级；96 点能量平衡；快照不可变与确定性重放。

实施顺序：更新契约与文档 → 持久化承诺和 DR 基线 → 测试先行重构控制器 → 更新重放/工作流 → 更新页面解释与回归测试 → 登记维护日志。
