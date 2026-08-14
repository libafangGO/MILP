import type { ObjectiveProfile } from "@/api/types";

export type StorageAction = "充电" | "放电" | "待机";

const PROFILE_LABELS: Record<ObjectiveProfile, string> = {
  STAGE_1_ARBITRAGE: "经济最优",
  ECONOMIC_OPTIMAL: "经济最优",
  DEMAND_CAPACITY_CONTROL: "需量与容量控制",
  DEMAND_RESPONSE: "需求响应",
  COMPREHENSIVE_VALUE: "综合价值",
};

export function profileLabel(profile: ObjectiveProfile): string {
  return PROFILE_LABELS[profile];
}

export function storageState(powerKw: number): StorageAction {
  if (powerKw < -0.01) return "充电";
  if (powerKw > 0.01) return "放电";
  return "待机";
}

export function formatPower(value: number): string {
  return `${value.toFixed(1)} kW`;
}

export function formatEnergy(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(2)} MWh` : `${value.toFixed(1)} kWh`;
}

export function formatMoney(value: number | null): string {
  return value == null ? "--" : `¥${value.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}`;
}

export interface ActionPoint {
  time: string;
  storage_power_kw: number;
}

export interface ActionSegment {
  action: StorageAction;
  startIndex: number;
  endIndex: number;
}

export function actionSegments(points: ActionPoint[]): ActionSegment[] {
  return points.reduce<ActionSegment[]>((segments, point, index) => {
    const action = storageState(point.storage_power_kw);
    const previous = segments.at(-1);
    if (previous?.action === action) {
      previous.endIndex = index + 1;
    } else {
      segments.push({ action, startIndex: index, endIndex: index + 1 });
    }
    return segments;
  }, []);
}

export function timeLabel(value: string): string {
  return value.slice(11, 16);
}
