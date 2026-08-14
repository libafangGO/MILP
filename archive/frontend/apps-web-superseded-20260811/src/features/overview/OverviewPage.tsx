import { Battery, Gauge, Sun } from "lucide-react";

import type { DashboardData } from "@/api/types";
import { BenefitChart, EnergyCompositionChart, PowerChart, StoragePlanPreviewChart, StrategyScoreChart, TariffInputChart } from "@/components/Charts";
import { EnergyFlowScene } from "@/components/EnergyFlowScene";
import { KpiStrip, MetricList, Panel } from "@/components/DashboardUi";
import { formatMoney, formatPower, profileLabel } from "@/features/shared/viewModel";

export function OverviewPage({ data }: { data: DashboardData }) {
  const freshness = data.overview.data_freshness_seconds;
  return <div className="screen overview-screen figma-replica">
    <KpiStrip items={[
      { label: "光伏装机容量", value: data.configuration.pv_spec.installed_kwp.toFixed(2), unit: "kWp", icon: Sun },
      { label: "储能装机容量", value: `${data.configuration.storage_spec.max_discharge_kw.toFixed(0)}/${data.configuration.storage_spec.capacity_kwh.toFixed(0)}`, unit: "kW/kWh", icon: Battery },
      { label: "当前收益", value: data.overview.net_benefit_yuan == null ? "--" : data.overview.net_benefit_yuan.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }), unit: data.overview.net_benefit_yuan == null ? undefined : "元", icon: Gauge },
    ]} />
    {freshness != null && freshness > 300 && <div className="stale-banner">数据延迟 {Math.round(freshness / 60)} 分钟，当前显示最近一次有效值</div>}
      <div className="overview-main">
      <div className="overview-column left">
        <Panel title="运行功率曲线" className="overview-chart overview-row-1"><PowerChart display={data.display} compact /></Panel>
        <Panel title="明日调度输入" aside={<span className="source-tag">{data.configuration.tariff_plan.is_demo ? "演示电价" : "正式电价"}</span>} className="input-panel overview-row-2">
          <TariffInputChart configuration={data.configuration} display={data.display} />
        </Panel>
        <Panel title="收益统计" aside={<span className="source-tag">模拟统计</span>} className="benefit-panel overview-row-3">
          <div className="benefit-total"><span>本月净收益</span><strong>{formatMoney(data.benefits.simulated_month_net_benefit_yuan)}</strong><small>来源：已落库 MILP 方案</small></div>
          {data.benefits.items.length ? <BenefitChart trend={data.benefits} /> : <div className="mini-empty">本月暂无已求解方案</div>}
        </Panel>
      </div>

      <div className="overview-center">
        <Panel title="" aside={<span className="live-tag"><i />实时</span>} className="flow-panel">
          <div className="flow-scale-wrap">
            <EnergyFlowScene data={data} />
          </div>
        </Panel>
      </div>

      <div className="overview-column right">
        <Panel title="策略评分" className="strategy-summary overview-row-1">
          <div className="recommendation"><span>系统推荐</span><strong>{profileLabel(data.recommendation.recommended_profile)}</strong><p>{reasonText(data.recommendation.reason_codes)}</p></div>
          <StrategyScoreChart recommendation={data.recommendation} />
        </Panel>
        <Panel title="储能调度计划" className="storage-plan-panel overview-row-2">
          <StoragePlanPreviewChart display={data.display} />
          <MetricList items={[
            { label: "峰值购电", value: formatPower(data.display.indicators.peak_grid_import_kw) },
            { label: "日末 SOC", value: `${data.display.series.at(-1)?.soc_percent.toFixed(0) ?? "--"}%` },
            { label: "等效循环", value: `${data.display.indicators.equivalent_cycles.toFixed(2)} 次` },
          ]} />
        </Panel>
        <Panel title="电量构成" className="energy-totals overview-row-3">
          <EnergyCompositionChart display={data.display} />
        </Panel>
      </div>
    </div>
  </div>;
}

function reasonText(reasons: string[]): string {
  const labels: Record<string, string> = {
    ECONOMIC_OPERATION: "当前边界适合按分时电价执行经济运行。",
    CAPACITY_RISK: "预测购电峰值接近容量边界，建议控制需量与容量风险。",
    ACTIVE_DEMAND_RESPONSE: "存在已配置的需求响应窗口。",
    MULTIPLE_VALUE_CONSTRAINTS: "容量约束与需求响应同时生效，建议综合权衡。",
  };
  return reasons.map((reason) => labels[reason] || reason).join(" ");
}
