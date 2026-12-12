"use client";

import { useMemo, useRef, useState } from "react";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import {
  adsChange, channelLabel, chartLines, fmtAds, matches, statusLabel,
  type BrandAds, type Campaign, type Entity, type GoogleAds, type Term,
} from "@/lib/googleAds";
import { useSortable, type Column } from "@/components/SortableTable";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing } from "@/components/Spinner";
import { TabIcon } from "@/components/TabIcon";

const TONE = { good: "text-green-700", bad: "text-red-700", neutral: "text-slate-500" };
const VIEWS = [
  ["overview", "Overview"], ["campaigns", "Campaigns"], ["ad_groups", "Ad groups"], ["keywords", "Keywords"], ["terms", "Search terms"],
] as const;
const METRICS = [["cost", "Spend"], ["conversions", "Conversions"], ["conversions_value", "Conversion value"]] as const;
type Metric = (typeof METRICS)[number][0];
const W = 720;
const H = 140;

function Trend({ b }: { b: BrandAds }) {
  const [metric, setMetric] = useState<Metric>("cost");
  const [hover, setHover] = useState<{ i: number; left: number; top: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const unit = metric === "conversions" ? "count" : "money";
  const cur = useMemo(() => b.daily.map((d) => d[metric]), [b.daily, metric]);
  const prev = useMemo(() => b.previous_daily.map((d) => d[metric]), [b.previous_daily, metric]);
  const { current, previous, max, step } = useMemo(() => chartLines(cur, prev, W, H), [cur, prev]);
  const hasPrev = previous.length > 0;

  function onMove(e: React.MouseEvent<SVGSVGElement>) {
    const svg = e.currentTarget.getBoundingClientRect();
    const outer = box.current?.getBoundingClientRect();
    if (!outer) return;
    const frac = (e.clientX - svg.left) / svg.width;
    const i = Math.max(0, Math.min(b.daily.length - 1, Math.round(frac * (b.daily.length - 1))));
    const x = e.clientX - outer.left;
    // Keep the tooltip beside the pointer, flipping to the left near the right edge.
    setHover({ i, left: x > outer.width - 230 ? x - 224 : x + 14, top: e.clientY - outer.top + 14 });
  }

  const hx = hover === null ? null : hover.i * step;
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
          <span className="flex items-center gap-1"><svg width="22" height="6" aria-hidden><line x1="0" x2="22" y1="3" y2="3" className="stroke-blue-600" strokeWidth="2" /></svg>{b.start} to {b.end}</span>
          {hasPrev && (
            <span className="flex items-center gap-1"><svg width="22" height="6" aria-hidden><line x1="0" x2="22" y1="3" y2="3" className="stroke-slate-500" strokeWidth="2" strokeDasharray="4 3" /></svg>{b.previous_start} to {b.previous_end}</span>
          )}
        </span>
      </div>
      {current.length === 0 ? (
        <p className="py-8 text-center text-sm text-slate-500">No daily data in this period.</p>
      ) : (
        <div className="flex gap-2">
          <div className="flex w-16 flex-col justify-between text-right text-[11px] text-slate-500" style={{ height: H }}>
            <span>{fmtAds(max, unit, b.currency)}</span><span>0</span>
          </div>
          <svg viewBox={`-4 -4 ${W + 8} ${H + 8}`} preserveAspectRatio="none" className="h-36 w-full cursor-crosshair" role="img"
            aria-label={`Google Ads ${metric} per day, this period and the previous one`} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
            <line x1={0} x2={W} y1={H} y2={H} className="stroke-slate-200" vectorEffect="non-scaling-stroke" />
            {previous.map((seg, i) => (
              <polyline key={`p${i}`} points={seg.map((pt) => `${pt.x},${pt.y}`).join(" ")} fill="none" className="stroke-slate-500"
                strokeWidth="2" strokeDasharray="5 4" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
            {current.map((seg, i) => (
              <polyline key={`c${i}`} points={seg.map((pt) => `${pt.x},${pt.y}`).join(" ")} fill="none" className="stroke-blue-600"
                strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
            {hx !== null && <line x1={hx} x2={hx} y1={0} y2={H} className="stroke-slate-400" vectorEffect="non-scaling-stroke" />}
          </svg>
        </div>
      )}
      {hover && hx !== null && (
        <>
          <div role="tooltip" className="pointer-events-none absolute z-10 min-w-48 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg"
            style={{ left: hover.left, top: hover.top }}>
            <p className="flex items-center justify-between gap-3">
              <span className="flex items-center gap-1.5"><span className="inline-block h-0.5 w-4 bg-blue-600" />{b.daily[hover.i]?.date}</span>
              <span className="font-semibold">{fmtAds(cur[hover.i], unit, b.currency)}</span>
            </p>
            {hasPrev && (
              <p className="mt-1 flex items-center justify-between gap-3 text-slate-600">
                <span className="flex items-center gap-1.5"><span className="inline-block w-4 border-t-2 border-dashed border-slate-500" />{b.previous_daily[hover.i]?.date}</span>
                <span className="font-semibold">{fmtAds(prev[hover.i], unit, b.currency)}</span>
              </p>
            )}
            {hasPrev && cur[hover.i] !== null && prev[hover.i] !== null && prev[hover.i] !== 0 && (
              <p className="mt-1 border-t border-slate-100 pt-1 text-slate-500">
                {(((cur[hover.i] as number) - (prev[hover.i] as number)) / (prev[hover.i] as number) * 100).toFixed(1)}% vs previous
              </p>
            )}
          </div>
        </>
      )}
      <div className="mt-1 flex justify-between pl-[4.5rem] text-[11px] text-slate-500"><span>{b.start}</span><span>{b.end}</span></div>
    </div>
  );
}

function Overview({ b }: { b: BrandAds }) {
  const top = b.terms.filter((t) => t.wasted).slice(0, 5);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        {b.totals.map((t) => {
          const c = adsChange(t);
          return (
            <div key={t.key} className="rounded-lg border border-slate-200 bg-white px-3 py-2"
              title={`Previous period: ${fmtAds(t.previous, t.unit, b.currency)}`}>
              <p className="text-xs text-slate-500">{t.label}</p>
              <p className="text-xl font-semibold">{fmtAds(t.current, t.unit, b.currency)}</p>
              <p className={`text-xs ${TONE[c.tone]}`}>{c.text}</p>
            </div>
          );
        })}
      </div>
      <Trend b={b} />
      {b.wasted_spend !== null && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
          <p className="font-medium text-amber-900">
            {fmtAds(b.wasted_spend, "money", b.currency)} spent on search terms with no conversions
          </p>
          <p className="text-xs text-amber-800">
            Terms not already excluded. Review them under Search terms before adding negatives; a term with few clicks may simply need more time.
          </p>
          {top.length > 0 && (
            <ul className="mt-2 space-y-0.5 text-xs text-amber-900">
              {top.map((t) => <li key={t.search_term}>{t.search_term}: {fmtAds(t.cost, "money", b.currency)}, {t.clicks} clicks</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function campaignColumns(b: BrandAds): Column<Campaign>[] {
  return [
    { key: "name", label: "Campaign", value: (c) => c.name, className: "px-3 py-2" },
    { key: "channel", label: "Type", value: (c) => channelLabel(c.channel) },
    { key: "status", label: "Status", value: (c) => statusLabel(c.status) },
    { key: "cost", label: `Spend (${b.currency ?? "?"})`, value: (c) => c.cost, className: "text-right" },
    { key: "clicks", label: "Clicks", value: (c) => c.clicks, className: "text-right" },
    { key: "conversions", label: "Conv.", value: (c) => c.conversions, className: "text-right" },
    { key: "cpa", label: "Cost / conv.", value: (c) => c.cpa, first: "asc", className: "text-right" },
    { key: "roas", label: "ROAS", value: (c) => c.roas, className: "text-right" },
    { key: "prev_roas", label: "ROAS before", value: (c) => c.prev_roas, className: "px-3 text-right" },
  ];
}

function SearchBox({ value, onChange, label, shown, total, children }: { value: string; onChange: (v: string) => void; label: string; shown: number; total: number; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={label}
        className="w-72 rounded border border-slate-300 px-2 py-1" aria-label={label} />
      <span className="text-xs text-slate-500">{shown === total ? `${total} shown` : `${shown} of ${total} shown`}</span>
      {children}
    </div>
  );
}

function Campaigns({ b }: { b: BrandAds }) {
  const [text, setText] = useState("");
  const cols = useMemo(() => campaignColumns(b), [b]);
  const rows = useMemo(() => b.campaigns.filter((c) => matches(text, c.name, c.channel && channelLabel(c.channel))), [b.campaigns, text]);
  const { page, pager, header, exportButton } = useSortable(rows, cols);
  if (b.campaigns.length === 0) return <p className="text-sm text-slate-500">No campaign spend in this period.</p>;
  return (
    <div className="space-y-2">
    <SearchBox value={text} onChange={setText} label="Search campaigns" shown={rows.length} total={b.campaigns.length}>
      {exportButton(`${b.name} Google Ads campaigns ${b.start} to ${b.end}`)}
    </SearchBox>
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-sm [&_td]:whitespace-nowrap [&_td]:px-2 [&_th]:whitespace-nowrap [&_th]:px-2">
        <thead className="bg-slate-50 text-left text-xs text-slate-500">
          <tr>{cols.map((c) => header(c))}</tr>
        </thead>
        <tbody>
          {page.map((c) => (
            <tr key={c.campaign_id} className="border-t border-slate-100">
              <td className="px-3 py-1.5">{c.name ?? c.campaign_id}</td>
              <td>{channelLabel(c.channel)}</td>
              <td className={c.status === "ENABLED" ? "" : "text-slate-400"}>{statusLabel(c.status)}</td>
              <td className="text-right">{fmtAds(c.cost, "money")}</td>
              <td className="text-right">{fmtAds(c.clicks, "count")}</td>
              <td className="text-right">{fmtAds(c.conversions, "count")}</td>
              <td className="text-right">{fmtAds(c.cpa, "money")}</td>
              <td className={`text-right ${c.roas !== null && c.roas < 1 ? "text-red-700" : ""}`}>{fmtAds(c.roas, "ratio")}</td>
              <td className="px-3 text-right text-slate-500">{fmtAds(c.prev_roas, "ratio")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    {pager}
    </div>
  );
}

type Kind = "ad_groups" | "keywords";

function entityColumns(kind: Kind, b: BrandAds): Column<Entity>[] {
  const kw = kind === "keywords";
  return [
    { key: "name", label: kw ? "Keyword" : "Ad group", value: (e) => e.name, className: "px-3 py-2" },
    ...(kw
      ? [
          { key: "match", label: "Match", value: (e: Entity) => statusLabel(e.match_type) },
          { key: "qs", label: "Quality", value: (e: Entity) => e.quality_score, className: "text-right" },
          { key: "ad_group", label: "Ad group", value: (e: Entity) => e.ad_group },
        ]
      : []),
    { key: "campaign", label: "Campaign", value: (e) => e.campaign },
    { key: "status", label: "Status", value: (e) => statusLabel(e.status) },
    { key: "cost", label: `Spend (${b.currency ?? "?"})`, value: (e) => e.cost, className: "text-right" },
    { key: "clicks", label: "Clicks", value: (e) => e.clicks, className: "text-right" },
    { key: "ctr", label: "CTR", value: (e) => e.ctr, className: "text-right" },
    { key: "cpc", label: "CPC", value: (e) => e.cpc, first: "asc", className: "text-right" },
    { key: "conversions", label: "Conv.", value: (e) => e.conversions, className: "text-right" },
    { key: "cpa", label: "Cost / conv.", value: (e) => e.cpa, first: "asc", className: "text-right" },
    { key: "roas", label: "ROAS", value: (e) => e.roas, className: "text-right" },
    { key: "prev_roas", label: "ROAS before", value: (e) => e.prev_roas, className: "px-3 text-right" },
  ];
}

function EntityTable({ b, kind }: { b: BrandAds; kind: Kind }) {
  const [text, setText] = useState("");
  const all = b[kind];
  const kw = kind === "keywords";
  const cols = useMemo(() => entityColumns(kind, b), [kind, b]);
  const rows = useMemo(() => all.filter((e) => matches(text, e.name, e.campaign, e.ad_group)), [all, text]);
  const { page, pager, header, exportButton } = useSortable(rows, cols);
  if (all.length === 0) return <p className="text-sm text-slate-500">No {kw ? "keyword" : "ad group"} data in this period.</p>;
  return (
    <div className="space-y-2">
      <SearchBox value={text} onChange={setText} label={kw ? "Search keywords, ad groups or campaigns" : "Search ad groups or campaigns"}
        shown={rows.length} total={all.length}>
        {exportButton(`${b.name} Google Ads ${kw ? "keywords" : "ad groups"} ${b.start} to ${b.end}`)}
      </SearchBox>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm [&_td]:whitespace-nowrap [&_td]:px-2 [&_th]:whitespace-nowrap [&_th]:px-2">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>{cols.map((c) => header(c))}</tr>
          </thead>
          <tbody>
            {page.map((e) => (
              <tr key={e.id} className="border-t border-slate-100">
                <td className="px-3 py-1.5">{e.name ?? <span className="text-slate-400" title="Removed more than 14 days ago">(removed)</span>}</td>
                {kw && <td className="text-slate-600">{statusLabel(e.match_type)}</td>}
                {kw && (
                  <td className={`text-right ${e.quality_score !== null && e.quality_score <= 4 ? "text-red-700" : ""}`}
                    title="Google Ads quality score, 1 to 10">{e.quality_score ?? "—"}</td>
                )}
                {kw && <td className="text-slate-600">{e.ad_group ?? "—"}</td>}
                <td className="text-slate-600">{e.campaign ?? "—"}</td>
                <td className={e.status === "ENABLED" ? "" : "text-slate-400"}>{statusLabel(e.status)}</td>
                <td className="text-right">{fmtAds(e.cost, "money")}</td>
                <td className="text-right">{fmtAds(e.clicks, "count")}</td>
                <td className="text-right">{fmtAds(e.ctr, "percent")}</td>
                <td className="text-right">{fmtAds(e.cpc, "money")}</td>
                <td className="text-right">{fmtAds(e.conversions, "count")}</td>
                <td className="text-right">{fmtAds(e.cpa, "money")}</td>
                <td className={`text-right ${e.roas !== null && e.roas < 1 ? "text-red-700" : ""}`}>{fmtAds(e.roas, "ratio")}</td>
                <td className="px-3 text-right text-slate-500">{fmtAds(e.prev_roas, "ratio")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

const TERM_COLUMNS: Column<Term>[] = [
  { key: "term", label: "Search term", value: (t) => t.search_term, className: "px-3 py-2" },
  { key: "campaign", label: "Campaign", value: (t) => t.campaign },
  { key: "status", label: "Keyword status", value: (t) => statusLabel(t.status) },
  { key: "cost", label: "Spend", value: (t) => t.cost, className: "text-right" },
  { key: "clicks", label: "Clicks", value: (t) => t.clicks, className: "text-right" },
  { key: "conversions", label: "Conv.", value: (t) => t.conversions, className: "text-right" },
  { key: "cpa", label: "Cost / conv.", value: (t) => t.cpa, first: "asc", className: "px-3 text-right" },
];

function Terms({ b }: { b: BrandAds }) {
  const [onlyWasted, setOnlyWasted] = useState(false);
  const [text, setText] = useState("");
  const rows = useMemo(
    () => b.terms.filter((t) => (!onlyWasted || t.wasted) && t.search_term.toLowerCase().includes(text.trim().toLowerCase())),
    [b.terms, onlyWasted, text],
  );
  const { sorted, page, pager, header, exportButton } = useSortable(rows, TERM_COLUMNS);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search terms"
          className="rounded border border-slate-300 px-2 py-1" aria-label="Filter search terms" />
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={onlyWasted} onChange={(e) => setOnlyWasted(e.target.checked)} /> Only spend with no conversions
        </label>
        <span className="text-xs text-slate-500">
          {sorted.length} shown · top {b.terms.length} of {b.terms_total} terms by spend
        </span>
        {exportButton(`${b.name} Google Ads search terms ${b.start} to ${b.end}`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm [&_td]:whitespace-nowrap [&_td]:px-2 [&_th]:whitespace-nowrap [&_th]:px-2">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>{TERM_COLUMNS.map((c) => header(c))}</tr>
          </thead>
          <tbody>
            {page.map((t) => (
              <tr key={t.search_term} className={`border-t border-slate-100 ${t.wasted ? "bg-amber-50/60" : ""}`}>
                <td className="px-3 py-1.5">{t.search_term}</td>
                <td className="text-slate-600">{t.campaign ?? "—"}</td>
                <td className="text-slate-600">{statusLabel(t.status)}</td>
                <td className="text-right">{fmtAds(t.cost, "money", b.currency)}</td>
                <td className="text-right">{fmtAds(t.clicks, "count")}</td>
                <td className="text-right">{fmtAds(t.conversions, "count")}</td>
                <td className="px-3 text-right">{fmtAds(t.cpa, "money", b.currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

function BrandBlock({ b }: { b: BrandAds }) {
  const [view, setView] = useState<(typeof VIEWS)[number][0]>("overview");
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
          No Google Ads data for {b.name} in the warehouse yet.
        </p>
      ) : (
        <>
          <div role="tablist" aria-label="Google Ads views" className="flex flex-wrap gap-1 text-sm">
            {VIEWS.map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={view === key} onClick={() => setView(key)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 ${view === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
                <TabIcon name={key} />
                {label}
              </button>
            ))}
          </div>
          {view === "overview" && <Overview b={b} />}
          {view === "campaigns" && <Campaigns b={b} />}
          {view === "ad_groups" && <EntityTable b={b} kind="ad_groups" />}
          {view === "keywords" && <EntityTable b={b} kind="keywords" />}
          {view === "terms" && <Terms b={b} />}
        </>
      )}
    </div>
  );
}

export default function GoogleAdsTab({ days }: { days: number }) {
  const { me, brand } = useSession();

  const qs = new URLSearchParams({ days: String(days) });
  if (brand) qs.set("brand_id", brand.id);
  const { data, error, loading } = useApi<GoogleAds>(me ? `/api/v1/google-ads?${qs}` : null, "Could not load Google Ads data");

  return (
    <div className="space-y-4">
      {data && <p className="max-w-4xl text-xs text-slate-400">{data.note}</p>}
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {!data && !error && loading && <LoadingBlock />}
      <Refreshing on={loading && !!data} label="Loading the new period…" />
      <div className={`space-y-6 transition-opacity ${loading && data ? "opacity-60" : ""}`} aria-busy={loading}>
        {data?.brands.map((b) => <BrandBlock key={b.brand_id} b={b} />)}
      </div>
    </div>
  );
}
