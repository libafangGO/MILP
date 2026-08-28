import { describe, expect, it } from "vitest";
import { reduceSelection, selectableIntervalIndex, type SelectionState } from "./strategyPointSelection";

describe("strategy point selection", () => {
  it("rejects the 24:00 terminal SOC point", () => {
    expect(selectableIntervalIndex(96)).toBeNull();
    expect(selectableIntervalIndex(95)).toBe(95);
  });

  it("keeps manual selection during automatic clock refresh", () => {
    const state: SelectionState = {
      mode: "MANUAL",
      intervalIndex: 25,
      contextKey: "plan-a|2026-08-20"
    };

    expect(reduceSelection(state, { type: "CLOCK_REFRESH", suggestedIndex: 26 })).toEqual(state);
  });

  it("resets selection when the plan context changes", () => {
    const state: SelectionState = {
      mode: "MANUAL",
      intervalIndex: 25,
      contextKey: "plan-a|2026-08-20"
    };

    expect(
      reduceSelection(state, {
        type: "CONTEXT_CHANGED",
        contextKey: "plan-b|2026-08-20",
        initialIndex: 0
      })
    ).toEqual({ mode: "AUTO", intervalIndex: 0, contextKey: "plan-b|2026-08-20" });
  });
});
