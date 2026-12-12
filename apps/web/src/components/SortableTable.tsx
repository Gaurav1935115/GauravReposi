"use client";

import { useMemo, useState, type ReactNode, type ThHTMLAttributes } from "react";
import { downloadCsv, toCsv } from "@/lib/csv";
import { nextSort, pageOf, sortRows, PAGE_SIZE, type Dir, type Sort, type Value } from "@/lib/sort";

export type Column<T> = {
  key: string;
  label: ReactNode;
  value?: (r: T) => Value; // omit for a column that can't be sorted
  first?: Dir; // direction of the first click; default: high-to-low for numbers, A-Z for text
  className?: string;
  csv?: string; // header in exported files when `label` isn't plain text
  exportValue?: (r: T) => Value; // value in exported files; default `value`
};

/** Sorting and paging state for a table. `sorted` is every row in the chosen order (exports use it);
 * `page` is the rows to draw (50 at a time); `pager` renders the page controls (nothing for one page);
 * `header` renders a <th>. A new sort or a new set of rows (search, filter) goes back to page 1. */
export function useSortable<T>(rows: T[], columns: Column<T>[], initial: Sort<string> = null, pageSize: number = PAGE_SIZE) {
  const [sort, setSortState] = useState<Sort<string>>(initial);
  const [pageNo, setPageNo] = useState(0);
  const [seen, setSeen] = useState(rows);
  if (seen !== rows) {
    setSeen(rows);
    setPageNo(0);
  }
  const setSort = (f: (s: Sort<string>) => Sort<string>) => {
    setSortState(f);
    setPageNo(0);
  };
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
  /** Downloads `rows` (default: the sorted rows on screen) as CSV, one column per sortable or exportable column. */
  const exportCsv = (name: string, all: T[] = sorted) => {
    const cols = columns.filter((c) => c.exportValue ?? c.value);
    const head = cols.map((c) => c.csv ?? (typeof c.label === "string" ? c.label : c.key));
    downloadCsv(name, toCsv(head, all.map((r) => cols.map((c) => (c.exportValue ?? c.value)!(r)))));
  };
  const exportButton = (name: string, all?: T[]) => (
    <button type="button" onClick={() => exportCsv(name, all)} disabled={(all ?? sorted).length === 0}
      className="ml-auto inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-xs text-slate-700 hover:bg-slate-100 disabled:opacity-40"
      title={`Download ${(all ?? sorted).length} rows as CSV (opens in Excel or Google Sheets)`}>
      <span aria-hidden>⤓</span> Export CSV
    </button>
  );
  const paged = pageOf(sorted, pageNo, pageSize);
  const pager = paged.pages > 1 ? (
    <div className="flex items-center justify-end gap-2 px-1 py-1.5 text-xs text-slate-600" role="navigation" aria-label="Table pages">
      <span>{paged.label}</span>
      <button type="button" onClick={() => setPageNo(0)} disabled={paged.page === 0} className="rounded border border-slate-300 bg-white px-2 py-0.5 hover:bg-slate-100 disabled:opacity-40" aria-label="First page">«</button>
      <button type="button" onClick={() => setPageNo(paged.page - 1)} disabled={paged.page === 0} className="rounded border border-slate-300 bg-white px-2 py-0.5 hover:bg-slate-100 disabled:opacity-40">Previous</button>
      <span>Page {paged.page + 1} of {paged.pages}</span>
      <button type="button" onClick={() => setPageNo(paged.page + 1)} disabled={paged.page >= paged.pages - 1} className="rounded border border-slate-300 bg-white px-2 py-0.5 hover:bg-slate-100 disabled:opacity-40">Next</button>
      <button type="button" onClick={() => setPageNo(paged.pages - 1)} disabled={paged.page >= paged.pages - 1} className="rounded border border-slate-300 bg-white px-2 py-0.5 hover:bg-slate-100 disabled:opacity-40" aria-label="Last page">»</button>
    </div>
  ) : null;
  return { sorted, page: paged.items, pager, header, sort, exportCsv, exportButton };
}
