# S1-06 优化引擎小闭环实施计划

## 目标

用纯算法包跑通阶段一单储能日前峰谷套利：

- 输入：`SnapshotContent`
- 求解：Pyomo + HiGHS MILP
- 输出：96 点 `DispatchPlan`、求解摘要、收益摘要
- 校验：独立复算功率平衡、SOC 演化、互斥、边界、期末 SOC、收益勾稽

## 范围

本小闭环只做算法层，不落库、不发布计划、不接仿真执行。
API 与持久化在纯优化内核通过后再接入。

## 文件

- `apps/optimizer/src/energy_optimizer/model.py`
  - 组装 MILP 变量、约束、目标函数
  - 调用 HiGHS 求解
- `apps/optimizer/src/energy_optimizer/validator.py`
  - 独立复算并返回结构化校验结果
- `apps/optimizer/src/energy_optimizer/benefit.py`
  - 计算无储能基线与优化后收益
- `apps/optimizer/src/energy_optimizer/result.py`
  - 优化小闭环返回模型
- `tests/unit/test_optimizer_*.py`
  - 黄金样例、边界场景、校验器、收益勾稽

## 测试顺序

1. 4 点黄金样例：低价充电、高价放电，手算最优解可验证
2. 96 点清晰峰谷价差：净收益为正，求解 < 10 秒
3. 全天平价：不产生循环，原因码为 `NO_ACTION_LOW_SPREAD`
4. 期末 SOC：末端电量与初始电量偏差不超过 1% 容量
5. 零功率与零容量边界：返回全待机计划
6. 独立校验器：故意破坏功率平衡、SOC、互斥、边界时必须报错
7. 收益勾稽：`gross = baseline - optimized`，`net = gross - degradation`

## 非目标

- 不做需量、滚动优化、分位数、不确定性、多储能
- 不做真实设备控制
- 不改 `docs/03` 字段名、单位、枚举
