import { describe, expect, it } from "vitest";
import { NAV, PERIODS } from "./navigation";

describe("navigation", () => {
  it("has the 18 PRD sections plus Website Analytics, with unique routes", () => {
    expect(NAV).toHaveLength(19);
    expect(new Set(NAV.map((n) => n.href)).size).toBe(19);
  });
  it("offers every required comparison period", () => {
    expect(PERIODS.map((p) => p.key)).toEqual([
      "today", "last_7", "last_30", "mtd", "prev_month", "qtd", "ytd", "sply", "custom",
    ]);
  });
});
