"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import { chartLines, matches } from "@/lib/googleAds";
import {
  deviceLabel, fmtWeb, pageUrl, webChange,
  type BrandWeb, type BreakdownKey, type FunnelStep, type WebRow, type WebsiteAnalytics, type WebUnit,
} from "@/lib/website";
import { useSortable, type Column } from "@/components/SortableTable";
import { useSession } from "@/lib/session";

const TONE = { good: "text-green-700", bad: "text-red-700", neutral: "text-slate-500" };
const VIEWS = [
  ["overview", "Overview"], ["channels", "Channels"], ["sources", "Source / medium"], ["campaigns", "Campaigns"],
  ["landing_pages", "Landing pages"], ["devices", "Devices"], ["countries", "Countries"],
] as const;
type View = (typeof VIEWS)[number][0];
const METRICS = [["sessions", "Sessions"], ["users", "Users"], ["transactions", "Purchases"], ["revenue", "Revenue"]] as const;
type Metric = (typeof METRICS)[number][0];
const DIM_LABEL: Record<BreakdownKey, string> = {
  channels: "Channel", sources: "Source / medium", campaigns: "Campaign", landing_pages: "Landing page",
  devices: "Device", countries: "Country",
};
const W = 720;
const H = 140;

function Trend({ b }: { b: BrandWeb }) {
  const [metric, setMetric] = useState<Metric>("sessions");
  const [hover, setHover] = useState<{ i: number; left: number; top: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const unit: WebUnit = metric === "revenue" ? "money" : "count";
  const cur = useMemo(() => b.daily.map((d) => d[metric]), [b.daily, metric]);
  const prev = useMemo(() => b.previous_daily.map((d) => d[metric]), [b.previous_daily, metric]);
  const { current, previous, max, step } = useMemo(() => chartLines(cur, prev, W, H), [cur, prev]);
  const hasPrev = previous.length > 0;
  const f = (v: number | null | undefined) => fmtWeb(v, unit, b.currency);

  function onMove(e: React.MouseEvent<SVGSVGElement>) {
    const svg = e.currentTarget.getBoundingClientRect();
    const outer = box.current?.getBoundingClientRect();
    if (!outer) return;
    const i = Math.max(0, Math.min(b.daily.length - 1, Math.round(((e.clientX - svg.left) / svg.width) * (b.daily.length - 1))));
    const x = e.clientX - outer.left;
    // Keep the tooltip beside the pointer, flipping to the left near the right edge.
    setHover({ i, left: x > outer.width - 230 ? x - 224 : x + 14, top: e.clientY - outer.top + 14 });
  }

  const hx = hover === null ? null : hover.i * step;
  const c = hover ? cur[hover.i] : null;
  const p = hover ? prev[hover.i] : null;
  return (
    <div ref={box} className="relative rounded-lg border border-slate-200 bg-white p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        {METRICS.map(([m, label]) => (
          <button key={m} type="button" onClick={() => setMetric(m)}
            className={`rounded border px-2 py-0.5 ${metric === m ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
            {label}
          </button>
        ))}
        <span className="ml-auto flex items-center gap-3 text-xs text-slate-600">
          <span className="flex items-center gap-1"><svg width="22" height="6" aria-hidden><line x1="0" x2="22" y1="3" y2="3" stroke="#2563eb" strokeWidth="2" /></svg>{b.start} to {b.end}</span>
          {hasPrev && (
            <span className="flex items-center gap-1"><svg width="22" height="6" aria-hidden><line x1="0" x2="22" y1="3" y2="3" stroke="#64748b" strokeWidth="2" strokeDasharray="4 3" /></svg>{b.previous_start} to {b.previous_end}</span>
          )}
        </span>
      </div>
      {current.length === 0 ? (
        <p className="py-8 text-center text-sm text-slate-500">No daily data in this period.</p>
      ) : (
        <div className="flex gap-2">
          <div className="flex w-16 flex-col justify-between text-right text-[11px] text-slate-500" style={{ height: H }}>
            <span>{f(max)}</span><span>0</span>
          </div>
          <svg viewBox={`-4 -4 ${W + 8} ${H + 8}`} preserveAspectRatio="none" className="h-36 w-full cursor-crosshair" role="img"
            aria-label={`GA4 ${metric} per day, this period and the previous one`} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
            <line x1={0} x2={W} y1={H} y2={H} stroke="#e2e8f0" vectorEffect="non-scaling-stroke" />
            {previous.map((seg, i) => (
              <polyline key={`p${i}`} points={seg.map((pt) => `${pt.x},${pt.y}`).join(" ")} fill="none" stroke="#64748b"
                strokeWidth="2" strokeDasharray="5 4" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
            {current.map((seg, i) => (
              <polyline key={`c${i}`} points={seg.map((pt) => `${pt.x},${pt.y}`).join(" ")} fill="none" stroke="#2563eb"
                strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
            {hx !== null && <line x1={hx} x2={hx} y1={0} y2={H} stroke="#94a3b8" vectorEffect="non-scaling-stroke" />}
          </svg>
        </div>
      )}
      {hover && hx !== null && (
        <div role="tooltip" className="pointer-events-none absolute z-10 min-w-48 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg"
          style={{ left: hover.left, top: hover.top }}>
          <p className="flex items-center justify-between gap-3">
            <span className="flex items-center gap-1.5"><span className="inline-block h-0.5 w-4 bg-blue-600" />{b.daily[hover.i]?.date}</span>
            <span className="font-semibold">{f(c)}</span>
          </p>
          {hasPrev && (
            <p className="mt-1 flex items-center justify-between gap-3 text-slate-600">
              <span className="flex items-center gap-1.5"><span className="inline-block w-4 border-t-2 border-dashed border-slate-500" />{b.previous_daily[hover.i]?.date}</span>
              <span className="font-semibold">{f(p)}</span>
            </p>
          )}
          {hasPrev && c !== null && p !== null && p !== 0 && (
            <p className="mt-1 border-t border-slate-100 pt-1 text-slate-500">{(((c - p) / p) * 100).toFixed(1)}% vs previous</p>
          )}
        </div>
      )}
      <div className="mt-1 flex justify-between pl-[4.5rem] text-[11px] text-slate-500"><span>{b.start}</span><span>{b.end}</span></div>
    </div>
  );
}

function Funnel({ steps, compared }: { steps: FunnelStep[]; compared: boolean }) {
  if (steps.length === 0) return null;
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="mb-2 flex flex-wrap items-baseline gap-2">
        <p className="text-sm font-medium">Shopping funnel</p>
        <p className="text-xs text-slate-500">Sessions with each event. Steps are not strictly nested: &quot;Buy now&quot; skips the cart.</p>
      </div>
      <div className="space-y-1.5">
        {steps.map((s) => {
          const pct = s.of_start ?? 0;
          return (
            <div key={s.key} className="grid grid-cols-[9rem_1fr_19rem] items-center gap-3 text-sm">
              <span className="text-slate-700">{s.label}</span>
              <div className="relative h-5 rounded bg-slate-100" title={`${fmtWeb(s.sessions, "count")} sessions`}>
                <div className="h-5 rounded bg-blue-600" style={{ width: `${Math.max(pct * 100, 0.4)}%` }} />
                {compared && s.prev_of_start !== null && (
                  <div className="absolute top-0 h-5 border-r-2 border-dashed border-slate-500"
                    style={{ left: `${Math.min(s.prev_of_start * 100, 100)}%` }} title={`Previous period: ${fmtWeb(s.prev_of_start, "percent")} of sessions`} />
                )}
              </div>
              <span className="text-xs text-slate-600">
                <span className="font-semibold text-slate-900">{fmtWeb(s.sessions, "count")}</span>
                {s.key !== "sessions" && <> · {fmtWeb(s.of_start, "percent")} of sessions</>}
                {s.of_previous !== null && <span className="text-slate-400"> · {fmtWeb(s.of_previous, "percent")} of step before</span>}
              </span>
            </div>
          );
        })}
      </div>
      {compared && <p className="mt-2 text-[11px] text-slate-500">Dashed marker: the same step in the previous period.</p>}
    </div>
  );
}

function rowColumns(kind: BreakdownKey, b: BrandWeb): Column<WebRow>[] {
  const cur = b.currency ?? "?";
  return [
    { key: "key", label: DIM_LABEL[kind], value: (r) => (kind === "devices" ? deviceLabel(r.key) : r.key), className: "px-3 py-2" },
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

function Breakdown({ b, kind }: { b: BrandWeb; kind: BreakdownKey }) {
  const [text, setText] = useState("");
  const all = b[kind];
  const cols = useMemo(() => rowColumns(kind, b), [kind, b]);
  const rows = useMemo(() => all.filter((r) => matches(text, r.key, kind === "devices" ? deviceLabel(r.key) : null)), [all, text, kind]);
  const { sorted, header, exportButton } = useSortable(rows, cols);
  if (all.length === 0) return <p className="text-sm text-slate-500">No sessions in this period.</p>;
  const label = DIM_LABEL[kind].toLowerCase();
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder={`Search ${label}s`}
          className="w-72 rounded border border-slate-300 px-2 py-1" aria-label={`Search ${label}s`} />
        <span className="text-xs text-slate-500">
          {rows.length === all.length ? `${all.length} shown` : `${rows.length} of ${all.length} shown`}
          {kind === "landing_pages" && b.landing_pages_total > all.length && ` · top ${all.length} of ${b.landing_pages_total} pages by sessions`}
        </span>
        {exportButton(`${b.name} ${DIM_LABEL[kind]} ${b.start} to ${b.end}`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm [&_td]:whitespace-nowrap [&_td]:px-2 [&_th]:whitespace-nowrap [&_th]:px-2">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>{cols.map((c) => header(c))}</tr>
          </thead>
          <tbody>
            {sorted.map((r) => {
              const url = kind === "landing_pages" ? pageUrl(r.key) : null;
              const ch = webChange({ change: r.sessions_change, previous: r.prev_sessions, better: r.sessions_change === null ? null : r.sessions_change > 0 });
              return (
                <tr key={r.key} className="border-t border-slate-100">
                  <td className="max-w-md truncate px-3 py-1.5" title={r.key}>
                    {url ? <a href={url} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline">{r.key}</a>
                      : kind === "devices" ? deviceLabel(r.key) : r.key}
                  </td>
                  <td className="text-right">{fmtWeb(r.sessions, "count", b.currency)}</td>
                  <td className="text-right text-slate-600">{fmtWeb(r.share, "percent")}</td>
                  <td className={`text-right ${TONE[ch.tone]}`} title={r.prev_sessions === null ? "No full earlier period" : `Previous period: ${fmtWeb(r.prev_sessions, "count", b.currency)} sessions`}>
                    {r.prev_sessions === null ? "—" : r.prev_sessions === 0 ? "new" : ch.text}
                  </td>
                  <td className="text-right">{fmtWeb(r.users, "count", b.currency)}</td>
                  <td className="text-right">{fmtWeb(r.new_users, "count", b.currency)}</td>
                  <td className="text-right">{fmtWeb(r.engagement_rate, "percent")}</td>
                  <td className="text-right">{fmtWeb(r.avg_engagement_seconds, "seconds")}</td>
                  <td className="text-right">{fmtWeb(r.pages_per_session, "decimal")}</td>
                  <td className="text-right">{fmtWeb(r.transactions, "count", b.currency)}</td>
                  <td className="text-right" title={r.prev_conversion_rate === null ? undefined : `Previous period: ${fmtWeb(r.prev_conversion_rate, "percent")}`}>
                    {fmtWeb(r.conversion_rate, "percent")}
                  </td>
                  <td className="text-right">{fmtWeb(r.revenue, "money", b.currency)}</td>
                  <td className="px-3 text-right">{fmtWeb(r.revenue_per_session, "money", b.currency)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function TopList({ b, kind, onMore }: { b: BrandWeb; kind: BreakdownKey; onMore: () => void }) {
  const rows = b[kind].slice(0, 6);
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-sm font-medium">Top {DIM_LABEL[kind].toLowerCase()}s</p>
        <button type="button" onClick={onMore} className="text-xs text-blue-700 underline">See all</button>
      </div>
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-slate-500">
          <tr><th className="font-normal">{DIM_LABEL[kind]}</th><th className="text-right font-normal">Sessions</th><th className="text-right font-normal">Conv. rate</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} className="border-t border-slate-100">
              <td className="max-w-[16rem] truncate py-1" title={r.key}>{kind === "devices" ? deviceLabel(r.key) : r.key}</td>
              <td className="text-right">{fmtWeb(r.sessions, "count", b.currency)} <span className="text-xs text-slate-400">{fmtWeb(r.share, "percent")}</span></td>
              <td className="text-right">{fmtWeb(r.conversion_rate, "percent")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Overview({ b, go }: { b: BrandWeb; go: (v: View) => void }) {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-5">
        {b.totals.map((t) => {
          const c = webChange(t);
          return (
            <div key={t.key} className="rounded-lg border border-slate-200 bg-white px-3 py-2"
              title={t.previous === null ? undefined : `Previous period: ${fmtWeb(t.previous, t.unit, b.currency)}`}>
              <p className="text-xs text-slate-500">{t.label}</p>
              <p className="text-xl font-semibold">{fmtWeb(t.current, t.unit, b.currency)}</p>
              <p className={`text-xs ${TONE[c.tone]}`}>{t.previous === null && t.change === null && (t.key === "new_users" || t.key === "avg_engagement") ? " " : c.text}</p>
            </div>
          );
        })}
      </div>
      <Trend b={b} />
      <Funnel steps={b.funnel} compared={b.compared} />
      <div className="grid gap-3 lg:grid-cols-2">
        <TopList b={b} kind="channels" onMore={() => go("channels")} />
        <TopList b={b} kind="landing_pages" onMore={() => go("landing_pages")} />
      </div>
    </div>
  );
}

function BrandBlock({ b }: { b: BrandWeb }) {
  const [view, setView] = useState<View>("overview");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-medium">{b.name}</h2>
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[b.data_status] ?? ""}`}
          title={`Source: ${b.source}. Last loaded ${b.fetched_at ? new Date(b.fetched_at).toLocaleString() : "never"}.`}>
          {b.data_status}
        </span>
        {b.fetched_at && <span className="text-xs text-slate-500">loaded {relativeTime(b.fetched_at)}</span>}
        {b.start && (
          <span className="text-xs text-slate-500">
            {b.start} to {b.end}
            {b.compared ? `, compared with ${b.previous_start} to ${b.previous_end}` : " (earlier period not fully loaded, so no comparison)"}
          </span>
        )}
      </div>
      {b.totals.length === 0 ? (
        <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
          No GA4 data for {b.name} in the warehouse yet.
        </p>
      ) : (
        <>
          <div role="tablist" aria-label="Website analytics views" className="flex flex-wrap gap-1 text-sm">
            {VIEWS.map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={view === key} onClick={() => setView(key)}
                className={`rounded-full border px-3 py-0.5 ${view === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
                {label}
              </button>
            ))}
          </div>
          {view === "overview" ? <Overview b={b} go={setView} /> : <Breakdown key={view} b={b} kind={view} />}
        </>
      )}
    </div>
  );
}

export default function WebsitePage() {
  const { me, brand } = useSession();
  const [days, setDays] = useState(28);
  const [data, setData] = useState<WebsiteAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!me) return;
    let cancelled = false;
    const qs = new URLSearchParams({ days: String(days) });
    if (brand) qs.set("brand_id", brand.id);
    api<WebsiteAnalytics>(`/api/v1/website-analytics?${qs}`).then(
      (d) => !cancelled && (setData(d), setError(null)),
      (e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : "Could not load website analytics"),
    );
    return () => {
      cancelled = true;
    };
  }, [me, brand, days]);

  if (!me) return null;
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2 border-b border-slate-200 pb-2">
        <h1 className="text-2xl font-semibold">Website Analytics</h1>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded border border-slate-300 px-2 py-1 text-sm" aria-label="Period">
          <option value={7}>Last 7 days</option>
          <option value={28}>Last 28 days</option>
          <option value={90}>Last 3 months</option>
        </select>
      </div>
      {data && <p className="max-w-4xl text-xs text-slate-400">{data.note}</p>}
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {!data && !error && <p className="text-sm text-slate-500">Loading…</p>}
      {data?.brands.map((b) => <BrandBlock key={b.brand_id} b={b} />)}
    </section>
  );
}
