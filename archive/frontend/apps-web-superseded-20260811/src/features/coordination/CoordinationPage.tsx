import { BatteryCharging, CircleGauge, Factory, Gauge, Sun } from "lucide-react";

import type { DashboardData } from "@/api/types";
import { CoordinationChart, EnergyFlowSankey, PvAllocationDoughnut, SocRing } from "@/components/Charts";
import { KpiStrip, MetricList, Panel } from "@/components/DashboardUi";
import { formatEnergy, formatMoney, formatPower, storageState } from "@/features/shared/viewModel";

export function CoordinationPage({ data }: { data: DashboardData }) {
  const { display, overview } = data;
  const energy = display.energy;
  const indicators = display.indicators;
  const latestStorage = display.series.at(-1)?.storage_power_kw ?? 0;
  return <div className="screen coordination-screen">
    <KpiStrip items={[
      { label: "今日发电量", value: formatEnergy(energy.pv_generation_kwh), icon: Sun, tone: "accent-green" },
      { label: "今日充电量", value: formatEnergy(energy.storage_charge_kwh), icon: BatteryCharging },
      { label: "今日放电量", value: formatEnergy(energy.storage_discharge_kwh), icon: BatteryCharging, tone: "accent-purple" },
      { label: "今日购电量", value: formatEnergy(energy.grid_import_kwh), icon: Factory, tone: "accent-blue" },
      { label: "今日用电量", value: formatEnergy(energy.load_kwh), icon: Gauge },
      { label: "光伏利用率", value: `${indicators.pv_self_use_rate_percent.toFixed(1)}%`, icon: CircleGauge, tone: "accent-green" },
    ]} />
    <div className="coordination-top">
      <Panel title="今日能源协同运行" aside={<span className="source-tag">今日实时 · 15 分钟更新</span>} className="coordination-top-left">
        <CoordinationChart display={display} />
      </Panel>
      <Panel title="今日能量流向" aside={<span className="source-tag">今日累计</span>} className="coordination-top-right">
        <div className="flow-summary"><span>光伏 <b>{formatEnergy(energy.pv_generation_kwh)}</b></span><span>利用率 <b>{indicators.pv_self_use_rate_percent.toFixed(1)}%</b></span></div>
        <EnergyFlowSankey display={display} />
        <MetricList items={[
          { label: "园区负荷", value: formatEnergy(energy.load_kwh) },
          { label: "储能充电", value: formatEnergy(energy.storage_charge_kwh) },
          { label: "上网", value: formatEnergy(energy.grid_export_kwh) },
        ]} />
      </Panel>
    </div>
    <div className="coordination-bottom">
      <Panel title="光伏运行概况" className="bottom-panel">
        <MetricList items={[
          { label: "当前出力", value: formatPower(overview.pv_kw), tone: "accent-green" },
          { label: "今日发电", value: formatEnergy(energy.pv_generation_kwh) },
          { label: "峰值功率", value: formatPower(indicators.peak_pv_kw) },
          { label: "峰值时刻", value: indicators.peak_pv_at?.slice(11, 16) || "--" },
          { label: "当前状态", value: "正常", tone: "accent-green" },
        ]} />
      </Panel>
      <Panel title="光伏去向" className="bottom-panel">
        <PvAllocationDoughnut allocation={display.pv_allocation} />
      </Panel>
      <Panel title="储能运行概况" className="bottom-panel">
        <div className="soc-ring-wrap"><SocRing soc={overview.soc_percent} /></div>
        <MetricList items={[
          { label: "当前状态", value: storageState(latestStorage) },
          { label: "当前功率", value: formatPower(latestStorage) },
          { label: "今日充 / 放", value: `${formatEnergy(energy.storage_charge_kwh)} / ${formatEnergy(energy.storage_discharge_kwh)}` },
          { label: "今日循环", value: `${indicators.equivalent_cycles.toFixed(2)} 次` },
        ]} />
      </Panel>
      <Panel title="储能作用" className="bottom-panel">
        <MetricList items={[
          { label: "削峰贡献", value: indicators.peak_reduction_kw == null ? "--" : formatPower(indicators.peak_reduction_kw) },
          { label: "套利收益", value: formatMoney(overview.net_benefit_yuan), tone: "accent-green" },
          { label: "自用率提升", value: `+${(indicators.pv_self_use_rate_percent - 60).toFixed(1)}%` },
          { label: "减少购电", value: formatEnergy(energy.storage_discharge_kwh * 0.6) },
        ]} />
      </Panel>
    </div>
  </div>;
}
