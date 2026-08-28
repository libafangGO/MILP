import { afterEach, describe, expect, it, vi } from "vitest";
import { createOptimizationRun, loadEnergyStatistics, loadStrategyDayView, loadStrategyPointExplanation } from "./client";

describe("API client errors", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("exposes FastAPI validation details instead of hiding them behind status 422", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        json: async () => ({
          detail: [{ msg: "Value error, 需求响应必须提供 dr_baseline_source" }]
        })
      })
    );

    await expect(
      createOptimizationRun({} as never)
    ).rejects.toThrow("需求响应必须提供 dr_baseline_source");
  });

  it("keeps the day view and point explanation on the selected plan", async () => {
    const payload = { data: {}, error: null, request_id: "req-1" };
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => payload
    });
    vi.stubGlobal("fetch", fetchMock);

    await loadStrategyDayView("park_demo_001", "2026-08-20", "plan-1");
    await loadStrategyPointExplanation("park_demo_001", "2026-08-20", "06:15", "plan-1");

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/v1/parks/park_demo_001/strategy-day-view?day=2026-08-20&plan_id=plan-1"
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/v1/parks/park_demo_001/strategy-point-explanation?day=2026-08-20&slot=06%3A15&plan_id=plan-1"
    );
  });

  it("encodes the energy statistics period and anchor", async () => {
    const payload = { data: {}, error: null, request_id: "req-2" };
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => payload
    });
    vi.stubGlobal("fetch", fetchMock);

    await loadEnergyStatistics("park_demo_001", "month", "2026-08-21");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/parks/park_demo_001/energy-statistics?period=month&anchor=2026-08-21"
    );
  });
});
