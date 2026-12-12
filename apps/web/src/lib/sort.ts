/** Column sorting for tables: click a header to sort, click again to reverse. Unknown values sort last. */

export type Dir = "asc" | "desc";
export type Value = string | number | boolean | null | undefined;
export type Sort<K extends string> = { key: K; dir: Dir } | null;

function cmp(a: Value, b: Value): number {
  if (typeof a === "number" && typeof b === "number") return a - b;
  if (typeof a === "boolean" && typeof b === "boolean") return Number(a) - Number(b);
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
}

const missing = (v: Value) => v === null || v === undefined || v === "" || (typeof v === "number" && !Number.isFinite(v));

/** Stable sort; rows whose value is unknown stay at the bottom in both directions. */
export function sortRows<T>(rows: T[], get: (r: T) => Value, dir: Dir): T[] {
  return rows
    .map((r, i) => ({ r, i, v: get(r) }))
    .sort((x, y) => {
      const mx = missing(x.v), my = missing(y.v);
      if (mx || my) return mx === my ? x.i - y.i : mx ? 1 : -1;
      const c = cmp(x.v, y.v);
      return (dir === "asc" ? c : -c) || x.i - y.i;
    })
    .map((x) => x.r);
}

/**
 * Next state after a header click: a new column starts in its natural direction (numbers high to
 * low, text A to Z, or `first` when given, e.g. "asc" for positions where lower is better); the same
 * column flips; a third click returns to the table's own order.
 */
export function nextSort<K extends string>(cur: Sort<K>, key: K, first: Dir): Sort<K> {
  if (!cur || cur.key !== key) return { key, dir: first };
  if (cur.dir === first) return { key, dir: first === "asc" ? "desc" : "asc" };
  return null;
}

export const PAGE_SIZE = 50;

/** The rows of one page (0-based; an out-of-range page is clamped) and a "1–50 of 1,281" label. */
export function pageOf<T>(rows: T[], page: number, size: number = PAGE_SIZE) {
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const p = Math.min(Math.max(0, page), pages - 1);
  const start = p * size;
  const items = rows.slice(start, start + size);
  const fmt = (n: number) => n.toLocaleString("en-IN");
  const label = rows.length === 0 ? "0 rows" : `${fmt(start + 1)}–${fmt(start + items.length)} of ${fmt(rows.length)}`;
  return { items, page: p, pages, label };
}
