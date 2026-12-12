import { describe, expect, it } from "vitest";
import { pointsChange, vsSite } from "./aiVisibility";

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
