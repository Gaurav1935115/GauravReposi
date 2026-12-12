import { describe, expect, it } from "vitest";
import { changeText, chartPoints, countryName, fmt, shortUrl, signed, type Day, type Total } from "./searchConsole";

const t = (over: Partial<Total>): Total => ({ key: "clicks", label: "Clicks", unit: "count", current: 10, previous: 5, change: 1, better: true, ...over });
const d = (date: string, clicks: number | null, position: number | null = null): Day => ({ date, clicks, impressions: null, ctr: null, position });

describe("formatting", () => {
  it("formats by unit and leaves unknowns as a dash", () => {
    expect(fmt(14993, "count")).toBe("14,993");
    expect(fmt(0.0077, "percent")).toBe("0.77%");
    expect(fmt(8.46, "position")).toBe("8.5");
    expect(fmt(null, "count")).toBe("—");
  });
  it("describes changes, with positions gained as good", () => {
    expect(changeText(t({ change: 0.25 }))).toEqual({ text: "+25.0%", tone: "good" });
    expect(changeText(t({ change: -0.1 }))).toEqual({ text: "-10.0%", tone: "bad" });
    expect(changeText(t({ unit: "position", change: 1.24 }))).toEqual({ text: "up 1.2 positions", tone: "good" });
    expect(changeText(t({ unit: "position", change: -2 }))).toEqual({ text: "down 2.0 positions", tone: "bad" });
    expect(changeText(t({ change: null, previous: null }))).toEqual({ text: "no earlier data", tone: "neutral" });
  });
  it("signs numbers and shortens URLs and countries", () => {
    expect(signed(34)).toBe("+34");
    expect(signed(-3)).toBe("−3");
    expect(signed(null)).toBe("—");
    expect(shortUrl("https://www.etravelsim.com/products/usa-esim")).toBe("etravelsim.com/products/usa-esim");
    expect(countryName("ind")).toBe("IND");
    expect(countryName("zzz")).toBe("Unknown");
  });
});

describe("chartPoints", () => {
  it("scales counts from zero and breaks the line at days without data", () => {
    const { segments, max } = chartPoints([d("a", 10), d("b", null), d("c", 20), d("d", 0)], "clicks", 30, 100);
    expect(max).toBe(20);
    expect(segments.map((s) => s.map((p) => [p.x, p.y]))).toEqual([[[0, 50]], [[20, 0], [30, 100]]]);
  });
  it("draws position with the best (lowest) at the top", () => {
    const { segments } = chartPoints([d("a", null, 2), d("b", null, 6)], "position", 10, 100);
    expect(segments[0].map((p) => p.y)).toEqual([0, 100]);
  });
  it("has nothing to draw without data", () => {
    expect(chartPoints([d("a", null)], "clicks", 10, 10).segments).toEqual([]);
  });
});
