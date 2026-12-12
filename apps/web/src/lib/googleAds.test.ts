import { describe, expect, it } from "vitest";
import { adsChange, channelLabel, fmtAds, type AdsTotal } from "./googleAds";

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
});
