"use client";

import { useMemo, useRef, useState } from "react";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import { matches } from "@/lib/googleAds";
import { fmtWeb, webChange } from "@/lib/website";
import {
  SERIES, trackedTone,
  type BrandRecon, type Ga4Channel, type ReconTotal, type Reconciliation, type SalesChannel,
} from "@/lib/reconciliation";
import { useSortable, type Column } from "@/components/SortableTable";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing } from "@/components/Spinner";
import { TabIcon } from "@/components/TabIcon";

const TONE = { good: "text-green-700", bad: "text-red-700", neutral: "text-slate-500" };
const VIEWS = [["overview", "Overview"], ["sales", "Shopify sales channels"], ["ga4", "GA4 channels"]] as const;
type View = (typeof VIEWS)[number][0];
const W = 720;
const H = 160;

function fmt(t: Pick<ReconTotal, "unit">, v: number | null | undefined, currency: string | null) {
  if (t.unit === "ratio") return v === null || v === undefined ? "—" : `${v.toFixed(2)}×`;
  return fmtWeb(v, t.unit, currency);
}

function Trend({ b }: { b: BrandRecon }) {
  const [measure, setMeasure] = useState<"orders" | "revenue">("orders");
  const [hover, setHover] = useState<{ i: number; left: number; top: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const series = SERIES[measure];
  const unit = measure === "orders" ? "count" : "money";
  const n = b.daily.length;
  const step = n > 1 ? W / (n - 1) : 0;
  const max = useMemo(
    () => Math.max(0, ...b.daily.flatMap((d) => series.map((s) => d[s.key] as number | null)).filter((v): v is number => v !== null)),
    [b.daily, series],
  );
  const lines = useMemo(() => series.map((s) => {
    const segs: string[][] = [];
    let seg: string[] = [];
    b.daily.forEach((d, i) => {
      const v = d[s.key] as number | null;
      if (v === null) { if (seg.length) segs.push(seg); seg = []; return; }
      seg.push(`${i * step},${H - (max ? (v / max) * H : 0)}`);
    });
    if (seg.length) segs.push(seg);
    return { ...s, segs };
  }), [b.daily, series, step, max]);

  function onMove(e: React.MouseEvent<SVGSVGElement>) {
    const svg = e.currentTarget.getBoundingClientRect();
    const outer = box.current?.getBoundingClientRect();
    if (!outer) return;
    const i = Math.max(0, Math.min(n - 1, Math.round(((e.clientX - svg.left) / svg.width) * (n - 1))));
    const x = e.clientX - outer.left;
    setHover({ i, left: x > outer.width - 260 ? x - 254 : x + 14, top: e.clientY - outer.top + 14 });
  }
  const d = hover ? b.daily[hover.i] : null;
  return (
    <div ref={box} className="relative rounded-lg border border-slate-200 bg-white p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        {(["orders", "revenue"] as const).map((m) => (
          <button key={m} type="button" onClick={() => setMeasure(m)}
            className={`rounded border px-2 py-0.5 ${measure === m ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
            {m === "orders" ? "Orders" : "Revenue"}
          </button>
        ))}
        <span className="ml-auto flex flex-wrap items-center gap-3 text-xs text-slate-600">
          {series.map((s) => (
            <span key={s.key} className="flex items-center gap-1">
              <svg width="18" height="6" aria-hidden><line x1="0" x2="18" y1="3" y2="3" style={{ stroke: s.color }} strokeWidth="2" /></svg>{s.label}
            </span>
          ))}
        </span>
      </div>
      <div className="flex gap-2">
        <div className="flex w-16 flex-col justify-between text-right text-[11px] text-slate-500" style={{ height: H }}>
          <span>{fmtWeb(max, unit, b.currency)}</span><span>0</span>
        </div>
        <svg viewBox={`-4 -4 ${W + 8} ${H + 8}`} preserveAspectRatio="none" className="h-40 w-full cursor-crosshair" role="img"
          aria-label={`Shopify, GA4 and Google Ads ${measure} per day`} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
          <line x1={0} x2={W} y1={H} y2={H} className="stroke-slate-200" vectorEffect="non-scaling-stroke" />
          {lines.map((l) => l.segs.map((seg, i) => (
            <polyline key={`${l.key}${i}`} points={seg.join(" ")} fill="none" style={{ stroke: l.color }} strokeWidth="2"
              strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          )))}
          {hover && <line x1={hover.i * step} x2={hover.i * step} y1={0} y2={H} className="stroke-slate-400" vectorEffect="non-scaling-stroke" />}
        </svg>
      </div>
      {hover && d && (
        <div role="tooltip" className="pointer-events-none absolute z-10 min-w-60 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg"
          style={{ left: hover.left, top: hover.top }}>
          <p className="mb-1 font-medium text-slate-700">{d.date}</p>
          {series.map((s) => (
            <p key={s.key} className="flex items-center justify-between gap-4">
              <span className="flex items-center gap-1.5"><span className="inline-block h-0.5 w-4" style={{ background: s.color }} />{s.label}</span>
              <span className="font-semibold">{fmtWeb(d[s.key] as number | null, unit, b.currency)}</span>
            </p>
          ))}
          {measure === "orders" && d.shopify_orders !== null && d.matched_orders !== null && d.shopify_orders > 0 && (
            <p className="mt-1 border-t border-slate-100 pt-1 text-slate-500">
              {fmtWeb(d.matched_orders / d.shopify_orders, "percent")} of Shopify orders tracked in GA4
            </p>
          )}
        </div>
      )}
      <div className="mt-1 flex justify-between pl-[4.5rem] text-[11px] text-slate-500"><span>{b.start}</span><span>{b.end}</span></div>
    </div>
  );
}

function Overview({ b }: { b: BrandRecon }) {
  const web = b.sales_channels.find((c) => c.key === "web");
  const untracked = b.sales_channels.filter((c) => c.key !== "web" && c.key !== "(not in Shopify)" && c.orders > 0 && (c.tracked_rate ?? 0) < 0.5);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-5">
        {b.totals.map((t) => {
          const c = webChange(t);
          const tone = t.key === "tracked_rate" ? TONE[trackedTone(t.current)] : "";
          return (
            <div key={t.key} className="rounded-lg border border-slate-200 bg-white px-3 py-2"
              title={t.previous === null ? undefined : `Previous period: ${fmt(t, t.previous, b.currency)}`}>
              <p className="text-xs text-slate-500">{t.label}</p>
              <p className={`text-xl font-semibold ${tone}`}>{fmt(t, t.current, b.currency)}</p>
              <p className={`text-xs ${TONE[c.tone]}`}>{t.change === null && t.previous === null && ["missed", "ga4_only"].includes(t.key) ? " " : c.text}</p>
            </div>
          );
        })}
      </div>
      <Trend b={b} />
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
          <p className="font-medium">Online store tracking</p>
          {web ? (
            <p className="mt-1 text-slate-700">
              GA4 recorded <span className={`font-semibold ${TONE[trackedTone(web.tracked_rate)]}`}>{fmtWeb(web.tracked_rate, "percent")}</span> of
              {" "}{fmtWeb(web.orders, "count", b.currency)} online-store orders; {fmtWeb(web.missed, "count", b.currency)} were never seen by GA4
              (ad blockers, cookie consent, or checkouts that skip the tag).
            </p>
          ) : <p className="mt-1 text-slate-500">No online-store orders in this period.</p>}
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
          <p className="font-medium">Sales GA4 cannot see</p>
          {untracked.length ? (
            <ul className="mt-1 space-y-0.5 text-slate-700">
              {untracked.map((c) => (
                <li key={c.key}>{c.label}: {fmtWeb(c.orders, "count", b.currency)} orders, {fmtWeb(c.revenue, "money", b.currency)} ({fmtWeb(c.share, "percent")} of orders)</li>
              ))}
            </ul>
          ) : <p className="mt-1 text-slate-500">Every sales channel with orders reports to GA4.</p>}
          <p className="mt-1 text-xs text-slate-500">These orders are real sales but never appear in GA4 or Google Ads reporting.</p>
        </div>
      </div>
    </div>
  );
}

function salesColumns(b: BrandRecon): Column<SalesChannel>[] {
  return [
    { key: "label", label: "Sales channel", value: (c) => c.label, className: "px-3 py-2" },
    { key: "source", label: "Shopify source", value: (c) => c.key },
    { key: "orders", label: "Orders", value: (c) => c.orders, className: "text-right" },
    { key: "share", label: "Share", value: (c) => c.share, className: "text-right" },
    { key: "revenue", label: `Revenue (${b.currency ?? "?"})`, value: (c) => c.revenue, className: "text-right" },
    { key: "matched", label: "In GA4", value: (c) => c.matched, className: "text-right" },
    { key: "rate", label: "Tracked", value: (c) => c.tracked_rate, className: "text-right" },
    { key: "prev_rate", label: "Tracked before", value: (c) => c.prev_tracked_rate, className: "text-right" },
    { key: "missed", label: "Not in GA4", value: (c) => c.missed, className: "text-right" },
    { key: "ga4_only", label: "GA4 only", value: (c) => c.ga4_only, className: "px-3 text-right" },
  ];
}

function ga4Columns(b: BrandRecon): Column<Ga4Channel>[] {
  return [
    { key: "key", label: "GA4 channel", value: (c) => c.key, className: "px-3 py-2" },
    { key: "paid", label: "Google paid", value: (c) => (c.paid ? "yes" : "") },
    { key: "purchases", label: "GA4 purchases", value: (c) => c.purchases, className: "text-right" },
    { key: "prev", label: "Before", value: (c) => c.prev_purchases, className: "text-right" },
    { key: "matched", label: "Matched to Shopify", value: (c) => c.matched, className: "text-right" },
    { key: "shopify_revenue", label: `Shopify revenue (${b.currency ?? "?"})`, value: (c) => c.shopify_revenue, className: "text-right" },
    { key: "ga4_revenue", label: `GA4 revenue (${b.currency ?? "?"})`, value: (c) => c.ga4_revenue, className: "px-3 text-right" },
  ];
}

function Table<T extends { key: string }>({ b, rows, cols, name, search, render }: {
  b: BrandRecon; rows: T[]; cols: Column<T>[]; name: string; search: (r: T) => (string | null)[]; render: (r: T) => React.ReactNode;
}) {
  const [text, setText] = useState("");
  const shown = useMemo(() => rows.filter((r) => matches(text, ...search(r))), [rows, text, search]);
  const { page, pager, header, exportButton } = useSortable(shown, cols);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder={`Search ${name.toLowerCase()}`}
          className="w-72 rounded border border-slate-300 px-2 py-1" aria-label={`Search ${name.toLowerCase()}`} />
        <span className="text-xs text-slate-500">{shown.length === rows.length ? `${rows.length} shown` : `${shown.length} of ${rows.length} shown`}</span>
        {exportButton(`${b.name} ${name} ${b.start} to ${b.end}`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm [&_td]:whitespace-nowrap [&_td]:px-2 [&_th]:whitespace-nowrap [&_th]:px-2">
          <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>{cols.map((c) => header(c))}</tr></thead>
          <tbody>{page.map(render)}</tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

const salesSearch = (c: SalesChannel) => [c.label, c.key];
const ga4Search = (c: Ga4Channel) => [c.key];

function BrandBlock({ b }: { b: BrandRecon }) {
  const [view, setView] = useState<View>("overview");
  const sc = useMemo(() => salesColumns(b), [b]);
  const gc = useMemo(() => ga4Columns(b), [b]);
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
            {b.compared ? `, compared with ${b.previous_start} to ${b.previous_end}` : ` (Shopify orders loaded from ${b.shopify_from}, so no full earlier period to compare)`}
          </span>
        )}
      </div>
      {b.unconverted_orders > 0 && (
        <p className="text-xs text-amber-700">{b.unconverted_orders} orders in another currency had no exchange rate yet and are counted without revenue.</p>
      )}
      {b.totals.length === 0 ? (
        <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
          Not enough Shopify and GA4 data for {b.name} in the warehouse yet.
        </p>
      ) : (
        <>
          <div role="tablist" aria-label="Reconciliation views" className="flex flex-wrap gap-1 text-sm">
            {VIEWS.map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={view === key} onClick={() => setView(key)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 ${view === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
                <TabIcon name={key} />
                {label}
              </button>
            ))}
          </div>
          {view === "overview" && <Overview b={b} />}
          {view === "sales" && (
            <Table b={b} rows={b.sales_channels} cols={sc} name="Sales channels" search={salesSearch} render={(c) => (
              <tr key={c.key} className="border-t border-slate-100">
                <td className="px-3 py-1.5">{c.label}</td>
                <td className="text-xs text-slate-500">{c.key}</td>
                <td className="text-right">{fmtWeb(c.orders, "count", b.currency)}</td>
                <td className="text-right text-slate-600">{fmtWeb(c.share, "percent")}</td>
                <td className="text-right">{fmtWeb(c.revenue, "money", b.currency)}</td>
                <td className="text-right">{fmtWeb(c.matched, "count", b.currency)}</td>
                <td className={`text-right ${TONE[trackedTone(c.tracked_rate)]}`}>{fmtWeb(c.tracked_rate, "percent")}</td>
                <td className="text-right text-slate-500">{fmtWeb(c.prev_tracked_rate, "percent")}</td>
                <td className="text-right">{fmtWeb(c.missed, "count", b.currency)}</td>
                <td className="px-3 text-right">{fmtWeb(c.ga4_only, "count", b.currency)}</td>
              </tr>
            )} />
          )}
          {view === "ga4" && (
            <Table b={b} rows={b.ga4_channels} cols={gc} name="GA4 channels" search={ga4Search} render={(c) => (
              <tr key={c.key} className="border-t border-slate-100">
                <td className="px-3 py-1.5">{c.key}</td>
                <td>{c.paid ? <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-xs text-emerald-800">Google paid</span> : ""}</td>
                <td className="text-right">{fmtWeb(c.purchases, "count", b.currency)}</td>
                <td className="text-right text-slate-500">{fmtWeb(c.prev_purchases, "count", b.currency)}</td>
                <td className="text-right">{fmtWeb(c.matched, "count", b.currency)}</td>
                <td className="text-right">{fmtWeb(c.shopify_revenue, "money", b.currency)}</td>
                <td className="px-3 text-right">{fmtWeb(c.ga4_revenue, "money", b.currency)}</td>
              </tr>
            )} />
          )}
        </>
      )}
    </div>
  );
}

export default function ConversionPage() {
  const { me, brand } = useSession();
  const [days, setDays] = useState(28);

  const qs = new URLSearchParams({ days: String(days) });
  if (brand) qs.set("brand_id", brand.id);
  const { data, error, loading } = useApi<Reconciliation>(me ? `/api/v1/reconciliation?${qs}` : null, "Could not load the reconciliation");

  if (!me) return null;
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2 border-b border-slate-200 pb-2">
        <div>
          <h1 className="text-2xl font-semibold">Conversion Intelligence</h1>
          <p className="text-sm text-slate-500">Shopify orders vs GA4 purchases vs Google Ads conversions</p>
        </div>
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
