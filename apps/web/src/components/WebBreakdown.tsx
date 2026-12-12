"use client";

import { useMemo, useState } from "react";
import { matches } from "@/lib/googleAds";
import { deviceLabel, fmtWeb, pageUrl, webChange, type WebRow } from "@/lib/website";
import { useSortable, type Column } from "@/components/SortableTable";

export const TONE = { good: "text-green-700", bad: "text-red-700", neutral: "text-slate-500" };

/** A GA4 breakdown table (channel, page, device...): sortable, searchable, exportable. */
function rowColumns(kind: string, label: string, currency: string | null): Column<WebRow>[] {
  const cur = currency ?? "?";
  return [
    { key: "key", label, value: (r) => (kind === "devices" ? deviceLabel(r.key) : r.key), className: "px-3 py-2" },
    { key: "sessions", label: "Sessions", value: (r) => r.sessions, className: "text-right" },
    { key: "share", label: "Share", value: (r) => r.share, className: "text-right" },
    { key: "change", label: "Change", value: (r) => r.sessions_change, className: "text-right", csv: "Sessions change" },
    { key: "users", label: "Users", value: (r) => r.users, className: "text-right" },
    { key: "new_users", label: "New users", value: (r) => r.new_users, className: "text-right" },
    { key: "engagement", label: "Engaged", value: (r) => r.engagement_rate, className: "text-right", csv: "Engagement rate" },
    { key: "time", label: "Avg. time", value: (r) => r.avg_engagement_seconds, className: "text-right", csv: "Avg engagement seconds" },
    { key: "pages", label: "Pages / session", value: (r) => r.pages_per_session, className: "text-right" },
    { key: "transactions", label: "Purchases", value: (r) => r.transactions, className: "text-right" },
    { key: "cr", label: "Conv. rate", value: (r) => r.conversion_rate, className: "text-right" },
    { key: "revenue", label: `Revenue (${cur})`, value: (r) => r.revenue, className: "text-right" },
    { key: "rps", label: "Rev. / session", value: (r) => r.revenue_per_session, className: "px-3 text-right" },
  ];
}

export function WebBreakdown({ rows: all, kind, label: dim, currency, exportName, total }: {
  rows: WebRow[]; kind: string; label: string; currency: string | null; exportName: string; total?: number;
}) {
  const [text, setText] = useState("");
  const cols = useMemo(() => rowColumns(kind, dim, currency), [kind, dim, currency]);
  const rows = useMemo(() => all.filter((r) => matches(text, r.key, kind === "devices" ? deviceLabel(r.key) : null)), [all, text, kind]);
  const { page, pager, header, exportButton } = useSortable(rows, cols);
  if (all.length === 0) return <p className="text-sm text-slate-500">No sessions in this period.</p>;
  const label = dim.toLowerCase();
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder={`Search ${label}s`}
          className="w-72 rounded border border-slate-300 px-2 py-1" aria-label={`Search ${label}s`} />
        <span className="text-xs text-slate-500">
          {rows.length === all.length ? `${all.length} shown` : `${rows.length} of ${all.length} shown`}
          {total !== undefined && total > all.length && ` · top ${all.length} of ${total} by sessions`}
        </span>
        {exportButton(exportName)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm [&_td]:whitespace-nowrap [&_td]:px-2 [&_th]:whitespace-nowrap [&_th]:px-2">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>{cols.map((c) => header(c))}</tr>
          </thead>
          <tbody>
            {page.map((r) => {
              const url = kind === "landing_pages" ? pageUrl(r.key) : null;
              const ch = webChange({ change: r.sessions_change, previous: r.prev_sessions, better: r.sessions_change === null ? null : r.sessions_change > 0 });
              return (
                <tr key={r.key} className="border-t border-slate-100">
                  <td className="max-w-md truncate px-3 py-1.5" title={r.key}>
                    {url ? <a href={url} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline">{r.key}</a>
                      : kind === "devices" ? deviceLabel(r.key) : r.key}
                  </td>
                  <td className="text-right">{fmtWeb(r.sessions, "count", currency)}</td>
                  <td className="text-right text-slate-600">{fmtWeb(r.share, "percent")}</td>
                  <td className={`text-right ${TONE[ch.tone]}`} title={r.prev_sessions === null ? "No full earlier period" : `Previous period: ${fmtWeb(r.prev_sessions, "count", currency)} sessions`}>
                    {r.prev_sessions === null ? "—" : r.prev_sessions === 0 ? "new" : ch.text}
                  </td>
                  <td className="text-right">{fmtWeb(r.users, "count", currency)}</td>
                  <td className="text-right">{fmtWeb(r.new_users, "count", currency)}</td>
                  <td className="text-right">{fmtWeb(r.engagement_rate, "percent")}</td>
                  <td className="text-right">{fmtWeb(r.avg_engagement_seconds, "seconds")}</td>
                  <td className="text-right">{fmtWeb(r.pages_per_session, "decimal")}</td>
                  <td className="text-right">{fmtWeb(r.transactions, "count", currency)}</td>
                  <td className="text-right" title={r.prev_conversion_rate === null ? undefined : `Previous period: ${fmtWeb(r.prev_conversion_rate, "percent")}`}>
                    {fmtWeb(r.conversion_rate, "percent")}
                  </td>
                  <td className="text-right">{fmtWeb(r.revenue, "money", currency)}</td>
                  <td className="px-3 text-right">{fmtWeb(r.revenue_per_session, "money", currency)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

