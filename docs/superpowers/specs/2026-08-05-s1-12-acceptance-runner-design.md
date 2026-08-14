# S1-12 阶段一验收脚本设计规格

## 目标

提供一个可重复运行的阶段一验收入口，自动执行关键场景，验证连续仿真、96 点计划、发布状态、执行点和净收益，并输出 JSON 报告。

## 范围

- 新增脚本：`scripts/run_stage1_acceptance.py`
- 默认运行：
  - `scn_S01` 连续 7 个仿真日
  - `scn_S02`—`scn_S06` 各运行 1 个仿真日
- 每个场景通过既有 workflow API 逻辑完成：
  - 场景生成
  - 负荷/PV 预测
  - MILP 优化
  - 仿真发布
  - 执行点落库
- 输出报告：
  - 场景 ID
  - 运行天数
  - 每日计划 ID、状态、计划点数、执行点数、净收益
  - 场景是否通过
  - 总体是否通过

## 非范围

- 不生成 PDF/Word 报告。
- 不做 UI 自动化截图。
- 不做真实设备控制。
- 不实现阶段二偏差、机会损失、周/月复盘。

## 数据与物理边界

- 验收脚本不生成调度数字，只调用 workflow，调度数字仍来自 MILP。
- 验收脚本不计算权威收益，只检查 API/仓储返回的收益字段。
- 默认使用指定或临时 SQLite 数据库，保证可复现且不污染开发库。

## 命令

```powershell
uv run python scripts/run_stage1_acceptance.py --output .tmp/stage1_acceptance.json
```

可选参数：

- `--database-url`
- `--start-date`
- `--park-id`
- `--output`

## 验证

- 单元测试覆盖报告判定逻辑。
- 脚本实际运行一次，输出 JSON，且总体 `passed = true`。
- 完整回归：`pytest`、`ruff`、`mypy`、时钟红线、前端构建。
