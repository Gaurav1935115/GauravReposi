import { describe, expect, it } from "vitest";
import { formatKeywords, parseKeywords, progressText, relativeTime } from "./integrations";

describe("relativeTime", () => {
  const now = new Date("2026-12-11T10:00:00Z");
  it("formats past times and null", () => {
    expect(relativeTime(null, now)).toBe("never");
    expect(relativeTime("2026-12-11T09:55:00Z", now)).toBe("5 minutes ago");
    expect(relativeTime("2026-12-11T07:00:00Z", now)).toBe("3 hours ago");
    expect(relativeTime("2026-12-09T10:00:00Z", now)).toBe("2 days ago");
  });
});

describe("parseKeywords", () => {
  it("accepts country names or codes and picks the search language", () => {
    const { keywords, errors } = parseKeywords("esim türkei | Germany | Mobile\neurope esim | us\n\njapan esim | UK | desktop | en");
    expect(errors).toEqual([]);
    expect(keywords).toEqual([
      { keyword: "esim türkei", country: "DE", device: "mobile", language: "de" },
      { keyword: "europe esim", country: "US", device: "desktop", language: "en" },
      { keyword: "japan esim", country: "GB", device: "desktop", language: "en" },
    ]);
    expect(formatKeywords(keywords.slice(0, 1))).toBe("esim türkei | DE | mobile | de");
  });

  it("skips a pasted header row", () => {
    const { keywords, errors } = parseKeywords("keyword | country | device\ntravel esim | JP | mobile");
    expect(errors).toEqual([]);
    expect(keywords).toEqual([{ keyword: "travel esim", country: "JP", device: "mobile", language: "ja" }]);
    expect(parseKeywords("keyword\ntravel esim | JP").errors).toEqual([]);
  });

  it("summarises bad lines in one message each", () => {
    const text = ["a | Narnia", "b | Narnia", "c", "d | US | tablet", "e | Atlantis", "f | x", "g | y"].join("\n");
    const { keywords, errors } = parseKeywords(text);
    expect(keywords).toEqual([]);
    expect(errors).toHaveLength(2);
    expect(errors[0]).toMatch(/^6 lines \(1, 2, 3, 5, 6, …\) need a country \(not recognised: Narnia, Atlantis, x\)/);
    expect(errors[1]).toBe("Line 4: device must be desktop or mobile.");
  });
});

describe("progressText", () => {
  const base = { kind: "manual", started_at: "2026-12-12T04:00:00Z" };
  it("counts keywords for the rank tracker", () => {
    expect(progressText({ ...base, progress_done: 12, progress_total: 56 }, "dataforseo")).toEqual({
      label: "12 of 56 keywords checked",
      percent: 21,
    });
  });
  it("counts days for Search Console", () => {
    expect(progressText({ ...base, progress_done: 96, progress_total: 486 }, "search_console")).toEqual({
      label: "96 of 486 days loaded",
      percent: 20,
    });
  });
  it("has no percentage when the connector doesn't report progress", () => {
    expect(progressText({ ...base, progress_done: null, progress_total: null }, "shopify")).toEqual({
      label: "Sync running",
      percent: null,
    });
  });
});
