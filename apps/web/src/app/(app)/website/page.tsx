"use client";

import { useState } from "react";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import { deviceLabel, fmtWeb, webChange, type BrandWeb, type BreakdownKey, type FunnelStep, type WebsiteAnalytics } from "@/lib/website";
import { TONE, WebBreakdown } from "@/components/WebBreakdown";
import { WebTrend } from "@/components/WebTrend";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing } from "@/components/Spinner";
import { TabIcon } from "@/components/TabIcon";

const VIEWS = [
  ["overview", "Overview"], ["channels", "Channels"], ["sources", "Source / medium"], ["campaigns", "Campaigns"],
  ["landing_pages", "Landing pages"], ["devices", "Devices"], ["countries", "Countries"],
] as const;
type View = (typeof VIEWS)[number][0];
const DIM_LABEL: Record<BreakdownKey, string> = {
  channels: "Channel", sources: "Source / medium", campaigns: "Campaign", landing_pages: "Landing page",
  devices: "Device", countries: "Country",
};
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
      <WebTrend b={b} />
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
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 ${view === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
                <TabIcon name={key} />
                {label}
              </button>
            ))}
          </div>
          {view === "overview" ? <Overview b={b} go={setView} /> : <WebBreakdown key={view} rows={b[view]} kind={view} label={DIM_LABEL[view]} currency={b.currency}
            exportName={`${b.name} ${DIM_LABEL[view]} ${b.start} to ${b.end}`} total={view === "landing_pages" ? b.landing_pages_total : undefined} />}
        </>
      )}
    </div>
  );
}

export default function WebsitePage() {
  const { me, brand } = useSession();
  const [days, setDays] = useState(28);

  const qs = new URLSearchParams({ days: String(days) });
  if (brand) qs.set("brand_id", brand.id);
  const { data, error, loading } = useApi<WebsiteAnalytics>(me ? `/api/v1/website-analytics?${qs}` : null, "Could not load website analytics");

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
      {!data && !error && loading && <LoadingBlock />}
      <Refreshing on={loading && !!data} label="Loading the new period…" />
      <div className={`space-y-6 transition-opacity ${loading && data ? "opacity-60" : ""}`} aria-busy={loading}>
        {data?.brands.map((b) => <BrandBlock key={b.brand_id} b={b} />)}
      </div>
    </section>
  );
}
