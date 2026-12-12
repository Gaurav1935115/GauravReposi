import { describe, expect, it } from "vitest";
import { formatKeywords, parseKeywords, relativeTime } from "./integrations";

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
  it("parses lines, defaults device and reports bad lines", () => {
    const { keywords, errors } = parseKeywords("europe esim | us\njapan esim | IN | Mobile\n\nusa esim\nx | US | tablet");
    expect(keywords).toEqual([
      { keyword: "europe esim", country: "US", device: "desktop" },
      { keyword: "japan esim", country: "IN", device: "mobile" },
    ]);
    expect(errors).toEqual([
      'Line 4: add a two-letter country, e.g. "usa esim | US"',
      "Line 5: device must be desktop or mobile",
    ]);
    expect(formatKeywords(keywords)).toBe("europe esim | US | desktop\njapan esim | IN | mobile");
  });
});
