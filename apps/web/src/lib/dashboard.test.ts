import { describe, expect, it } from "vitest";
import { apiPeriod, formatChange, formatValue } from "./dashboard";

describe("dashboard formatting", () => {
  it("shows a dash for missing values, never zero", () => {
    expect(formatValue(null, "currency", "USD")).toBe("—");
    expect(formatValue(null, "count", "INR")).toBe("—");
  });
  it("formats money in the brand currency", () => {
    expect(formatValue("12253.4", "currency", "USD")).toBe("$12,253");
    expect(formatValue("810010.94", "currency", "INR")).toBe("₹8,10,011");
    expect(formatValue("42.5", "currency", "USD")).toBe("$42.50");
  });
  it("formats ratios and percentages", () => {
    expect(formatValue("3.1579", "ratio", "USD")).toBe("3.16×");
    expect(formatValue("0.0527", "percent", "USD")).toBe("5.27%");
  });
  it("describes change", () => {
    expect(formatChange("0.125")).toEqual({ text: "+12.5%", direction: "up", good: true });
    expect(formatChange("-0.2")).toEqual({ text: "-20.0%", direction: "down", good: false });
    // Search position: a lower number is better.
    expect(formatChange("-0.1", false).good).toBe(true);
    expect(formatValue("7.456", "position", "USD")).toBe("7.5");
    expect(formatChange(null).direction).toBe("none");
  });
  it("falls back to a supported period", () => {
    expect(apiPeriod("mtd")).toBe("mtd");
    expect(apiPeriod("ytd")).toBe("last_7");
  });
});
