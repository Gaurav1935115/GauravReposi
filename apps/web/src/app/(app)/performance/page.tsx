"use client";

import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import {
  filterIssueProducts, issueLabel, STATUS_HELP, STATUS_LABEL,
  type BrandMerchant, type Issue, type IssueProduct, type MerchantCenter, type Offer, type ProductStatus,
} from "@/lib/merchantCenter";
import { useSortable, type Column } from "@/components/SortableTable";
import { changeText, chartPoints, fmt, signed, shortUrl, type Day } from "@/lib/searchConsole";
import { useSession } from "@/lib/session";
import GoogleAdsTab from "./GoogleAdsTab";

const TONE = { good: "text-green-700", bad: "text-red-700", neutral: "text-slate-500" };
const STATUS_TONE: Record<ProductStatus, string> = {
  approved: "bg-green-50 text-green-800",
  limited: "bg-amber-50 text-amber-800",
  disapproved: "bg-red-50 text-red-800",
  pending: "bg-blue-50 text-blue-800",
  not_listed: "bg-slate-100 text-slate-600",
};
const BAR: Record<ProductStatus, string> = {
  approved: "bg-green-500", limited: "bg-amber-400", disapproved: "bg-red-500", pending: "bg-blue-400", not_listed: "bg-slate-300",
};
const ORDER: ProductStatus[] = ["approved", "limited", "disapproved", "pending", "not_listed"];
const VIEWS = [["overview", "Overview"], ["issues", "Issues"], ["products", "Products with issues"], ["performance", "Top products"]] as const;
const W = 720;
const H = 140;

function Pill({ s }: { s: ProductStatus | null }) {
  if (!s) return <span className="text-slate-400">—</span>;
  return <span className={`rounded px-1.5 py-0.5 text-xs ${STATUS_TONE[s]}`} title={STATUS_HELP[s]}>{STATUS_LABEL[s]}</span>;
}

function Trend({ b }: { b: BrandMerchant }) {
  const [metric, setMetric] = useState<"clicks" | "impressions">("clicks");
  const [hover, setHover] = useState<number | null>(null);
  const days: Day[] = useMemo(() => b.daily.map((d) => ({ ...d, ctr: null, position: null })), [b.daily]);
  const { segments, max } = useMemo(() => chartPoints(days, metric, W, H), [days, metric]);
  const points = segments.flat();
  const hp = hover === null ? null : points.find((p) => p.day.date === days[hover]?.date) ?? null;
  const step = days.length > 1 ? W / (days.length - 1) : W;
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        {(["clicks", "impressions"] as const).map((m) => (
          <button key={m} type="button" onClick={() => setMetric(m)}
            className={`rounded border px-2 py-0.5 ${metric === m ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
            {m === "clicks" ? "Shopping clicks" : "Shopping impressions"}
          </button>
        ))}
        <span className="ml-auto text-xs text-slate-500">
          {hp ? `${hp.day.date}: ${fmt(hp.value, "count")}` : "Hover the chart for daily values"}
        </span>
      </div>
      {points.length === 0 ? (
        <p className="py-8 text-center text-sm text-slate-500">No daily data in this period.</p>
      ) : (
        <div className="flex gap-2">
          <div className="flex w-14 flex-col justify-between text-right text-[11px] text-slate-500" style={{ height: H }}>
            <span>{fmt(max, "count")}</span><span>0</span>
          </div>
          <svg viewBox={`-4 -4 ${W + 8} ${H + 8}`} preserveAspectRatio="none" className="h-36 w-full" role="img"
            aria-label={`Shopping ${metric} per day`} onMouseLeave={() => setHover(null)}>
            <line x1={0} x2={W} y1={H} y2={H} stroke="#e2e8f0" vectorEffect="non-scaling-stroke" />
            {segments.map((seg, i) => (
              <polyline key={i} points={seg.map((p) => `${p.x},${p.y}`).join(" ")} fill="none" stroke="#2563eb"
                strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
            {segments.filter((s) => s.length === 1).map((s) => (
              <line key={s[0].day.date} x1={s[0].x} x2={s[0].x} y1={s[0].y} y2={H} stroke="#2563eb" strokeWidth="2" vectorEffect="non-scaling-stroke" />
            ))}
            {hp && <line x1={hp.x} x2={hp.x} y1={0} y2={H} stroke="#94a3b8" strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />}
            {days.map((d, i) => (
              <rect key={d.date} x={i * step - step / 2} y={-4} width={step} height={H + 8} fill="transparent" onMouseEnter={() => setHover(i)} />
            ))}
          </svg>
        </div>
      )}
      <div className="mt-1 flex justify-between pl-16 text-[11px] text-slate-500"><span>{b.start}</span><span>{b.end}</span></div>
    </div>
  );
}

function Overview({ b }: { b: BrandMerchant }) {
  const f = b.feed;
  return (
    <div className="space-y-4">
      {f && (
        <>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
              <p className="text-xs text-slate-500">Products in Merchant Center</p>
              <p className="text-xl font-semibold">{fmt(f.products, "count")}</p>
              <p className="text-xs text-slate-500">{fmt(f.offers, "count")} offer ids · {fmt(f.in_stock, "count")} in stock</p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white px-3 py-2" title="Approved ÷ products sent to Shopping">
              <p className="text-xs text-slate-500">Fully approved</p>
              <p className="text-xl font-semibold">{fmt(f.approval_rate, "percent")}</p>
              <p className="text-xs text-slate-500">of products sent to Shopping</p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
              <p className="text-xs text-slate-500">Disapproved or limited</p>
              <p className={`text-xl font-semibold ${f.by_status.disapproved + f.by_status.limited ? "text-red-700" : ""}`}>
                {fmt(f.by_status.disapproved + f.by_status.limited, "count")}
              </p>
              <p className="text-xs text-slate-500">{fmt(f.by_status.pending, "count")} pending review</p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
              <p className="text-xs text-slate-500">Issues to fix</p>
              <p className="text-xl font-semibold">{b.issues.filter((i) => i.servability === "disapproved").length}</p>
              <p className="text-xs text-slate-500">{b.issues.filter((i) => i.servability !== "disapproved").length} warnings</p>
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-3">
            <p className="mb-2 text-xs text-slate-500">Product status (snapshot {f.snapshot_date})</p>
            <div className="flex h-3 gap-0.5 overflow-hidden rounded">
              {ORDER.filter((s) => f.by_status[s] > 0).map((s) => (
                <div key={s} className={BAR[s]}
                  style={{ width: `${(100 * f.by_status[s]) / f.products}%`, minWidth: 3 }} title={`${STATUS_LABEL[s]}: ${f.by_status[s]}`} />
              ))}
            </div>
            <div className="mt-2 flex flex-wrap gap-3 text-xs">
              {ORDER.map((s) => (
                <span key={s} className="flex items-center gap-1" title={STATUS_HELP[s]}>
                  <Pill s={s} /> {fmt(f.by_status[s], "count")}
                </span>
              ))}
            </div>
          </div>
        </>
      )}
      {b.totals.length > 0 ? (
        <>
          <div className="grid grid-cols-3 gap-2">
            {b.totals.map((t) => {
              const c = changeText(t);
              return (
                <div key={t.key} className="rounded-lg border border-slate-200 bg-white px-3 py-2" title={`Previous period: ${fmt(t.previous, t.unit)}`}>
                  <p className="text-xs text-slate-500">{t.label}</p>
                  <p className="text-xl font-semibold">{fmt(t.current, t.unit)}</p>
                  <p className={`text-xs ${TONE[c.tone]}`}>{c.text}</p>
                </div>
              );
            })}
          </div>
          <Trend b={b} />
        </>
      ) : (
        <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
          No Shopping performance has been exported for {b.name} yet.
        </p>
      )}
    </div>
  );
}

const ISSUE_COLUMNS: Column<Issue>[] = [
  { key: "issue", label: "Issue", value: (i) => issueLabel(i), className: "px-3 py-2" },
  { key: "effect", label: "Effect", value: (i) => (i.servability === "disapproved" ? 0 : 1), first: "asc",
    exportValue: (i) => (i.servability === "disapproved" ? "Stops showing" : "Warning") },
  { key: "attribute", label: "Attribute", value: (i) => i.attribute },
  { key: "products", label: "Products", value: (i) => i.products, className: "text-right" },
  { key: "offers", label: "Offer ids", value: (i) => i.offers, className: "text-right" },
  { key: "fix", label: "How to fix", className: "px-3", exportValue: (i) => i.documentation },
];

function Issues({ b, onPick }: { b: BrandMerchant; onPick: (code: string) => void }) {
  const { sorted, header, exportButton } = useSortable(b.issues, ISSUE_COLUMNS);
  return (
    <div className="space-y-2">
    <div className="flex justify-end">{exportButton(`${b.name} Merchant Center issues`)}</div>
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-50 text-xs text-slate-500">
          <tr>{ISSUE_COLUMNS.map((c) => header(c))}</tr>
        </thead>
        <tbody>
          {sorted.map((i) => (
            <tr key={`${i.code}|${i.servability}`} className="border-t border-slate-100 align-top">
              <td className="px-3 py-1.5">
                <button type="button" className="text-left text-blue-700 underline" onClick={() => onPick(i.code)} title={i.code}>{issueLabel(i)}</button>
              </td>
              <td>{i.servability === "disapproved"
                ? <span className="rounded bg-red-50 px-1.5 py-0.5 text-xs text-red-800">Stops showing</span>
                : <span className="rounded bg-amber-50 px-1.5 py-0.5 text-xs text-amber-800">Warning</span>}</td>
              <td className="text-xs text-slate-600">{i.attribute || "—"}</td>
              <td className="text-right">{fmt(i.products, "count")}</td>
              <td className="text-right">{fmt(i.offers, "count")}</td>
              <td className="px-3 text-xs">
                {i.documentation ? <a href={i.documentation} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline">Google help</a> : "—"}
              </td>
            </tr>
          ))}
          {b.issues.length === 0 && <tr><td colSpan={6} className="px-3 py-3 text-slate-500">No item issues in the latest snapshot.</td></tr>}
        </tbody>
      </table>
    </div>
    </div>
  );
}

const STATUS_RANK: Record<string, number> = { disapproved: 0, limited: 1, pending: 2, not_listed: 3, approved: 4 };
const PRODUCT_COLUMNS: Column<IssueProduct>[] = [
  { key: "title", label: "Product", value: (p) => p.title, className: "px-3 py-2" },
  { key: "offer", label: "Offer id", value: (p) => p.offer_id },
  { key: "lang", label: "Language / label", value: (p) => p.product_id.split(":").slice(1, 3).join("/") },
  { key: "status", label: "Status", value: (p) => (p.status ? STATUS_RANK[p.status] : null), first: "asc",
    exportValue: (p) => (p.status ? STATUS_LABEL[p.status] : null) },
  { key: "issues", label: "Issues", value: (p) => p.codes.length, className: "px-3", exportValue: (p) => p.codes.join(" | ") },
  { key: "link", label: "", csv: "Link", exportValue: (p) => p.link },
];

function Products({ b, code, setCode }: { b: BrandMerchant; code: string; setCode: (c: string) => void }) {
  const [status, setStatus] = useState("all");
  const [text, setText] = useState("");
  const filtered = useMemo(() => filterIssueProducts(b.issue_products, code, status, text), [b.issue_products, code, status, text]);
  const { sorted: shown, header, exportButton } = useSortable(filtered, PRODUCT_COLUMNS);
  const label = (c: string) => issueLabel(b.issues.find((i) => i.code === c) ?? { code: c, description: null });
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <select value={code} onChange={(e) => setCode(e.target.value)} className="max-w-xs rounded border border-slate-300 px-1 py-1" aria-label="Issue">
          <option value="all">All issues</option>
          {b.issues.map((i) => <option key={`${i.code}|${i.servability}`} value={i.code}>{issueLabel(i)}</option>)}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded border border-slate-300 px-1 py-1" aria-label="Status">
          <option value="all">All statuses</option>
          {ORDER.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
        </select>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search title or offer id" aria-label="Search products"
          className="rounded border border-slate-300 px-2 py-1" />
        <span className="text-xs text-slate-500">{shown.length} of {b.issue_products.length}</span>
        {exportButton(`${b.name} Merchant Center products with issues`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>{PRODUCT_COLUMNS.filter((c) => c.key !== "link").map((c) => header(c))}</tr>
          </thead>
          <tbody>
            {shown.slice(0, 300).map((p) => {
              const [, lang, label2] = p.product_id.split(":");
              return (
                <tr key={p.product_id} className="border-t border-slate-100 align-top">
                  <td className="max-w-xs truncate px-3 py-1.5" title={p.title ?? ""}>
                    {p.link ? <a href={p.link} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline" title={p.link}>{p.title || shortUrl(p.link)}</a> : p.title}
                  </td>
                  <td className="text-xs text-slate-600">{p.offer_id}</td>
                  <td className="text-xs text-slate-600">{lang} / {label2}</td>
                  <td><Pill s={p.status} /></td>
                  <td className="px-3 text-xs text-slate-700">{p.codes.map(label).join(" · ")}</td>
                </tr>
              );
            })}
            {shown.length === 0 && <tr><td colSpan={5} className="px-3 py-3 text-slate-500">No products match.</td></tr>}
          </tbody>
        </table>
      </div>
      {shown.length > 300 && <p className="text-xs text-slate-500">Showing the first 300. Narrow by issue or status to see the rest.</p>}
    </div>
  );
}

const OFFER_COLUMNS: Column<Offer>[] = [
  { key: "title", label: "Product", value: (o) => o.title, className: "px-3 py-2" },
  { key: "offer", label: "Offer id", value: (o) => o.offer_id },
  { key: "clicks", label: "Clicks", value: (o) => o.clicks, className: "text-right" },
  { key: "change", label: "Change", value: (o) => o.click_change, className: "text-right" },
  { key: "impressions", label: "Impressions", value: (o) => o.impressions, className: "text-right" },
  { key: "ctr", label: "CTR", value: (o) => o.ctr, className: "px-3 text-right" },
];

function TopProducts({ b }: { b: BrandMerchant }) {
  const { sorted, header, exportButton } = useSortable(b.offers, OFFER_COLUMNS);
  return (
    <div className="space-y-2">
    <div className="flex justify-end">{exportButton(`${b.name} Merchant Center top products`)}</div>
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-50 text-xs text-slate-500">
          <tr>{OFFER_COLUMNS.map((c) => header(c))}</tr>
        </thead>
        <tbody>
          {sorted.map((o) => (
            <tr key={o.offer_id} className="border-t border-slate-100">
              <td className="max-w-sm truncate px-3 py-1.5" title={o.title ?? ""}>{o.title ?? "—"}</td>
              <td className="text-xs text-slate-600">{o.offer_id}</td>
              <td className="text-right">{fmt(o.clicks, "count")}</td>
              <td className={`text-right ${o.click_change > 0 ? TONE.good : o.click_change < 0 ? TONE.bad : TONE.neutral}`}
                title={`Previous period: ${fmt(o.prev_clicks, "count")} clicks`}>{signed(o.click_change)}</td>
              <td className="text-right">{fmt(o.impressions, "count")}</td>
              <td className="px-3 text-right">{fmt(o.ctr, "percent")}</td>
            </tr>
          ))}
          {b.offers.length === 0 && <tr><td colSpan={6} className="px-3 py-3 text-slate-500">No Shopping clicks or impressions in this period.</td></tr>}
        </tbody>
      </table>
    </div>
    </div>
  );
}

function BrandBlock({ b }: { b: BrandMerchant }) {
  const [view, setView] = useState<(typeof VIEWS)[number][0]>("overview");
  const [code, setCode] = useState("all");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-medium">{b.name}</h2>
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[b.data_status] ?? ""}`}
          title={`Source: ${b.source}. Last loaded ${b.fetched_at ? new Date(b.fetched_at).toLocaleString() : "never"}.`}>
          {b.data_status}
        </span>
        {b.fetched_at && <span className="text-xs text-slate-500">snapshot loaded {relativeTime(b.fetched_at)}</span>}
        {b.start && <span className="text-xs text-slate-500">Shopping {b.start} to {b.end}, compared with {b.previous_start} to {b.previous_end}</span>}
      </div>
      {!b.feed && b.totals.length === 0 ? (
        <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
          No Merchant Center data for {b.name} in the warehouse yet.
        </p>
      ) : (
        <>
          <div role="tablist" aria-label="Merchant Center views" className="flex flex-wrap gap-1 text-sm">
            {VIEWS.map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={view === key} onClick={() => setView(key)}
                className={`rounded-full border px-3 py-0.5 ${view === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
                {label}
              </button>
            ))}
          </div>
          {view === "overview" && <Overview b={b} />}
          {view === "issues" && <Issues b={b} onPick={(c) => { setCode(c); setView("products"); }} />}
          {view === "products" && <Products b={b} code={code} setCode={setCode} />}
          {view === "performance" && <TopProducts b={b} />}
        </>
      )}
    </div>
  );
}

function MerchantCenterTab({ days }: { days: number }) {
  const { me, brand } = useSession();
  const [data, setData] = useState<MerchantCenter | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!me) return;
    let cancelled = false;
    const qs = new URLSearchParams({ days: String(days) });
    if (brand) qs.set("brand_id", brand.id);
    api<MerchantCenter>(`/api/v1/merchant-center?${qs}`).then(
      (d) => !cancelled && (setData(d), setError(null)),
      (e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : "Could not load Merchant Center data"),
    );
    return () => {
      cancelled = true;
    };
  }, [me, brand, days]);

  return (
    <div className="space-y-4">
      {data && <p className="max-w-4xl text-xs text-slate-400">{data.note}</p>}
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {!data && !error && <p className="text-sm text-slate-500">Loading…</p>}
      {data?.brands.map((b) => <BrandBlock key={b.brand_id} b={b} />)}
    </div>
  );
}

const TABS = [["ads", "Google Ads"], ["merchant", "Merchant Center"]] as const;

export default function PerformancePage() {
  const { me } = useSession();
  const [days, setDays] = useState(28);
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("ads");
  if (!me) return null;
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Performance Marketing</h1>
      <div className="flex flex-wrap items-end justify-between gap-2 border-b border-slate-200">
        <div role="tablist" className="flex gap-1 text-sm">
          {TABS.map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
              className={`-mb-px border-b-2 px-3 py-1.5 ${tab === key ? "border-slate-900 font-medium" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
              {label}
            </button>
          ))}
        </div>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="mb-1 rounded border border-slate-300 px-2 py-1 text-sm" aria-label="Period">
          <option value={7}>Last 7 days</option>
          <option value={28}>Last 28 days</option>
          <option value={90}>Last 3 months</option>
        </select>
      </div>
      {tab === "ads" ? <GoogleAdsTab days={days} /> : <MerchantCenterTab days={days} />}
    </section>
  );
}
