import { describe, expect, it } from "vitest";

import { actionSegments, profileLabel, storageState } from "./viewModel";

describe("dashboard view model", () => {
  it("uses the domain storage power sign convention", () => {
    expect(storageState(-12)).toBe("充电");
    expect(storageState(8)).toBe("放电");
    expect(storageState(0)).toBe("待机");
  });

  it("maps all four selectable profiles", () => {
    expect(profileLabel("ECONOMIC_OPTIMAL")).toBe("经济最优");
    expect(profileLabel("DEMAND_CAPACITY_CONTROL")).toBe("需量与容量控制");
    expect(profileLabel("DEMAND_RESPONSE")).toBe("需求响应");
    expect(profileLabel("COMPREHENSIVE_VALUE")).toBe("综合价值");
  });

  it("groups adjacent dispatch actions without changing plan values", () => {
    const segments = actionSegments([
      { time: "2026-08-12T00:00:00+08:00", storage_power_kw: -20 },
      { time: "2026-08-12T00:15:00+08:00", storage_power_kw: -10 },
      { time: "2026-08-12T00:30:00+08:00", storage_power_kw: 0 },
      { time: "2026-08-12T00:45:00+08:00", storage_power_kw: 16 },
    ]);

    expect(segments.map((item) => item.action)).toEqual(["充电", "待机", "放电"]);
    expect(segments[0]).toMatchObject({ startIndex: 0, endIndex: 2 });
  });
});
