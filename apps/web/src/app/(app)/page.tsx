"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { apiPeriod, formatChange, formatValue, SUPPORTED_PERIODS, type BrandSummary, type Kpi, type Summary } from "@/lib/dashboard";
import { relativeTime } from "@/lib/integrations";
import { useSession } from "@/lib/session";

const STATUS: Record<Kpi["data_status"], string> = {
  live: "bg-emerald-100 text-emerald-800",
  cached: "bg-amber-100 text-amber-800",
  unavailable: "bg-slate-100 text-slate-500",
};

function KpiTile({ k, currency }: { k: Kpi; currency: string }) {
  const ch = formatChange(k.change, k.higher_is_better ?? true);
  const partial = k.value !== null && k.days_covered < k.days_in_period;
  const tip = [
    `Source: ${k.source} (warehouse table brand_daily)`,
    k.fetched_at ? `Last loaded ${relativeTime(k.fetched_at)}` : "Never loaded",
    `Covers ${k.days_covered} of ${k.days_in_period} days`,
    k.previous !== null
      ? `Previous period: ${formatValue(k.previous, k.unit, currency)} (${k.previous_days_covered} days of data)`
      : "No previous-period data",
    k.value !== null && k.change === null && k.previous !== null
      ? "No % change shown: the previous period has fewer days of data"
      : "",
  ].filter(Boolean).join("\n");
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4" title={tip}>
      <div className="text-xs text-slate-500">{k.label}</div>
      <div className={`mt-2 text-xl font-semibold ${k.value === null ? "text-slate-300" : ""}`}>
        {formatValue(k.value, k.unit, currency)}
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px]">
        <span className={`rounded px-1.5 py-0.5 font-semibold uppercase ${STATUS[k.data_status]}`}>{k.data_status}</span>
        {k.value !== null && (
          <span className={ch.good === true ? "text-emerald-700" : ch.good === false ? "text-red-700" : "text-slate-500"}>
            {ch.text}
          </span>
        )}
        {partial && <span className="text-amber-700">{k.days_covered}/{k.days_in_period} days</span>}
      </div>
    </div>
  );
}

function BrandBlock({ b }: { b: BrandSummary }) {
  return (
    <div className="space-y-3">
      <h2 className="text-lg font-medium">
        {b.name} <span className="text-sm font-normal text-slate-500">· {b.currency}</span>
      </h2>
      {b.revenue_incomplete_days > 0 && (
        <p className="text-xs text-amber-700">
          Revenue on {b.revenue_incomplete_days} day(s) leaves out orders in another currency that could not be converted yet.
        </p>
      )}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {b.kpis.map((k) => <KpiTile key={k.key} k={k} currency={b.currency} />)}
      </div>
      <details className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
        <summary className="cursor-pointer text-slate-600">Daily figures</summary>
        <table className="mt-2 w-full text-left text-xs">
          <thead className="text-slate-500">
            <tr><th>Date</th><th>Orders</th><th>Net revenue</th><th>Ads spend</th><th>Sessions</th></tr>
          </thead>
          <tbody>
            {b.days.map((d) => (
              <tr key={d.date} className="border-t border-slate-100">
                <td>{d.date}</td>
                <td>{formatValue(d.orders, "count", b.currency)}</td>
                <td>
                  {formatValue(d.net_revenue, "currency", b.currency)}
                  {d.revenue_complete === false && <span className="text-amber-700"> *</span>}
                </td>
                <td>{formatValue(d.ad_cost, "currency", b.currency)}</td>
                <td>{formatValue(d.sessions, "count", b.currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

export default function ExecutiveDashboard() {
  const { me, brand } = useSession();
  const [period, setPeriod] = useState("last_30");
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const used = apiPeriod(period); // every option offered is supported; this guards a stale value

  useEffect(() => {
    if (!me) return;
    let cancelled = false;
    const qs = new URLSearchParams({ period: used });
    if (brand) qs.set("brand_id", brand.id);
    api<Summary>(`/api/v1/dashboard/summary?${qs}`).then(
      (d) => !cancelled && (setData(d), setError(null)),
      (e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : "Could not load the dashboard"),
    );
    return () => {
      cancelled = true;
    };
  }, [me, brand, used]);

  if (!me) return null;
  return (
    <section className="space-y-6">
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-2xl font-semibold">Executive Dashboard</h1>
          <select value={period} onChange={(e) => setPeriod(e.target.value)} aria-label="Period"
            className="rounded border border-slate-300 px-2 py-1 text-sm">
            {Object.entries(SUPPORTED_PERIODS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </div>
        {data && (
          <p className="text-sm text-slate-500">
            {SUPPORTED_PERIODS[data.period]}: {data.start} to {data.end}, compared with {data.compare_start} to {data.compare_end}.
          </p>
        )}
        {data && <p className="text-xs text-slate-400">{data.note} Hover a figure for its source and freshness.</p>}
      </div>
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {data?.brands.map((b) => <BrandBlock key={b.brand_id} b={b} />)}
    </section>
  );
}
