/** CSV export for tables. Builds the file in the browser from rows already on screen; nothing is sent anywhere. */
import type { Value } from "./sort";

/** Quotes a cell. Text that a spreadsheet would run as a formula (=, +, -, @, tab, CR) gets a leading
 * apostrophe, so exported search terms or product titles can't inject formulas. Numbers stay numbers. */
export function csvCell(v: Value | undefined): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "number") return Number.isFinite(v) ? String(v) : "";
  let s = String(v);
  if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  return /[",\n\r]/.test(s) || s !== s.trim() ? `"${s.replaceAll('"', '""')}"` : s;
}

export function toCsv(headers: string[], rows: Value[][]): string {
  return [headers, ...rows].map((r) => r.map((c) => csvCell(c)).join(",")).join("\r\n") + "\r\n";
}

/** Safe file name: letters, digits, dashes; dated so repeated exports don't overwrite each other. */
export function csvFileName(name: string, today = new Date()): string {
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "export";
  return `${base}-${today.toISOString().slice(0, 10)}.csv`;
}

export function downloadCsv(name: string, csv: string): void {
  // BOM so Excel opens UTF-8 (₹, Arabic, Japanese search terms) correctly.
  const blob = new Blob(["﻿", csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = csvFileName(name);
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
