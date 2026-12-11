import { describe, expect, it } from "vitest";
import { relativeTime } from "./integrations";

describe("relativeTime", () => {
  const now = new Date("2026-12-11T10:00:00Z");
  it("formats past times and null", () => {
    expect(relativeTime(null, now)).toBe("never");
    expect(relativeTime("2026-12-11T09:55:00Z", now)).toBe("5 minutes ago");
    expect(relativeTime("2026-12-11T07:00:00Z", now)).toBe("3 hours ago");
    expect(relativeTime("2026-12-09T10:00:00Z", now)).toBe("2 days ago");
  });
});
