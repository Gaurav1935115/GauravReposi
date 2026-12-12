import { describe, expect, it } from "vitest";
import { delta, formatCompetitors, linkKind, n, parseCompetitors } from "./backlinks";

describe("backlinks helpers", () => {
  it("formats numbers and changes", () => {
    expect(n(7437)).toBe("7,437");
    expect(n(null)).toBe("–");
    expect(delta(561, 549)).toEqual({ text: "+12", tone: "good" });
    expect(delta(540, 561)?.tone).toBe("bad");
    expect(delta(5, 5)?.text).toBe("no change");
    expect(delta(5, null)).toBeNull();
  });
  it("describes link kinds", () => {
    expect(linkKind(6104, 2630, 3100)).toBe("Mostly sponsored");
    expect(linkKind(10, 6, 0)).toBe("Mostly nofollow");
    expect(linkKind(10, 1, 0)).toBe("Followed");
    expect(linkKind(0, 0, 0)).toBe("–");
  });
  it("parses competitors", () => {
    const r = parseCompetitors("Airalo | https://www.airalo.com/en\n\nBad line\nHolafly|holafly.com");
    expect(r.competitors).toEqual([{ name: "Airalo", domain: "airalo.com" }, { name: "Holafly", domain: "holafly.com" }]);
    expect(r.errors).toHaveLength(1);
    expect(formatCompetitors(r.competitors)).toBe("Airalo | airalo.com\nHolafly | holafly.com");
    expect(parseCompetitors(Array.from({ length: 9 }, (_, i) => `C${i} | c${i}.com`).join("\n")).errors).toContain("At most 8 competitors.");
  });
});
