import { describe, expect, it } from "vitest";
import { cellScore, cellView, formatCompetitors, ordinal, parseCompetitors, parsePrompts, pct, pointsChange, vsSite, type Cell } from "./aiVisibility";

describe("aiVisibility helpers", () => {
  it("formats share change in points", () => {
    expect(pointsChange(0.012, 0.006)).toBe("+0.6 pts");
    expect(pointsChange(0.004, 0.006)).toBe("-0.2 pts");
    expect(pointsChange(0.01, null)).toBeNull();
  });
  it("compares conversion with the site", () => {
    expect(vsSite(0.12, 0.05)).toBe("2.4× the site average");
    expect(vsSite(0.1, 0)).toBeNull();
    expect(vsSite(undefined, 0.05)).toBeNull();
  });
});

const cell = (o: Partial<Cell>): Cell => ({ answer_id: "a", checked_at: "2026-12-12T00:00:00Z", mentioned: false, position: null, cited: false, brands_in_order: [], error: null, ...o });

describe("AI answers helpers", () => {
  it("describes a cell", () => {
    expect(cellView(undefined).text).toBe("–");
    expect(cellView(cell({ mentioned: true, position: 2, cited: true, brands_in_order: ["Airalo", "ETravelSim"] }))).toMatchObject({ text: "#2 · cited", tone: "good" });
    expect(cellView(cell({ mentioned: true, position: 2 })).title).toContain("2nd");
    expect(cellView(cell({ cited: true })).text).toBe("Cited only");
    expect(cellView(cell({ brands_in_order: ["Airalo"] }))).toMatchObject({ text: "Not named", tone: "bad" });
    expect(cellView(cell({ error: "timeout" }))).toMatchObject({ text: "Error", title: "timeout" });
  });
  it("orders cells best first", () => {
    const xs = [cell({}), cell({ mentioned: true, position: 3 }), cell({ cited: true }), cell({ mentioned: true, position: 1 }), undefined];
    expect(xs.map(cellScore).sort((a, b) => b - a)).toEqual([99, 97, 0, -1, -2]);
  });
  it("formats", () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd"]);
    expect(pct(0.456)).toBe("46%");
    expect(pct(null)).toBe("–");
  });
  it("parses competitors and prompts", () => {
    const { competitors, errors } = parseCompetitors("Airalo | Airalo eSIM | https://www.airalo.com/\nHolafly\n | x | y.com\nBad | | not a domain");
    expect(competitors).toEqual([
      { name: "Airalo", terms: ["Airalo eSIM"], domain: "airalo.com" },
      { name: "Holafly", terms: [], domain: "" },
    ]);
    expect(errors).toHaveLength(2);
    expect(formatCompetitors(competitors)).toBe("Airalo | Airalo eSIM | airalo.com\nHolafly |  | ");
    expect(parsePrompts("best  eSIM for Japan\n\nBest eSIM for japan\nhi\ncheap esim usa")).toEqual(["best eSIM for Japan", "cheap esim usa"]);
  });
});
