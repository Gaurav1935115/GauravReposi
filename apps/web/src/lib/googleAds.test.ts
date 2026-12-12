import { describe, expect, it } from "vitest";
import { adsChange, channelLabel, chartLines, fmtAds, matches, type AdsTotal } from "./googleAds";

const t = (over: Partial<AdsTotal>): AdsTotal => ({
  key: "cpa", label: "CPA", unit: "money", current: 100, previous: 120, change: -0.1667, better: true, ...over,
});

describe("googleAds", () => {
  it("formats money, ratios and unknowns", () => {
    expect(fmtAds(611544.17, "money", "INR")).toBe("₹6,11,544");
    expect(fmtAds(12.345, "money", "USD")).toBe("$12.35");
    expect(fmtAds(1.9183, "ratio")).toBe("1.92×");
    expect(fmtAds(null, "money", "INR")).toBe("—");
  });
  it("colours change by the API's better flag", () => {
    expect(adsChange(t({}))).toEqual({ text: "-16.7%", tone: "good" });
    expect(adsChange(t({ key: "cost", better: null, change: 0.2 })).tone).toBe("neutral");
    expect(adsChange(t({ previous: null, change: null })).text).toBe("no full earlier period");
  });
  it("labels channels", () => {
    expect(channelLabel("PERFORMANCE_MAX")).toBe("Performance Max");
    expect(channelLabel("LOCAL_SERVICES")).toBe("Local services");
  });
  it("matches search across fields", () => {
    expect(matches(" Dubai ", "eSIM_DUBAI", null)).toBe(true);
    expect(matches("", null)).toBe(true);
    expect(matches("japan", "esim", "Brand")).toBe(false);
  });
  it("draws current and previous on one scale with gaps", () => {
    const { current, previous, max } = chartLines([10, null, 20], [40, 30, null], 100, 50);
    expect(max).toBe(40);
    expect(current.map((s) => s.length)).toEqual([1, 1]);
    expect(previous[0].map((p) => p.y)).toEqual([0, 12.5]);
  });

  it("draws search position with the best (lowest) position at the top", () => {
    const { current, previous, min, max } = chartLines([2, 6], [4, null], 100, 40, true);
    expect([min, max]).toEqual([2, 6]);
    expect(current[0].map((p) => p.y)).toEqual([0, 40]);
    expect(previous[0][0].y).toBe(20);
  });
});
