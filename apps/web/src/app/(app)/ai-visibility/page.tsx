"use client";

import { useState } from "react";
import { AI_TILES, pointsChange, vsSite, type AiBreakdownKey, type AiTraffic, type BrandAiTraffic } from "@/lib/aiVisibility";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { fmtWeb, webChange } from "@/lib/website";
import { LoadingBlock, Refreshing } from "@/components/Spinner";
import { TONE, WebBreakdown } from "@/components/WebBreakdown";
import { WebTrend } from "@/components/WebTrend";
import { AiAnswers } from "@/components/AiAnswers";
import { TabIcon } from "@/components/TabIcon";

const VIEWS: [AiBreakdownKey, string][] = [
  ["engines", "AI assistant"], ["landing_pages", "Landing page"], ["countries", "Country"], ["devices", "Device"],
];

function Tile({ label, value, sub, tone = "neutral", title }: { label: string; value: string; sub?: string | null; tone?: keyof typeof TONE; title?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2" title={title}>
      <p className="text-xs text-slate-500">{label}</p>
      <p className="text-xl font-semibold">{value}</p>
      <p className={`text-xs ${TONE[tone]}`}>{sub ?? " "}</p>
    </div>
  );
}

function EngineBars({ b }: { b: BrandAiTraffic }) {
  const rows = b.engines;
  if (rows.length === 0) return null;
  const max = Math.max(...rows.map((r) => r.sessions), 1);
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <p className="mb-2 text-sm font-medium">Sessions by AI assistant</p>
      <ul className="space-y-1.5 text-sm">
        {rows.map((r) => (
          <li key={r.key} className="grid grid-cols-[7rem_1fr_auto] items-center gap-2">
            <span className="truncate">{r.key}</span>
            <span className="h-2.5 rounded-sm bg-slate-100">
              <span className="block h-2.5 rounded-sm bg-blue-600" style={{ width: `${(r.sessions / max) * 100}%` }} />
            </span>
            <span className="w-56 text-right text-xs text-slate-600">
              {fmtWeb(r.sessions, "count")} {r.sessions === 1 ? "session" : "sessions"} · {fmtWeb(r.transactions, "count")} {r.transactions === 1 ? "purchase" : "purchases"} · {fmtWeb(r.conversion_rate, "percent")}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TrafficBlock({ b }: { b: BrandAiTraffic }) {
  const [view, setView] = useState<AiBreakdownKey>("engines");
  const t = Object.fromEntries(b.totals.map((x) => [x.key, x]));
  const shareSub = pointsChange(b.share_of_sessions, b.prev_share_of_sessions);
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
        <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">No GA4 data for {b.name} in the warehouse yet.</p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
            {AI_TILES.slice(0, 1).map((k) => t[k] && (
              <Tile key={k} label="AI-referred sessions" value={fmtWeb(t[k].current, t[k].unit, b.currency)} sub={webChange(t[k]).text} tone={webChange(t[k]).tone}
                title={t[k].previous === null ? undefined : `Previous period: ${fmtWeb(t[k].previous, t[k].unit, b.currency)}`} />
            ))}
            <Tile label="Share of all sessions" value={fmtWeb(b.share_of_sessions, "percent")} sub={shareSub}
              tone={shareSub === null ? "neutral" : (b.share_of_sessions ?? 0) >= (b.prev_share_of_sessions ?? 0) ? "good" : "bad"}
              title={b.prev_share_of_sessions === null ? undefined : `Previous period: ${fmtWeb(b.prev_share_of_sessions, "percent")}`} />
            {AI_TILES.slice(1).map((k) => {
              const x = t[k];
              if (!x) return null;
              const sub = k === "conversion_rate" ? vsSite(x.current, b.site_conversion_rate) ?? webChange(x).text : webChange(x).text;
              return (
                <Tile key={k} label={x.label} value={fmtWeb(x.current, x.unit, b.currency)} sub={sub}
                  tone={k === "conversion_rate" ? "neutral" : webChange(x).tone}
                  title={[x.previous === null ? null : `Previous period: ${fmtWeb(x.previous, x.unit, b.currency)}`,
                    k === "conversion_rate" && b.site_conversion_rate !== null ? `Whole site: ${fmtWeb(b.site_conversion_rate, "percent")}` : null].filter(Boolean).join(". ") || undefined} />
              );
            })}
          </div>
          <WebTrend b={b} what="AI-referred" />
          <EngineBars b={b} />
          <div role="tablist" aria-label="Breakdowns" className="flex flex-wrap gap-1 text-sm">
            {VIEWS.map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={view === key} onClick={() => setView(key)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 ${view === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
                <TabIcon name={key} />
                By {key === "engines" ? label : label.toLowerCase()}
              </button>
            ))}
          </div>
          <WebBreakdown key={view} rows={b[view]} kind={view} label={VIEWS.find(([k]) => k === view)![1]} currency={b.currency}
            exportName={`${b.name} AI traffic by ${view} ${b.start} to ${b.end}`} total={view === "landing_pages" ? b.landing_pages_total : undefined} />
        </>
      )}
    </div>
  );
}

function TrafficTab() {
  const { me, brand } = useSession();
  const [days, setDays] = useState(28);
  const qs = new URLSearchParams({ days: String(days) });
  if (brand) qs.set("brand_id", brand.id);
  const { data, error, loading } = useApi<AiTraffic>(me ? `/api/v1/ai-visibility/traffic?${qs}` : null, "Could not load AI traffic");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="max-w-4xl flex-1 text-xs text-slate-400">{data?.note}</p>
        <Refreshing on={loading && !!data} label="Loading the new period…" />
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded border border-slate-300 px-2 py-1 text-sm" aria-label="Period">
          <option value={7}>Last 7 days</option>
          <option value={28}>Last 28 days</option>
          <option value={90}>Last 3 months</option>
        </select>
      </div>
      {data && <p className="text-xs text-slate-500">Assistants tracked: {data.engines_tracked.join(", ")}.</p>}
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {!data && !error && loading && <LoadingBlock />}
      <div className={`space-y-8 transition-opacity ${loading && data ? "opacity-60" : ""}`} aria-busy={loading}>
        {data?.brands.map((b) => <TrafficBlock key={b.brand_id} b={b} />)}
      </div>
    </div>
  );
}

type Tab = "traffic" | "answers";

export default function AiVisibilityPage() {
  const { me, brand } = useSession();
  const [tab, setTab] = useState<Tab>("traffic");
  const [picked, setPicked] = useState("");
  if (!me) return null;
  const visible = me.brands.filter((b) => b.permissions.includes("dashboard.view"));
  const brandId = brand?.id ?? (picked || visible[0]?.id || "");
  return (
    <section className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">AI Visibility</h1>
        <p className="text-sm text-slate-500">How AI assistants send you customers, and whether they name and cite you when travellers ask them about eSIMs.</p>
      </div>
      <div role="tablist" className="flex flex-wrap items-end gap-1 border-b border-slate-200 text-sm">
        {([["traffic", "AI traffic"], ["answers", "AI answers"]] as [Tab, string][]).map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`inline-flex items-center gap-1.5 -mb-px border-b-2 px-3 py-1.5 ${tab === key ? "border-slate-900 font-medium" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
            <TabIcon name={key} />
            {label}
          </button>
        ))}
        {tab === "answers" && !brand && visible.length > 1 && (
          <select value={brandId} onChange={(e) => setPicked(e.target.value)} aria-label="Brand" className="mb-1 ml-auto rounded border border-slate-300 px-2 py-1 text-sm">
            {visible.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        )}
      </div>
      {tab === "traffic" ? <TrafficTab />
        : !brandId ? <p className="text-sm text-slate-500">You don&apos;t have access to any brand.</p>
        : <AiAnswers key={brandId} brandId={brandId} />}
    </section>
  );
}
