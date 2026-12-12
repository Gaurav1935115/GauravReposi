"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import {
  changeText, chartPoints, countryName, fmt, shortUrl, signed, UNIT,
  type BrandSearch, type Metric, type SearchConsole, type Stat,
} from "@/lib/searchConsole";
import { useSession } from "@/lib/session";
import type { Value } from "@/lib/sort";
import { useSortable, type Column } from "@/components/SortableTable";

const TONE = { good: "text-green-700", bad: "text-red-700", neutral: "text-slate-500" };
const METRICS: [Metric, string][] = [["clicks", "Clicks"], ["impressions", "Impressions"], ["ctr", "Click-through rate"], ["position", "Average position"]];
const W = 720;
const H = 160;

function Trend({ b }: { b: BrandSearch }) {
  const [metric, setMetric] = useState<Metric>("clicks");
  const [hover, setHover] = useState<number | null>(null);
  const { segments, min, max } = useMemo(() => chartPoints(b.daily, metric, W, H), [b.daily, metric]);
  const points = segments.flat();
  const unit = UNIT[metric];
  const top = metric === "position" ? min : max;
  const bottom = metric === "position" ? max : 0;
  const hp = hover === null ? null : points.find((p) => p.day.date === b.daily[hover]?.date) ?? null;
  const step = b.daily.length > 1 ? W / (b.daily.length - 1) : W;

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        {METRICS.map(([key, label]) => (
          <button key={key} type="button" onClick={() => setMetric(key)}
            className={`rounded border px-2 py-0.5 ${metric === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
            {label}
          </button>
        ))}
        <span className="ml-auto text-xs text-slate-500">
          {hp ? `${hp.day.date}: ${fmt(hp.value, unit)}` : "Hover the chart for daily values"}
        </span>
      </div>
      {points.length === 0 ? (
        <p className="py-8 text-center text-sm text-slate-500">No daily data in this period.</p>
      ) : (
        <div className="flex gap-2">
          <div className="flex w-14 flex-col justify-between text-right text-[11px] text-slate-500" style={{ height: H }}>
            <span>{fmt(top, unit)}</span>
            <span>{fmt(bottom, unit)}</span>
          </div>
          <svg viewBox={`-4 -4 ${W + 8} ${H + 8}`} preserveAspectRatio="none" className="h-40 w-full" role="img"
            aria-label={`${METRICS.find(([k]) => k === metric)?.[1]} per day, ${b.start} to ${b.end}`}
            onMouseLeave={() => setHover(null)}>
            <line x1={0} x2={W} y1={H} y2={H} stroke="#e2e8f0" />
            <line x1={0} x2={W} y1={0} y2={0} stroke="#f1f5f9" />
            {segments.map((seg, i) => (
              <polyline key={i} points={seg.map((p) => `${p.x},${p.y}`).join(" ")} fill="none" stroke="#2563eb" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
            {hp && (
              <>
                <line x1={hp.x} x2={hp.x} y1={0} y2={H} stroke="#94a3b8" strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
              </>
            )}
            {b.daily.map((d, i) => (
              <rect key={d.date} x={i * step - step / 2} y={-4} width={step} height={H + 8} fill="transparent"
                onMouseEnter={() => setHover(i)} />
            ))}
          </svg>
        </div>
      )}
      <div className="mt-1 flex justify-between pl-16 text-[11px] text-slate-500">
        <span>{b.start}</span>
        <span>{b.end}</span>
      </div>
    </div>
  );
}

function StatTable({ title, head, rows, label, extra, empty, filter }: {
  title: string;
  head: string;
  rows: Stat[];
  label: (s: Stat) => React.ReactNode;
  extra?: { head: string; cell: (s: Stat) => React.ReactNode; value: (s: Stat) => Value };
  empty: string;
  filter?: boolean;
}) {
  const [q, setQ] = useState("");
  const filtered = useMemo(() => (q ? rows.filter((r) => r.key.toLowerCase().includes(q.toLowerCase())) : rows), [rows, q]);
  const columns = useMemo((): Column<Stat>[] => [
    { key: "key", label: head, value: (s) => s.key, className: "px-3 py-2" },
    { key: "clicks", label: "Clicks", value: (s) => s.clicks, className: "text-right" },
    { key: "change", label: "Change", value: (s) => s.click_change, className: "text-right" },
    { key: "impressions", label: "Impressions", value: (s) => s.impressions, className: "text-right" },
    { key: "ctr", label: "CTR", value: (s) => s.ctr, className: "text-right" },
    { key: "position", label: "Position", value: (s) => s.position, first: "asc", className: "text-right" },
    { key: "moved", label: "Moved", value: (s) => s.position_change, className: "pr-3 text-right" },
    ...(extra ? [{ key: "extra", label: extra.head, value: extra.value, className: "pl-3 pr-3" }] : []),
  ], [head, extra]);
  const { sorted: shown, header, exportButton } = useSortable(filtered, columns);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-medium">{title}</h3>
        {filter && rows.length > 0 && (
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter" aria-label={`Filter ${title}`}
            className="rounded border border-slate-300 px-2 py-0.5 text-sm" />
        )}
        {rows.length > 0 && exportButton(`Search Console ${title}`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>{columns.map((c) => header(c))}</tr>
          </thead>
          <tbody>
            {shown.map((s) => (
              <tr key={s.key} className="border-t border-slate-100">
                <td className="max-w-xs truncate px-3 py-1.5" title={s.key}>{label(s)}</td>
                <td className="text-right">{fmt(s.clicks, "count")}</td>
                <td className={`text-right ${s.click_change > 0 ? TONE.good : s.click_change < 0 ? TONE.bad : TONE.neutral}`}
                  title={`Previous period: ${fmt(s.prev_clicks, "count")} clicks`}>{signed(s.click_change)}</td>
                <td className="text-right">{fmt(s.impressions, "count")}</td>
                <td className="text-right">{fmt(s.ctr, "percent")}</td>
                <td className="text-right">{fmt(s.position, "position")}</td>
                <td className={`pr-3 text-right ${s.position_change === null ? TONE.neutral : s.position_change > 0 ? TONE.good : s.position_change < 0 ? TONE.bad : TONE.neutral}`}
                  title={s.prev_position === null ? "Not in the previous period" : `Previous period: ${fmt(s.prev_position, "position")}`}>
                  {s.position_change === null ? "new" : signed(s.position_change, 1)}
                </td>
                {extra && <td className="max-w-xs truncate pl-3 pr-3 text-xs text-slate-600">{extra.cell(s)}</td>}
              </tr>
            ))}
            {shown.length === 0 && <tr><td colSpan={extra ? 8 : 7} className="px-3 py-3 text-slate-500">{rows.length ? "Nothing matches." : empty}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const pageLink = (url: string) => (
  <a href={url} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline" title={url}>{shortUrl(url)}</a>
);

const PAGE_EXTRA = { head: "Page", cell: (s: Stat) => (s.top_page ? pageLink(s.top_page) : "—"), value: (s: Stat) => s.top_page };
const QUERIES_EXTRA = { head: "Queries", cell: (s: Stat) => (s.queries ?? "—").toLocaleString(), value: (s: Stat) => s.queries };

const VIEWS = [
  ["overview", "Overview"], ["opportunities", "Opportunities"], ["queries", "Top queries"],
  ["pages", "Top pages"], ["audience", "Countries & devices"],
] as const;

function BrandBlock({ b }: { b: BrandSearch }) {
  const [view, setView] = useState<(typeof VIEWS)[number][0]>("overview");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-medium">{b.name}</h2>
        {b.property && <span className="text-sm text-slate-500">{b.property}</span>}
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[b.data_status] ?? ""}`}
          title={`Source: ${b.source}. Last loaded ${b.fetched_at ? new Date(b.fetched_at).toLocaleString() : "never"}.`}>
          {b.data_status}
        </span>
        {b.fetched_at && <span className="text-xs text-slate-500">last synced {relativeTime(b.fetched_at)}</span>}
        {b.start && (
          <span className="text-xs text-slate-500">
            {b.start} to {b.end}, compared with {b.previous_start} to {b.previous_end}
          </span>
        )}
      </div>

      {b.totals.length === 0 ? (
        <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
          {b.connected
            ? "Search Console is connected but no data has reached the warehouse yet. It appears within an hour of the first sync finishing."
            : <>Search Console isn&apos;t connected for {b.name}. Connect it on <Link href="/integrations" className="underline">Integrations</Link>.</>}
        </p>
      ) : (
        <>
          <div role="tablist" aria-label="Search Console views" className="flex flex-wrap gap-1 text-sm">
            {VIEWS.map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={view === key} onClick={() => setView(key)}
                className={`rounded-full border px-3 py-0.5 ${view === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
                {label}
              </button>
            ))}
          </div>

          {view === "overview" && (
            <>
              <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
                {b.totals.map((t) => {
                  const c = changeText(t);
                  return (
                    <div key={t.key} className="rounded-lg border border-slate-200 bg-white px-3 py-2"
                      title={`Previous period: ${fmt(t.previous, t.unit)}`}>
                      <p className="text-xs text-slate-500">{t.label}</p>
                      <p className="text-xl font-semibold">{fmt(t.current, t.unit)}</p>
                      <p className={`text-xs ${TONE[c.tone]}`}>{c.text}</p>
                    </div>
                  );
                })}
              </div>
              <Trend b={b} />
            </>
          )}

          {view === "opportunities" && (
            <>
              <StatTable title="Opportunities" head="Query" rows={b.opportunities} label={(s) => s.key} filter
                extra={PAGE_EXTRA}
                empty={`No queries at positions 4–20 with at least ${b.opportunity_min_impressions.toLocaleString()} impressions.`} />
              <p className="-mt-2 text-xs text-slate-500">
                Queries at average positions 4–20 with at least {b.opportunity_min_impressions.toLocaleString()} impressions, most
                impressions first: already visible, but below the top three. Improving the page that ranks is usually the
                quickest way to more clicks.
              </p>
            </>
          )}

          {view === "queries" && (
            <StatTable title="Top queries" head="Query" rows={b.queries} label={(s) => s.key} filter
              extra={PAGE_EXTRA} empty="No query data." />
          )}

          {view === "pages" && (
            <StatTable title="Top pages" head="Page" rows={b.pages} label={(s) => pageLink(s.key)} filter
              extra={QUERIES_EXTRA} empty="No page data." />
          )}

          {view === "audience" && (
            <div className="grid gap-4 lg:grid-cols-2">
              <StatTable title="Countries" head="Country" rows={b.countries} label={(s) => countryName(s.key)} empty="No country data." />
              <StatTable title="Devices" head="Device" rows={b.devices} label={(s) => s.key.charAt(0) + s.key.slice(1).toLowerCase()} empty="No device data." />
            </div>
          )}
        </>
      )}
    </div>
  );
}

export function SearchConsoleTab() {
  const { me, brand } = useSession();
  const [days, setDays] = useState(28);
  const [data, setData] = useState<SearchConsole | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!me) return;
    let cancelled = false;
    const qs = new URLSearchParams({ days: String(days) });
    if (brand) qs.set("brand_id", brand.id);
    api<SearchConsole>(`/api/v1/search-console?${qs}`).then(
      (d) => !cancelled && (setData(d), setError(null)),
      (e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : "Could not load Search Console data"),
    );
    return () => {
      cancelled = true;
    };
  }, [me, brand, days]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-2">
        {data ? <p className="max-w-4xl text-xs text-slate-400">{data.note}</p> : <span />}
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded border border-slate-300 px-2 py-1 text-sm" aria-label="Period">
          <option value={7}>Last 7 days</option>
          <option value={28}>Last 28 days</option>
          <option value={90}>Last 3 months</option>
          <option value={180}>Last 6 months</option>
        </select>
      </div>
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {!data && !error && <p className="text-sm text-slate-500">Loading…</p>}
      {data?.brands.map((b) => <BrandBlock key={b.brand_id} b={b} />)}
    </div>
  );
}
