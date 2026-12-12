import { describe, expect, it } from "vitest";
import { deviceLabel, fmtWeb, pageUrl, webChange } from "./website";

describe("website", () => {
  it("formats by unit and currency", () => {
    expect(fmtWeb(313045, "money", "INR")).toBe("₹3,13,045");
    expect(fmtWeb(123456.7, "money", "USD")).toBe("$123,457");
    expect(fmtWeb(12345, "count", "USD")).toBe("12,345");
    expect(fmtWeb(0.2512, "percent")).toBe("25.1%");
    expect(fmtWeb(0.0123, "percent")).toBe("1.23%");
    expect(fmtWeb(83.4, "seconds")).toBe("1m 23s");
    expect(fmtWeb(14, "seconds")).toBe("14s");
    expect(fmtWeb(null, "count")).toBe("—");
  });
  it("describes change with the API's direction", () => {
    expect(webChange({ change: 0.25, previous: 800, better: true })).toEqual({ text: "+25.0%", tone: "good" });
    expect(webChange({ change: -0.1, previous: 800, better: false }).tone).toBe("bad");
    expect(webChange({ change: null, previous: null, better: null }).text).toBe("no full earlier period");
  });
  it("links landing pages and labels devices", () => {
    expect(pageUrl("etravelsim.com/products/japan-esim")).toBe("https://etravelsim.com/products/japan-esim");
    expect(pageUrl("(not set)")).toBeNull();
    expect(deviceLabel("mobile")).toBe("Mobile");
  });
});
