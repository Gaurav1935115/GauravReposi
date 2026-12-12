import { describe, expect, it } from "vitest";
import { nextSort, sortRows } from "./sort";

const rows = [
  { k: "b", n: 2 as number | null },
  { k: "a", n: null },
  { k: "C", n: 10 },
  { k: "a10", n: 1 },
  { k: "a2", n: 2 },
];

describe("sortRows", () => {
  it("sorts numbers both ways with unknowns last and ties stable", () => {
    expect(sortRows(rows, (r) => r.n, "desc").map((r) => r.k)).toEqual(["C", "b", "a2", "a10", "a"]);
    expect(sortRows(rows, (r) => r.n, "asc").map((r) => r.k)).toEqual(["a10", "b", "a2", "C", "a"]);
  });
  it("sorts text case-insensitively and with numbers in order", () => {
    expect(sortRows(rows, (r) => r.k, "asc").map((r) => r.k)).toEqual(["a", "a2", "a10", "b", "C"]);
  });
});

describe("nextSort", () => {
  it("starts in the natural direction, flips, then clears", () => {
    const a = nextSort(null, "clicks", "desc");
    expect(a).toEqual({ key: "clicks", dir: "desc" });
    const b = nextSort(a, "clicks", "desc");
    expect(b).toEqual({ key: "clicks", dir: "asc" });
    expect(nextSort(b, "clicks", "desc")).toBeNull();
    expect(nextSort(b, "position", "asc")).toEqual({ key: "position", dir: "asc" });
  });
});
