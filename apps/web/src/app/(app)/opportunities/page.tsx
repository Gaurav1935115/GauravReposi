"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Bot, Link2, Search as SearchIcon, Swords, type LucideIcon } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import {
  DEFAULT_FILTERS, matches, summary, whole,
  type Filters, type Kind, type Opportunities, type Opportunity,
} from "@/lib/opportunities";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing, Spinner } from "@/components/Spinner";
import { useSortable, type Column } from "@/components/SortableTable";

const BTN = "rounded border border-slate-300 bg-white px-2.5 py-1 text-sm hover:bg-slate-100 disabled:opacity-40";
const LINK = "text-xs text-blue-700 hover:underline disabled:opacity-40";
const SELECT = "rounded border border-slate-300 px-2 py-1 text-sm";
const KIND_ICON: Record<Kind, LucideIcon> = { search_near_miss: SearchIcon, competitor_gap: Swords, ai_answer_gap: Bot, link_gap: Link2 };
const PRIORITY_STYLE = {
  high: "bg-rose-50 text-rose-700 border-rose-200",
  medium: "bg-amber-50 text-amber-800 border-amber-200",
  low: "bg-slate-50 text-slate-600 border-slate-200",
};
const STATUS_LABEL: Record<string, string> = { open: "Open", snoozed: "Snoozed", dismissed: "Dismissed", done: "Done", resolved: "Resolved" };
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "–");

function SourceCards({ d }: { d: Opportunities }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {d.sources.map((s) => {
        const Icon = KIND_ICON[s.kind];
        return (
          <div key={s.kind} className="rounded-lg border border-slate-200 bg-white p-3">
            <p className="flex items-center gap-1.5 text-xs text-slate-500"><Icon className="h-3.5 w-3.5" strokeWidth={1.75} />{s.label}</p>
            <p className="mt-1 text-2xl font-semibold">{whole(s.count)}</p>
            <p className="text-xs text-slate-500">{s.note ?? (s.as_of ? `data as of ${day(s.as_of)}` : "")}</p>
          </div>
        );
      })}
    </div>
  );
}

function Actions({ o, d, onChange }: { o: Opportunity; d: Opportunities; onChange: (msg?: string) => void }) {
  const [busy, setBusy] = useState(false);
  const act = async (path: string, body?: object) => {
    setBusy(true);
    try {
      await api(`/api/v1/opportunities/${o.id}/${path}`, { method: "POST", body: body ? JSON.stringify(body) : undefined });
      onChange(path === "brief" ? `Brief started for "${o.title}" in Content Studio.` : undefined);
    } catch (e) {
      onChange(e instanceof ApiError ? e.message : "Could not update");
    } finally {
      setBusy(false);
    }
  };
  const status = (s: string, extra: object = {}) => act("status", { status: s, ...extra });
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {busy && <Spinner />}
      {o.content_piece_id
        ? <Link href="/content" className={LINK}>Brief: {o.content_status ?? "open"}</Link>
        : o.kind !== "link_gap" && d.can_brief && <button type="button" className={LINK} disabled={busy} onClick={() => act("brief")}>Create brief</button>}
      {o.kind === "link_gap" && <Link href="/backlinks" className={LINK}>View in Backlinks</Link>}
      {d.can_triage && (o.status === "open" ? (
        <>
          <button type="button" className={LINK} disabled={busy} onClick={() => status("snoozed", { days: 14 })}>Snooze 2 weeks</button>
          <button type="button" className={LINK} disabled={busy} onClick={() => status("done")}>Done</button>
          <button type="button" className="text-xs text-rose-700 hover:underline disabled:opacity-40" disabled={busy} onClick={() => status("dismissed")}>Dismiss</button>
        </>
      ) : (
        <button type="button" className={LINK} disabled={busy} onClick={() => status("open")}>Reopen</button>
      ))}
    </div>
  );
}

/** The brand's page ranking today, shortened to its path, linked when it is a full URL. */
function RankingPage({ o }: { o: Opportunity }) {
  if (o.kind === "link_gap" || o.kind === "ai_answer_gap") return <span className="text-slate-400">–</span>;
  if (!o.ranking_page) return <span className="text-slate-400" title={o.position === null ? "Not ranking yet" : "Page not reported"}>{o.position === null ? "none yet" : "–"}</span>;
  let label = o.ranking_page;
  try {
    const u = new URL(o.ranking_page);
    label = u.pathname === "/" ? u.host : u.pathname;
  } catch {
    return <span title={o.ranking_page}>{label}</span>;
  }
  return <a href={o.ranking_page} target="_blank" rel="noopener noreferrer nofollow" title={o.ranking_page} className="text-blue-700 hover:underline">{label}</a>;
}

function Queue({ d, onChange }: { d: Opportunities; onChange: (msg?: string) => void }) {
  const [f, setF] = useState<Filters>(DEFAULT_FILTERS);
  const set = (p: Partial<Filters>) => setF((x) => ({ ...x, ...p }));
  const markets = useMemo(() => [...new Set(d.opportunities.map((o) => o.market || "All markets"))].sort(), [d.opportunities]);
  const rows = useMemo(() => d.opportunities.filter((o) => matches(o, f)), [d.opportunities, f]);
  const cols = useMemo((): Column<Opportunity>[] => [
    { key: "priority", label: "Priority", value: (o) => ({ high: 3, medium: 2, low: 1 })[o.priority], exportValue: (o) => o.priority, className: "px-3 py-1.5" },
    { key: "title", label: "Opportunity", value: (o) => o.title, exportValue: (o) => `${o.title}: ${o.action}`, className: "px-2" },
    { key: "kind", label: "Type", value: (o) => o.kind_label, className: "px-2" },
    { key: "market", label: "Market", value: (o) => o.market || "All markets", className: "px-2" },
    { key: "est", label: "Est. extra visits / month", csv: "Estimated extra visits per month", value: (o) => o.est_visits, className: "px-2 text-right" },
    { key: "demand", label: "Demand / month", value: (o) => o.demand, className: "px-2 text-right" },
    { key: "pos", label: "Your position", value: (o) => o.position, first: "asc", className: "px-2 text-right" },
    { key: "page", label: "Your ranking page", value: (o) => o.ranking_page, className: "px-2" },
    { key: "effort", label: "Effort", value: (o) => ({ low: 1, medium: 2, high: 3 })[o.effort], exportValue: (o) => o.effort, first: "asc", className: "px-2" },
    { key: "status", label: "Status", value: (o) => o.status, className: "px-2" },
    { key: "actions", label: "Actions", className: "px-3" },
  ], []);
  const { page, pager, header, exportButton } = useSortable(rows, cols);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <input value={f.q} onChange={(e) => set({ q: e.target.value })} placeholder="Search opportunities" aria-label="Search opportunities" className="w-60 rounded border border-slate-300 px-2 py-1 text-sm" />
        <select value={f.status} onChange={(e) => set({ status: e.target.value })} aria-label="Status" className={SELECT}>
          <option value="open">Open</option><option value="briefed">Brief created</option><option value="snoozed">Snoozed</option>
          <option value="done">Done</option><option value="dismissed">Dismissed</option><option value="resolved">Resolved</option><option value="all">Any status</option>
        </select>
        <select value={f.kind} onChange={(e) => set({ kind: e.target.value })} aria-label="Type" className={SELECT}>
          <option value="all">All types</option>
          {d.sources.map((s) => <option key={s.kind} value={s.kind}>{s.label}</option>)}
        </select>
        <select value={f.priority} onChange={(e) => set({ priority: e.target.value })} aria-label="Priority" className={SELECT}>
          <option value="all">Any priority</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
        </select>
        <select value={f.market} onChange={(e) => set({ market: e.target.value })} aria-label="Market" className={SELECT}>
          <option value="all">Any market</option>
          {markets.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
        <label className="inline-flex items-center gap-1 text-xs"><input type="checkbox" checked={f.onlyNew} onChange={(e) => set({ onlyNew: e.target.checked })} /> New this week</label>
        <span className="text-xs text-slate-500">{whole(rows.length)} shown</span>
        <span className="flex-1" />
        {exportButton(`${d.name} opportunities`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500"><tr>{cols.map((c) => header(c))}</tr></thead>
          <tbody>
            {page.map((o) => {
              const Icon = KIND_ICON[o.kind];
              return (
                <tr key={o.id} className="border-t border-slate-100 align-top">
                  <td className="px-3 py-2"><span className={`rounded border px-1.5 py-0.5 text-[11px] font-semibold uppercase ${PRIORITY_STYLE[o.priority]}`}>{o.priority}</span></td>
                  <td className="max-w-md px-2 py-2">
                    <span className="font-medium">{o.title}</span>
                    {o.is_new && <span className="ml-1 rounded bg-blue-50 px-1 text-[10px] font-semibold uppercase text-blue-700">new</span>}
                    <p className="text-xs text-slate-500">{o.action}</p>
                  </td>
                  <td className="px-2 py-2 text-xs"><span className="inline-flex items-center gap-1"><Icon className="h-3.5 w-3.5" strokeWidth={1.75} />{o.kind_label}</span></td>
                  <td className="px-2 py-2 text-xs">{o.market || "All markets"}</td>
                  <td className="px-2 py-2 text-right">{o.est_visits === null ? <span className="text-xs text-slate-400" title="No visit estimate for this type">n/a</span> : <span title="Estimate">~{whole(o.est_visits)}</span>}</td>
                  <td className="px-2 py-2 text-right">{whole(o.demand)}</td>
                  <td className="px-2 py-2 text-right">{o.position === null ? "–" : o.position.toFixed(o.position % 1 ? 1 : 0)}</td>
                  <td className="max-w-56 break-all px-2 py-2 text-xs"><RankingPage o={o} /></td>
                  <td className="px-2 py-2 text-xs capitalize">{o.effort}</td>
                  <td className="px-2 py-2 text-xs">{STATUS_LABEL[o.status] ?? o.status}{o.snoozed_until && <span className="block text-slate-400">until {day(o.snoozed_until)}</span>}</td>
                  <td className="px-3 py-2"><Actions o={o} d={d} onChange={onChange} /></td>
                </tr>
              );
            })}
            {rows.length === 0 && <tr><td colSpan={cols.length} className="px-3 py-4 text-slate-500">{d.opportunities.length ? "Nothing matches these filters." : "No opportunities yet. Refresh to build the queue."}</td></tr>}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

function BrandOpportunities({ brandId }: { brandId: string }) {
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const { data: d, error, loading } = useApi<Opportunities>(`/api/v1/opportunities?brand_id=${brandId}&r=${reload}`, "Could not load opportunities");
  const refresh = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await api("/api/v1/opportunities/refresh", { method: "POST", body: JSON.stringify({ brand_id: brandId }) });
      setReload((r) => r + 1);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not refresh");
    } finally {
      setBusy(false);
    }
  };
  if (error && !d) return <p className="text-sm text-red-700">{error}</p>;
  if (!d) return <LoadingBlock />;
  const s = summary(d.opportunities);
  const curve = Object.entries(d.assumptions.ctr_by_position).map(([p, v]) => `#${p} ${(v * 100).toFixed(1)}%`).join(", ");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-medium">{d.name}</h2>
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[d.data_status] ?? ""}`}>{d.data_status}</span>
        {d.refreshed_at && <span className="text-xs text-slate-500">refreshed {relativeTime(d.refreshed_at)}</span>}
        <Refreshing on={loading && !busy} label="Loading…" />
        <span className="flex-1" />
        <button type="button" className={BTN} onClick={refresh} disabled={busy}>
          {busy ? <span className="inline-flex items-center gap-1.5"><Spinner />Refreshing…</span> : "Refresh now"}
        </button>
      </div>
      <p className="max-w-4xl text-xs text-slate-400">{d.note}</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-white p-3"><p className="text-xs text-slate-500">Open opportunities</p><p className="mt-1 text-2xl font-semibold">{whole(s.open)}</p><p className="text-xs text-slate-500">{whole(s.isNew)} new this week</p></div>
        <div className="rounded-lg border border-slate-200 bg-white p-3"><p className="text-xs text-slate-500">High priority</p><p className="mt-1 text-2xl font-semibold">{whole(s.high)}</p></div>
        <div className="rounded-lg border border-slate-200 bg-white p-3"><p className="text-xs text-slate-500">Estimated extra visits a month, if all open ones were won</p><p className="mt-1 text-2xl font-semibold">~{whole(s.estVisits)}</p><p className="text-xs text-slate-500">Estimate; search opportunities only</p></div>
      </div>
      <SourceCards d={d} />
      {msg && <p role="status" className="text-sm text-slate-700">{msg}</p>}
      <Queue d={d} onChange={(m) => { setMsg(m ?? null); setReload((r) => r + 1); }} />
      <p className="max-w-4xl text-xs text-slate-400">
        How the estimate works: monthly demand × (assumed click-through rate at the target position − today&apos;s). Search Console near misses aim for position {d.assumptions.near_miss_target_position}; competitor keywords for position {d.assumptions.gap_target_position} (or the best competitor&apos;s position when you already rank). Assumed rates: {curve}; page two {(d.assumptions.ctr_page_two * 100).toFixed(0)}%. Priority: high from about 300 extra visits a month, medium from 50, one step lower when effort is high; AI answer gaps by how many assistants and competitors are involved; link gaps by the site&apos;s rank and how many competitors it links to.
      </p>
    </div>
  );
}

export default function OpportunitiesPage() {
  const { me, brand } = useSession();
  const [picked, setPicked] = useState("");
  if (!me) return null;
  const visible = me.brands.filter((b) => b.permissions.includes("dashboard.view"));
  const brandId = brand?.id ?? (picked || visible[0]?.id || "");
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1">
          <h1 className="text-2xl font-semibold">Opportunities</h1>
          <p className="text-sm text-slate-500">One ranked queue of organic growth opportunities from Search Console, competitor keywords, AI answers and link gaps. Turn one into a content brief, snooze it or dismiss it.</p>
        </div>
        {!brand && visible.length > 1 && (
          <select value={brandId} onChange={(e) => setPicked(e.target.value)} aria-label="Brand" className={SELECT}>
            {visible.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        )}
      </div>
      {brandId ? <BrandOpportunities key={brandId} brandId={brandId} /> : <p className="text-sm text-slate-500">You don&apos;t have access to any brand.</p>}
    </section>
  );
}
