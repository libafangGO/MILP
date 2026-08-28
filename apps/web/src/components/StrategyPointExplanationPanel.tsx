import { RefreshCw } from "lucide-react";
import type {
  StrategyExplanationLayer,
  StrategyPointExplanation,
  StrategyReasonDetail
} from "../api/types";

interface StrategyPointExplanationPanelProps {
  explanation: StrategyPointExplanation | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

const kw = (value: number | null): string => value == null ? "—" : `${Math.round(value)} kW`;
const percent = (value: number | null): string => value == null ? "—" : `${value.toFixed(1)}%`;
const price = (value: number | null): string => value == null ? "—" : `${value.toFixed(3)} 元/kWh`;
const layerText = (layer: StrategyExplanationLayer): string => `第${layer.level}层：${layer.title}`;

const actionText = (action: string | null): string => {
  if (action === "CHARGE") return "充电";
  if (action === "DISCHARGE") return "放电";
  if (action === "IDLE") return "待机";
  return "—";
};

const executionResultText = (
  status: string | null,
  hasAdjustment: boolean
): string => {
  if (!hasAdjustment) return "正常跟随";
  if (status === "DEGRADED") return "受约束执行";
  return "已修正执行";
};

const reasonBlock = (reason: StrategyReasonDetail | null, secondary: StrategyReasonDetail[]) => (
  <div className="strategy-point-reasons">
    {reason && (
      <div className="strategy-point-primary-reason">
        <strong>{reason.title}</strong>
        <span>{reason.description}</span>
      </div>
    )}
    {secondary.length > 0 && (
      <div className="strategy-point-secondary-reasons">
        {secondary.map((item) => <span key={item.code}>{item.title}：{item.description}</span>)}
      </div>
    )}
  </div>
);

export const StrategyPointExplanationPanel = ({
  explanation,
  loading,
  error,
  onRetry
}: StrategyPointExplanationPanelProps) => {
  if (loading) return <div className="strategy-point-explanation is-loading">时点解释加载中</div>;
  if (error) {
    return (
      <div className="strategy-point-explanation is-error">
        <span>时点解释加载失败：{error}</span>
        <button type="button" aria-label="重试时点解释" title="重试" onClick={onRetry}>
          <RefreshCw size={14} />
        </button>
      </div>
    );
  }
  if (!explanation) return <div className="strategy-point-explanation is-empty">请选择一个 15 分钟时点查看策略解释</div>;

  const { day_ahead: planned, execution } = explanation;
  const hasAdjustment = execution.available && (
    execution.adjustment_trigger_layer !== null
    || execution.final_limiting_layer !== null
    || Math.abs(execution.storage_deviation_kw ?? 0) > 0.001
    || execution.status === "DEVIATED"
    || execution.status === "DEGRADED"
  );
  const executionSummary = execution.available
    ? `实际执行${actionText(execution.action)} ${kw(execution.executed_storage_kw)}`
    : execution.availability_reason === "PENDING"
      ? "实际执行尚未发生"
      : execution.availability_reason === "PLAN_FOLLOW_COMPATIBILITY"
        ? "暂无真实执行证据"
        : "缺少执行解释记录";

  return (
    <div className="strategy-point-explanation">
      <div className="strategy-point-headline">
        <strong>{explanation.slot_start.slice(11, 16)}-{explanation.slot_end.slice(11, 16)}</strong>
        <span>日前计划{actionText(planned.action)} {kw(planned.storage_power_kw)}</span>
        {execution.available ? (
          <>
            <span>执行结果 {executionResultText(execution.status, hasAdjustment)}</span>
            <span>较计划 {kw(execution.storage_deviation_kw)}</span>
          </>
        ) : <span>{executionSummary}</span>}
      </div>
      <div className="strategy-point-columns">
        <section className="strategy-point-column">
          <h3>日前策略</h3>
          <div className="strategy-point-values">
            <span>预测负荷 <b>{kw(planned.forecast_load_kw)}</b></span>
            <span>预测光伏 <b>{kw(planned.forecast_pv_kw)}</b></span>
            <span>电价 <b>{price(planned.tariff_price_yuan_per_kwh)}</b></span>
            <span>计划 SOC <b>{percent(planned.planned_soc_start_percent)} → {percent(planned.planned_soc_end_percent)}</b></span>
            <span>电网购电 <b>{kw(planned.grid_import_kw)}</b></span>
            <span>电网上网 <b>{kw(planned.grid_export_kw)}</b></span>
          </div>
          {reasonBlock(planned.primary_reason, planned.secondary_reasons)}
        </section>
        <section className="strategy-point-column">
          <h3>实际执行</h3>
          {execution.available ? (
            <>
              <div className="strategy-point-values">
                <span>实测负荷 <b>{kw(execution.actual_load_kw)}</b></span>
                <span>实测光伏 <b>{kw(execution.actual_pv_kw)}</b></span>
                <span>实测净负荷 <b>{kw(execution.actual_net_load_kw)}</b></span>
                <span>实际储能 <b>{kw(execution.executed_storage_kw)}</b></span>
                <span>实际 SOC <b>{percent(execution.executed_soc_start_percent)} → {percent(execution.executed_soc_end_percent)}</b></span>
              </div>
              <div className={`strategy-point-execution-summary${hasAdjustment ? " is-adjusted" : ""}`}>
                <strong>{hasAdjustment ? "修正说明" : "执行说明"}</strong>
                <span>{hasAdjustment
                  ? execution.primary_reason?.description ?? "检测到执行功率偏差，请查看约束详情。"
                  : "按日前储能计划执行。实测负荷和光伏偏差由电网吸收，未触发储能功率调整。"}</span>
              </div>
              <details className="strategy-point-execution-details" open={hasAdjustment}>
                <summary>查看约束详情</summary>
                <div className="strategy-point-details-values">
                  <span>请求储能功率 <b>{kw(execution.requested_storage_kw)}</b></span>
                  <span>实际购电 <b>{kw(execution.actual_grid_import_kw)}</b></span>
                  <span>物理功率边界 <b>{kw(execution.physical_min_kw)} 至 {kw(execution.physical_max_kw)}</b></span>
                  <span>末期 SOC 边界 <b>{kw(execution.terminal_min_kw)} 至 {kw(execution.terminal_max_kw)}</b></span>
                  <span>业务目标偏差 <b>{kw(execution.business_target_deviation_kw)}</b></span>
                  <span>执行状态 <b>{execution.status === "DEGRADED" ? "受约束" : "正常"}</b></span>
                </div>
                <div className="strategy-point-layers">
                  <span>基准层：<b>{layerText(execution.baseline_layer)}</b></span>
                  <span>修正发起层：<b>{execution.adjustment_trigger_layer ? layerText(execution.adjustment_trigger_layer) : "未触发修正"}</b></span>
                  <span>最终限制层：<b>{execution.final_limiting_layer ? layerText(execution.final_limiting_layer) : "未触发限制"}</b></span>
                </div>
                {hasAdjustment && reasonBlock(execution.primary_reason, execution.secondary_reasons)}
              </details>
            </>
          ) : (
            <div className="strategy-point-unavailable">{executionSummary}</div>
          )}
        </section>
      </div>
    </div>
  );
};
