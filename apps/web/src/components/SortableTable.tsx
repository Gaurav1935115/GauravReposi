"use client";

import { useMemo, useState, type ReactNode, type ThHTMLAttributes } from "react";
import { nextSort, sortRows, type Dir, type Sort, type Value } from "@/lib/sort";

export type Column<T> = {
  key: string;
  label: ReactNode;
  value?: (r: T) => Value; // omit for a column that can't be sorted
  first?: Dir; // direction of the first click; default: high-to-low for numbers, A-Z for text
  className?: string;
};

/** Sorting state for a table. `sorted` is the rows in the chosen order; `header` renders a <th>. */
export function useSortable<T>(rows: T[], columns: Column<T>[], initial: Sort<string> = null) {
  const [sort, setSort] = useState<Sort<string>>(initial);
  const sorted = useMemo(() => {
    const col = sort && columns.find((c) => c.key === sort.key);
    return col?.value && sort ? sortRows(rows, col.value, sort.dir) : rows;
  }, [rows, columns, sort]);

  const header = (c: Column<T>, extra?: ThHTMLAttributes<HTMLTableCellElement>) => {
    const active = sort?.key === c.key;
    const right = c.className?.includes("text-right");
    if (!c.value) return <th key={c.key} className={c.className} {...extra}>{c.label}</th>;
    const first: Dir = c.first ?? (rows.some((r) => typeof c.value?.(r) === "number") ? "desc" : "asc");
    return (
      <th key={c.key} className={c.className} aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : "none"} {...extra}>
        <button type="button" onClick={() => setSort((s) => nextSort(s, c.key, first))}
          className={`group inline-flex items-center gap-1 font-inherit hover:text-slate-900 ${right ? "flex-row-reverse" : ""} ${active ? "text-slate-900" : ""}`}
          title={active ? (sort.dir === "asc" ? "Sorted low to high (click to reverse)" : "Sorted high to low (click to reverse)") : "Sort by this column"}>
          <span>{c.label}</span>
          <span aria-hidden className={`text-[10px] ${active ? "" : "text-slate-300 group-hover:text-slate-500"}`}>
            {active ? (sort.dir === "asc" ? "▲" : "▼") : "↕"}
          </span>
        </button>
      </th>
    );
  };
  return { sorted, header, sort };
}
