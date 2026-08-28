import type {
  BenefitTrend,
  DispatchPointResponse,
  DynamicTariff,
  EnergyFlowBranch,
  ObjectiveProfile,
  TariffPeriod
} from "./api/types";

// ---------------------------------------------------------------------------
// 本文件只做展示层逻辑：文案、颜色、几何、以及把 API 数据映射为视图模型的纯函数。
// 所有数值一律来自后端 API（src/api/client.ts），这里不允许出现编造的功率/电量/收益。
// ---------------------------------------------------------------------------

export type DashboardTabId = "overview" | "energy" | "strategy";

export interface DashboardTab {
  id: DashboardTabId;
  label: string;
}

export const dashboardTabs: DashboardTab[] = [
  { id: "overview", label: "概览" },
  { id: "energy", label: "能源" },
  { id: "strategy", label: "策略" }
];

export const getDashboardTab = (value: string): DashboardTab =>
  dashboardTabs.find((tab) => tab.id === value) ?? dashboardTabs[0];

export const overviewStatisticTabs = ["日", "月", "季度"] as const;
export type OverviewStatisticMode = (typeof overviewStatisticTabs)[number];
export const realtimePowerResolutionLabel = "实时 · 15min";

// ---------------------------------------------------------------------------
// 能流场景：设备标签位置与路径几何（纯展示，坐标系 viewBox 720x430）
// ---------------------------------------------------------------------------

export type FlowDeviceId = "grid" | "load" | "pv" | "storage";
export type FlowPathId = "grid-bus" | "pv-bus" | "storage-bus" | "bus-load";

export interface FlowPath {
  id: FlowPathId;
  d: string;
}

export interface FlowAnimation {
  pathId: FlowPathId;
  path: string;
  reverse: boolean;
  durationSeconds: number;
  particleCount: number;
}

interface FlowPoint {
  x: number;
  y: number;
}

const pointAtDistance = (from: FlowPoint, to: FlowPoint, distance: number): FlowPoint => {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const length = Math.hypot(dx, dy);
  if (length === 0) return from;
  const ratio = Math.min(distance, length / 2) / length;
  return { x: from.x + dx * ratio, y: from.y + dy * ratio };
};

const fmt = (value: number): string => Number(value.toFixed(1)).toString();

export const roundedPolylinePath = (points: FlowPoint[], radius = 18): string => {
  if (points.length < 2) return "";
  const parts = [`M${fmt(points[0].x)} ${fmt(points[0].y)}`];
  for (let index = 1; index < points.length - 1; index += 1) {
    const previous = points[index - 1];
    const current = points[index];
    const next = points[index + 1];
    const beforeCorner = pointAtDistance(current, previous, radius);
    const afterCorner = pointAtDistance(current, next, radius);
    parts.push(`L${fmt(beforeCorner.x)} ${fmt(beforeCorner.y)}`);
    parts.push(`Q${fmt(current.x)} ${fmt(current.y)} ${fmt(afterCorner.x)} ${fmt(afterCorner.y)}`);
  }
  const last = points[points.length - 1];
  parts.push(`L${fmt(last.x)} ${fmt(last.y)}`);
  return parts.join(" ");
};

/** 端点已对齐设备图：电塔基座右角 / 光伏板基座右角 / 储能柜右缘 / 厂房底座底边 */
export const flowPaths: FlowPath[] = [
  { id: "grid-bus", d: roundedPolylinePath([{ x: 254, y: 162 }, { x: 650, y: 300 }, { x: 500, y: 383 }, { x: 435, y: 355 }]) },
  { id: "pv-bus", d: "M155 256 L318 185" },
  { id: "bus-load", d: "M415 190 L383 207" }
];

const flowMotionPathByBranch = {
  grid_to_bus: { pathId: "grid-bus", path: "M254 162 L383 207", fromNode: "grid", toNode: "bus" },
  pv_to_bus: { pathId: "pv-bus", path: "M155 256 L318 185", fromNode: "pv", toNode: "bus" },
  storage_to_bus: {
    pathId: "storage-bus",
    path: roundedPolylinePath([{ x: 435, y: 355 }, { x: 500, y: 383 }, { x: 650, y: 300 }, { x: 383, y: 207 }]),
    fromNode: "storage",
    toNode: "bus"
  },
  bus_to_load: { pathId: "bus-load", path: "M383 207 L415 190", fromNode: "bus", toNode: "load" }
} as const;

/** API 支路 id → 场景路径 id */
export const branchToPathId: Record<string, FlowPathId> = {
  grid_to_bus: "grid-bus",
  pv_to_bus: "pv-bus",
  storage_to_bus: "storage-bus",
  bus_to_load: "bus-load"
};

export const flowDeviceLabels: Array<{ id: FlowDeviceId; label: string }> = [
  { id: "grid", label: "电网" },
  { id: "load", label: "负载" },
  { id: "pv", label: "光伏" },
  { id: "storage", label: "储能" }
];

/** 支路功率是否足以显示流动动画 */
export const isBranchActive = (powerKw: number): boolean => Math.abs(powerKw) > 1e-6;

/** Maps API branch state to visual-only motion; it never participates in energy calculations. */
export const flowAnimationForBranch = (branch: EnergyFlowBranch): FlowAnimation | null => {
  if (!isBranchActive(branch.power_kw)) return null;
  const motionPath = flowMotionPathByBranch[branch.id as keyof typeof flowMotionPathByBranch];
  if (!motionPath) return null;

  const isForward = branch.from_node === motionPath.fromNode && branch.to_node === motionPath.toNode;
  const intensity = Math.min(Math.abs(branch.power_kw) / 1200, 1);
  return {
    pathId: motionPath.pathId,
    path: motionPath.path,
    reverse: !isForward,
    durationSeconds: Number((3.5 - intensity * 1.7).toFixed(2)),
    particleCount: 1 + Math.round(intensity * 2)
  };
};

/** 储能支路的带符号展示值：放电为正、充电为负（平台符号约定） */
export const storageSignedPower = (branch: EnergyFlowBranch | undefined): number => {
  if (!branch) return 0;
  return branch.direction === "CHARGE" ? -branch.power_kw : branch.power_kw;
};

// ---------------------------------------------------------------------------
// 文案字典（枚举 → 中文）
// ---------------------------------------------------------------------------

export const profileLabels: Record<string, string> = {
  ECONOMIC_OPTIMAL: "经济最优",
  DEMAND_CAPACITY_CONTROL: "需量与容量控制",
  DEMAND_RESPONSE: "需求响应",
  COMPREHENSIVE_VALUE: "综合价值",
  STAGE_1_ARBITRAGE: "峰谷套利"
};

export const profileLabel = (profile: ObjectiveProfile | string): string =>
  profileLabels[profile] ?? profile;

/** 原因码字典，与 docs/03 §4 保持一致 */
export const reasonCodeLabels: Record<string, string> = {
  LOW_PRICE_CHARGE: "低价时段充电",
  HIGH_PRICE_DISCHARGE: "高价时段放电",
  PV_SURPLUS_ABSORB: "吸收光伏富余",
  EXPORT_LIMIT: "受上网限值约束",
  CAPACITY_LIMIT: "受容量/功率约束",
  DEMAND_CAPACITY_CONTROL: "需量与容量控制",
  DEMAND_RESPONSE: "需求响应执行",
  PV_CURTAILMENT: "弃光",
  SOC_BOUND: "受 SOC 上下限约束",
  TERMINAL_SOC: "满足期末 SOC 约束",
  FAULT_DERATE: "设备故障或降容",
  NO_ACTION_LOW_SPREAD: "价差不足，不动作",
  ECONOMIC_OPERATION: "经济运行"
};

export const reasonCodeLabel = (code: string): string => reasonCodeLabels[code] ?? code;

export const tariffLabelMeta: Record<string, { label: string; color: string }> = {
  VALLEY: { label: "谷", color: "#20d16f" },
  FLAT: { label: "平", color: "#4a83ff" },
  PEAK: { label: "峰", color: "#f0b429" },
  SHARP: { label: "尖峰", color: "#e0654f" }
};

// ---------------------------------------------------------------------------
// 格式化
// ---------------------------------------------------------------------------

export const formatKw = (value: number): string =>
  `${value.toLocaleString("zh-CN", { maximumFractionDigits: 2 })} kW`;

export const formatKwh = (value: number): string =>
  `${value.toLocaleString("zh-CN", { maximumFractionDigits: 2 })} kWh`;

export const formatYuan = (value: number): string =>
  `¥${value.toLocaleString("zh-CN", { maximumFractionDigits: 2 })}`;

export const formatPercent = (value: number): string =>
  `${value.toLocaleString("zh-CN", { maximumFractionDigits: 1 })}%`;

export const integerTooltipValue = (value: unknown): string => {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return Math.round(value).toLocaleString("zh-CN");
};

/** ISO 时间戳 → "HH:MM" */
export const timeLabelOf = (iso: string): string => {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23"
  }).formatToParts(new Date(iso));
  const hour = parts.find((part) => part.type === "hour")?.value ?? iso.slice(11, 13);
  const minute = parts.find((part) => part.type === "minute")?.value ?? iso.slice(14, 16);
  return `${hour}:${minute}`;
};

/** 策略页固定演示网格的时间戳已经带有正确的本地偏移，按其墙上时间显示。 */
/** 策略页时间统一按德国本地时区显示，兼容夏令时切换。 */
export const strategyTimeLabelOf = (iso: string): string => timeLabelOf(iso);

/** ISO 时间戳 → "MM-DD HH:MM" */
export const shortTimeOf = (iso: string): string => {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23"
  }).formatToParts(new Date(iso));
  const month = parts.find((part) => part.type === "month")?.value ?? iso.slice(5, 7);
  const day = parts.find((part) => part.type === "day")?.value ?? iso.slice(8, 10);
  return `${month}-${day} ${timeLabelOf(iso)}`;
};

// ---------------------------------------------------------------------------
// 视图模型映射（纯函数，输入全部为 API 数据）
// ---------------------------------------------------------------------------

const DAY_SLOTS = 96;
const SLOT_MINUTES = 15;

const timeToMinutes = (hhmmss: string): number => {
  const [h, m] = hhmmss.split(":").map(Number);
  return h * 60 + m;
};

/** 分时电价时段 → 全天 96 点电价序列（时段可能跨零点，如谷段 23:00—07:00） */
export const tariffToPriceSeries = (periods: TariffPeriod[]): number[] =>
  Array.from({ length: DAY_SLOTS }, (_, slot) => {
    const minute = slot * SLOT_MINUTES;
    const period = periods.find((p) => {
      const start = timeToMinutes(p.start_time);
      const end = timeToMinutes(p.end_time);
      return start < end
        ? minute >= start && minute < end
        : minute >= start || minute < end;
    });
    return period ? period.price_yuan_per_kwh : 0;
  });

export interface PriceAreaPoint {
  time: string;
  price: number;
}

export const tariffToAreaSeries = (periods: TariffPeriod[]): PriceAreaPoint[] =>
  tariffToPriceSeries(periods).map((price, index) => ({
    time: `${String(Math.floor(index / 4)).padStart(2, "0")}:${String((index % 4) * 15).padStart(2, "0")}`,
    price
  }));

export const dynamicTariffToAreaSeries = (tariff: DynamicTariff): PriceAreaPoint[] =>
  tariff.points.map((point) => ({
    time: timeLabelOf(point.ts),
    price: point.price_yuan_per_kwh
  }));

export interface StatisticPoint {
  label: string;
  value: number;
}

const benefitPeriodLabel = (periodStart: string, mode: OverviewStatisticMode): string => {
  const year = periodStart.slice(0, 4);
  const month = periodStart.slice(5, 7);
  if (mode === "日") return periodStart.slice(5, 10);
  if (mode === "月") return `${year}-${month}`;
  const quarter = Math.floor((Number(month) - 1) / 3) + 1;
  return `${year} Q${quarter}`;
};

export const aggregateBenefitTrend = (
  items: BenefitTrend["items"],
  mode: OverviewStatisticMode
): StatisticPoint[] => {
  if (mode === "日") {
    return items.map((item) => ({
      label: benefitPeriodLabel(item.period_start, mode),
      value: +item.net_benefit_yuan.toFixed(2)
    }));
  }

  const groups = new Map<string, number>();
  for (const item of items) {
    const label = benefitPeriodLabel(item.period_start, mode);
    groups.set(label, (groups.get(label) ?? 0) + item.net_benefit_yuan);
  }

  return Array.from(groups, ([label, value]) => ({ label, value: +value.toFixed(2) }));
};

export interface TouSegmentView {
  label: string;
  color: string;
  hours: number;
  price: number;
}

/** 分时电价时段 → 分段色带视图（跨零点时段拆成两段，按一天时间顺序排列） */
export const tariffToSegments = (periods: TariffPeriod[]): TouSegmentView[] => {
  const ranges: Array<{ start: number; end: number; period: TariffPeriod }> = [];
  for (const period of periods) {
    const start = timeToMinutes(period.start_time);
    const end = timeToMinutes(period.end_time);
    if (start < end) {
      ranges.push({ start, end, period });
    } else {
      ranges.push({ start: 0, end, period });
      ranges.push({ start, end: 24 * 60, period });
    }
  }
  return ranges
    .sort((a, b) => a.start - b.start)
    .map(({ start, end, period }) => ({
      label: tariffLabelMeta[period.label]?.label ?? period.label,
      color: tariffLabelMeta[period.label]?.color ?? "#8b9099",
      hours: (end - start) / 60,
      price: period.price_yuan_per_kwh
    }));
};

export interface PlanWindow {
  from: string;
  to: string;
  action: "充电" | "放电";
}

/** 计划点列 → 连续充/放电时间窗（仅做分组展示，不改动任何数值） */
export const planToWindows = (points: DispatchPointResponse[]): PlanWindow[] => {
  const windows: PlanWindow[] = [];
  let current: PlanWindow | null = null;
  for (const point of points) {
    const action: PlanWindow["action"] | null = point.charge_kw > 1 ? "充电" : point.discharge_kw > 1 ? "放电" : null;
    if (action === null) {
      if (current !== null) {
        windows.push(current);
        current = null;
      }
      continue;
    }
    if (current !== null && current.action === action) {
      current.to = strategyTimeLabelOf(point.time);
    } else {
      if (current !== null) windows.push(current);
      current = { from: strategyTimeLabelOf(point.time), to: strategyTimeLabelOf(point.time), action };
    }
  }
  if (current !== null) windows.push(current);
  return windows;
};

/** 时间窗内最后一个点的时刻 +15 分钟作为窗口结束时刻展示 */
export const windowText = (window: PlanWindow): string => `${window.from}~${window.to}`;

/** 横轴刻度：00 / 04 / … / 24 */
export const dayAxisTick = (index: number, pointCount = DAY_SLOTS): string =>
  index === pointCount - 1 ? "24" : index % 16 === 0 ? String(index / 4).padStart(2, "0") : "";

// ---------------------------------------------------------------------------
// 图表配色（全站统一）
// ---------------------------------------------------------------------------

export const chartColors = {
  load: "#64fff2",
  pv: "#a56be8",
  grid: "#4a83ff",
  storage: "#20d16f",
  price: "#f0b429",
  revenue: "#a56be8"
};
