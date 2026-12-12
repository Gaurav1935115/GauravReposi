import { describe, expect, it } from "vitest";
import { viewOf } from "./useApi";

describe("viewOf", () => {
  it("is loading before the first answer", () => {
    expect(viewOf(null, undefined, "/a")).toEqual({ data: undefined, error: null, loading: true });
  });
  it("keeps the previous data on screen while a new period loads", () => {
    expect(viewOf({ path: "/a?days=7", data: 1 }, 1, "/a?days=28")).toEqual({ data: 1, error: null, loading: true });
  });
  it("shows the answer for the current path", () => {
    expect(viewOf({ path: "/a", data: 2 }, 2, "/a")).toEqual({ data: 2, error: null, loading: false });
  });
  it("shows an error only for its own path", () => {
    // Old figures belong to another period, so they are not shown beside the error.
    expect(viewOf({ path: "/a", error: "boom" }, 1, "/a")).toEqual({ data: undefined, error: "boom", loading: false });
    expect(viewOf({ path: "/a", error: "boom" }, 1, "/b").error).toBeNull();
  });
  it("is idle when there is nothing to load", () => {
    expect(viewOf(null, undefined, null).loading).toBe(false);
  });
});
