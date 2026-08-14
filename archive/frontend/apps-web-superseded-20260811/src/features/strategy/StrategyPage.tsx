import { Battery, BrainCircuit, CircleDollarSign, Gauge, RefreshCcw, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";

import { loadPlan } from "@/api/client";
import type { DashboardData, ObjectiveProfile, OptimizationDetail } from "@/api/types";
import { PlanChart } from "@/components/Charts";
import { KpiStrip, MetricList, Panel } from "@/components/DashboardUi";
import { actionSegments, formatMoney, formatPower, profileLabel } from "@/features/shared/viewModel";

const selectable: ObjectiveProfile[] = ["ECONOMIC_OPTIMAL", "DEMAND_CAPACITY_CONTROL", "DEMAND_RESPONSE", "COMPREHENSIVE_VALUE"];
const descriptions: Record<ObjectiveProfile, { summary: string; target: string; scenarios: string[] }> = {
  STAGE_1_ARBITRAGE: { summary: "阶段一基础峰谷套利。", target: "降低购电成本", scenarios: [] },
  ECONOMIC_OPTIMAL: { summary: "以直接电费收益最大为目标，在低价时段充电、高价时段放电。", target: "电费收益最大化", scenarios: ["峰谷价差明显", "日常经济运行"] },
  DEMAND_CAPACITY_CONTROL: { summary: "同时约束最大购电功率和容量边界，降低需量费用及越限风险。", target: "需量与容量风险控制", scenarios: ["预测负荷峰值较高", "容量边界接近"] },
  DEMAND_RESPONSE: { summary: "在已配置的需求响应窗口内评估响应收益与执行代价。", target: "履约价值最大化", scenarios: ["存在 DR 邀约", "响应参数完整"] },
  COMPREHENSIVE_VALUE: { summary: "统一折算电费、需量与容量、需求响应、弃光和运行风险，选择综合价值更高的方案。", target: "综合价值最优", scenarios: ["多类业务约束同时生效", "需要统一权衡"] },
};

export function StrategyPage({ data }: { data: DashboardData }) {
  const [selected, setSelected] = useState<ObjectiveProfile>(data.recommendation.recommended_profile);
  const [plan, setPlan] = useState<OptimizationDetail | null>(null);
  const [planLoading, setPlanLoading] = useState(false);
  const availability = data.recommendation.profiles.find((item) => item.objective_profile === selected);

  useEffect(() => {
    if (!availability?.plan_id) { setPlan(null); return; }
    let active = true;
    setPlanLoading(true);
    loadPlan(availability.plan_id).then((result) => { if (active) setPlan(result); }).catch(() => { if (active) setPlan(null); }).finally(() => { if (active) setPlanLoading(false); });
    return () => { active = false; };
  }, [availability?.plan_id]);

  const terminalSoc = plan?.points.at(-1)?.planned_soc_percent;
  return <div className="screen strategy-screen">
    <KpiStrip items={[
      { label: "当前策略", value: plan ? profileLabel(plan.objective_profile) : "暂无结果", icon: BrainCircuit },
      { label: "推荐策略", value: profileLabel(data.recommendation.recommended_profile), icon: ShieldCheck, tone: "accent-green" },
      { label: "预计净收益", value: formatMoney(plan?.summary.net_benefit_yuan ?? null), icon: CircleDollarSign, tone: "accent-green" },
      { label: "最大购电功率", value: plan ? formatPower(Math.max(...plan.points.map((p) => p.grid_import_kw))) : "--", icon: Gauge },
      { label: "日末 SOC", value: terminalSoc == null ? "--" : `${terminalSoc.toFixed(1)}%`, icon: Battery, tone: "accent-yellow" },
      { label: "等效循环", value: plan ? `${plan.summary.equivalent_cycles.toFixed(2)} 次` : "--", icon: RefreshCcw },
    ]} />
    <div className="strategy-main">
      <Panel title="策略选择" className="strategy-selector"><div className="profile-list">{selectable.map((profile) => { const item = data.recommendation.profiles.find((p) => p.objective_profile === profile); return <button key={profile} className={selected === profile ? "selected" : ""} onClick={() => setSelected(profile)}><span>{profileLabel(profile)}</span>{profile === data.recommendation.recommended_profile && <em>推荐</em>}<small>{item?.plan_id ? `${item.plan_date} 已求解` : "暂无求解结果"}</small></button>; })}</div></Panel>
      <div className="strategy-center">
        <Panel title="策略说明" aside={<span className="source-tag">MILP 优化</span>}><div className="strategy-copy"><h3>{profileLabel(selected)}</h3><p>{descriptions[selected].summary}</p><div className="logic-flow"><span>预测数据</span><b>→</b><span>运行边界</span><b>→</b><span>MILP 求解</span><b>→</b><span>96 点计划</span></div><div className="scenario-tags">{descriptions[selected].scenarios.map((item) => <span key={item}>{item}</span>)}</div></div></Panel>
        <Panel title="方案功率与 SOC" className="plan-chart-panel">{planLoading ? <div className="mini-empty">正在读取方案</div> : plan ? <PlanChart plan={plan} /> : <div className="mini-empty">该策略暂无已落库求解结果</div>}</Panel>
      </div>
      <Panel title="策略效果" className="strategy-effect">{plan ? <><div className="effect-hero"><span>预计净收益</span><strong>{formatMoney(plan.summary.net_benefit_yuan)}</strong><small>相对无储能基线</small></div><MetricList items={[
        { label: "基线成本", value: formatMoney(plan.summary.baseline_cost_yuan) },
        { label: "优化成本", value: formatMoney(plan.summary.optimized_cost_yuan) },
        { label: "退化成本", value: formatMoney(plan.summary.degradation_cost_yuan) },
        { label: "求解器", value: plan.solver },
        { label: "计划点数", value: `${plan.points.length} 点` },
        { label: "目标", value: descriptions[selected].target },
      ]} /></> : <div className="mini-empty">选择有求解结果的策略查看效果</div>}</Panel>
    </div>
    <Panel title="明日策略执行时间轴" aside={<span className="source-tag">正值放电 · 负值充电</span>} className="strategy-timeline">
      {plan ? <><div className="timeline-track">{actionSegments(plan.points).map((segment, index) => <div key={`${segment.action}-${index}`} className={`timeline-segment action-${segment.action}`} style={{ width: `${((segment.endIndex - segment.startIndex) / plan.points.length) * 100}%` }}><span>{segment.action}</span></div>)}</div><div className="timeline-hours"><span>00:00</span><span>04:00</span><span>08:00</span><span>12:00</span><span>16:00</span><span>20:00</span><span>24:00</span></div></> : <div className="mini-empty">暂无可展示的 96 点执行计划</div>}
    </Panel>
  </div>;
}
