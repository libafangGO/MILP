import { describe, expect, it } from "vitest";

import { readPageFromHash } from "./routes";

describe("readPageFromHash", () => {
  it.each([
    ["#/overview", "overview"],
    ["#/coordination", "coordination"],
    ["#/strategy", "strategy"],
  ])("maps %s to %s", (hash, expected) => {
    expect(readPageFromHash(hash)).toBe(expected);
  });

  it("falls back to overview for unknown routes", () => {
    expect(readPageFromHash("#/legacy-dispatch")).toBe("overview");
  });
});
