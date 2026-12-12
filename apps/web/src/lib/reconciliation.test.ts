import { describe, expect, it } from "vitest";
import { SERIES, trackedTone } from "./reconciliation";

describe("reconciliation", () => {
  it("rates tracking coverage", () => {
    expect(trackedTone(0.97)).toBe("good");
    expect(trackedTone(0.7)).toBe("neutral");
    expect(trackedTone(0)).toBe("bad");
    expect(trackedTone(null)).toBe("neutral");
  });
  it("keeps one fixed colour per source across measures", () => {
    expect(SERIES.orders.map((s) => s.color)).toEqual(SERIES.revenue.map((s) => s.color));
    expect(new Set(SERIES.orders.map((s) => s.color)).size).toBe(3);
  });
});
