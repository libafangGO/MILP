import { describe, expect, it } from "vitest";
import type { EnergyDaySnapshot } from "./api/types";
import { makePvShareOption, pvShareLeader } from "./pages/EnergyPage";

const snapshot = {
  energy: { pv_generation_kwh: 100 },
  pv_allocation: {
    direct_load_kwh: 50,
    storage_charge_kwh: 25,
    grid_export_kwh: 20,
    curtailed_kwh: 5
  }
} as unknown as EnergyDaySnapshot;

describe("energy page PV destination chart", () => {
  it("shows the largest PV destination and its share in the ring center", () => {
    expect(pvShareLeader(snapshot)).toEqual({ label: "直接供负荷", percent: 50 });
  });

  it("keeps the doughnut segments free of individual labels", () => {
    const label = (makePvShareOption(snapshot).series[0] as { label: { show: boolean } }).label;

    expect(label.show).toBe(false);
  });
});
