import type { DispatchPlanDetail, DispatchPoint } from "../api/client";

export type Tone = "ok" | "warn" | "muted";

export interface LabeledTone {
  label: string;
  tone: Tone;
}

export interface ActionDescription {
  label: "充电" | "放电" | "待机";
  tone: Tone;
}

export interface CompletenessResult {
  ok: boolean;
  message: string;
}

export function describePlanStatus(status: string): LabeledTone {
  const statuses: Record<string, LabeledTone> = {
    DRAFT: { label: "草稿", tone: "warn" },
    VALIDATED: { label: "已校验", tone: "ok" },
    PUBLISHED_SIMULATION: { label: "已发布至仿真", tone: "ok" },
    ACTIVE: { label: "仿真执行中", tone: "ok" },
    COMPLETED: { label: "已完成", tone: "muted" },
    SUPERSEDED: { label: "已被新版本替代", tone: "muted" },
    FAILED: { label: "失败", tone: "warn" },
  };
  return statuses[status] ?? { label: status, tone: "muted" };
}

export function canPublishPlan(status: string): boolean {
  return status === "DRAFT" || status === "VALIDATED";
}

export function describeAction(point: DispatchPoint): ActionDescription {
  if (point.storage_power_kw > 0) return { label: "放电", tone: "ok" };
  if (point.storage_power_kw < 0) return { label: "充电", tone: "warn" };
  return { label: "待机", tone: "muted" };
}

export function selectCurrentPoint(plan: DispatchPlanDetail, now: string): DispatchPoint {
  const point = plan.points.find((item) => item.time >= now);
  return point ?? plan.points[plan.points.length - 1];
}

export function checkPlanCompleteness(plan: DispatchPlanDetail): CompletenessResult {
  if (plan.points.length !== 96) {
    return {
      ok: false,
      message: `计划点数为 ${plan.points.length}，不是阶段一要求的 96 点`,
    };
  }

  const first = plan.points[0];
  for (let index = 0; index < plan.points.length; index += 1) {
    const expected = addQuarterHours(first.time, index);
    if (plan.points[index].time !== expected) {
      return {
        ok: false,
        message: `计划时标不连续：第 ${index + 1} 点不是 ${expected}`,
      };
    }
  }

  return { ok: true, message: "96 点完整连续" };
}

function addQuarterHours(iso: string, quarters: number): string {
  const match = iso.match(
    /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2}):(\d{2})([+-]\d{2}:\d{2})$/,
  );
  if (!match) return iso;

  const [, date, hourText, minuteText, second, offset] = match;
  const totalMinutes = Number(hourText) * 60 + Number(minuteText) + quarters * 15;
  const hour = Math.floor(totalMinutes / 60)
    .toString()
    .padStart(2, "0");
  const minute = (totalMinutes % 60).toString().padStart(2, "0");
  return `${date}T${hour}:${minute}:${second}${offset}`;
}
