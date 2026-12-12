import { describe, expect, it } from "vitest";
import { nextSort, pageOf, sortRows } from "./sort";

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

describe("pageOf", () => {
  const rows = Array.from({ length: 123 }, (_, i) => i);
  it("slices 50 at a time and clamps", () => {
    expect(pageOf(rows, 0)).toMatchObject({ page: 0, pages: 3, label: "1–50 of 123" });
    expect(pageOf(rows, 2).items).toEqual(rows.slice(100));
    expect(pageOf(rows, 2).label).toBe("101–123 of 123");
    expect(pageOf(rows, 9).page).toBe(2);
    expect(pageOf([], 0)).toMatchObject({ items: [], pages: 1, label: "0 rows" });
    expect(pageOf(Array(1281).fill(0), 0).label).toBe("1–50 of 1,281");
  });
});
