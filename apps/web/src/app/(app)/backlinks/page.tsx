"use client";

import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import {
  delta, formatCompetitors, linkKind, n, parseCompetitors,
  type Anchor, type BacklinkRun, type Backlinks, type Gap, type LinkingSite, type Profile,
} from "@/lib/backlinks";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing, Spinner } from "@/components/Spinner";
import { useSortable, type Column } from "@/components/SortableTable";
import { TabIcon } from "@/components/TabIcon";

const POLL_MS = 4000;
const BTN = "rounded border border-slate-300 bg-white px-2.5 py-1 text-sm hover:bg-slate-100 disabled:opacity-40";
const PRIMARY = "rounded border border-slate-800 bg-slate-800 px-2.5 py-1 text-sm text-white hover:bg-slate-700 disabled:opacity-40";
const TONE = { good: "text-emerald-700", bad: "text-rose-700", neutral: "text-slate-500" };
const usd = (v: string | number) => `US$${Number(v).toFixed(2)}`;
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–");
const SPAM_BADGE = <span className="ml-1 rounded bg-rose-50 px-1 text-[10px] font-semibold uppercase text-rose-700" title="DataForSEO spam score at or above the flag level">spam?</span>;

type View = "overview" | "gap" | "sites" | "anchors" | "settings";

function Search({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  return <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={label} aria-label={label} className="w-60 rounded border border-slate-300 px-2 py-1 text-sm" />;
}

function Table<T>({ rows, columns, render, empty, exportName, toolbar }: {
  rows: T[]; columns: Column<T>[]; render: (r: T) => React.ReactNode; empty: string; exportName: string; toolbar?: React.ReactNode;
}) {
  const { page, pager, header, exportButton } = useSortable(rows, columns);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">{toolbar}{exportButton(exportName)}</div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500"><tr>{columns.map((c) => header(c))}</tr></thead>
          <tbody>
            {page.map(render)}
            {rows.length === 0 && <tr><td colSpan={columns.length} className="px-3 py-4 text-slate-500">{empty}</td></tr>}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

function RunBar({ d, onRun, busy }: { d: Backlinks; onRun: () => void; busy: boolean }) {
  const last = d.runs[0] as BacklinkRun | undefined;
  const pct = last && last.planned ? Math.round((last.done / last.planned) * 100) : null;
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-3 text-sm">
      {d.running && last ? (
        <div className="flex min-w-64 flex-1 items-center gap-2" role="status">
          <Spinner />
          <span>Checking backlinks: step {last.done} of {last.planned || "…"}</span>
          {pct !== null && (
            <span className="h-2 w-40 rounded bg-slate-100">
              <span className="block h-2 rounded bg-blue-600 transition-all" style={{ width: `${pct}%` }} />
            </span>
          )}
        </div>
      ) : (
        <p className="flex-1 text-slate-600">
          {last
            ? <>Last check {relativeTime(last.finished_at ?? last.started_at)} ({last.trigger === "schedule" ? "weekly" : "run by hand"}){last.errors ? `, ${last.errors} steps failed` : ""}, {usd(last.cost_usd)}. {last.status !== "done" && <span className="text-amber-700">{last.message}</span>}</>
            : "No check has run yet."}
          {" "}{d.settings.weekly ? "Runs every Monday at 9:00 AM IST." : "The weekly check is off."}
        </p>
      )}
      <span className="text-xs text-slate-500" title="DataForSEO's own cost per call, this calendar month">
        {usd(d.month_spend_usd)} of {usd(d.settings.monthly_budget_usd)} spent this month
      </span>
      {d.can_manage && (
        <button type="button" onClick={onRun} disabled={busy || d.running} className={PRIMARY}>{d.running ? "Running…" : "Run now"}</button>
      )}
    </div>
  );
}

function Overview({ d }: { d: Backlinks }) {
  const own = d.profiles.find((p) => p.is_brand);
  const max = Math.max(...d.profiles.map((p) => p.referring_domains ?? 0), 1);
  const cols = useMemo((): Column<Profile>[] => [
    { key: "name", label: "Site", value: (p) => p.name, className: "px-3 py-1.5" },
    { key: "rank", label: "Rank", value: (p) => p.rank, className: "px-2 text-right" },
    { key: "rd", label: "Linking sites", value: (p) => p.referring_domains, className: "px-2 text-right" },
    { key: "rdc", label: "Change", value: (p) => (p.referring_domains !== null && p.prev_referring_domains !== null ? p.referring_domains - p.prev_referring_domains : null), className: "px-2 text-right" },
    { key: "nf", label: "Nofollow sites", value: (p) => p.referring_domains_nofollow, className: "px-2 text-right" },
    { key: "bl", label: "Backlinks", value: (p) => p.backlinks, className: "px-2 text-right" },
    { key: "broken", label: "Broken", value: (p) => p.broken_backlinks, className: "px-2 text-right" },
    { key: "spam", label: "Spam score", value: (p) => p.spam_score, className: "px-3 text-right" },
  ], []);
  if (!own) return <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-500">No check yet. {d.can_manage ? "Click Run now to take the first one (about a minute)." : "Ask an admin to run the first check."}</p>;
  const rd = delta(own.referring_domains, own.prev_referring_domains);
  const rk = delta(own.rank, own.prev_rank);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
        {[
          ["Linking sites", n(own.referring_domains), rd],
          ["Rank (0–1,000)", n(own.rank), rk],
          ["Backlinks", n(own.backlinks), null],
          [`New sites (${d.recent_days} days)`, n(d.new_domains.length), null],
          [`Lost sites (${d.recent_days} days)`, n(d.lost_domains.length), null],
          ["Link gap sites", n(d.gaps_total), null],
        ].map(([label, value, ch]) => {
          const c = ch as ReturnType<typeof delta>;
          return (
            <div key={label as string} className="rounded-lg border border-slate-200 bg-white px-3 py-2">
              <p className="text-xs text-slate-500">{label as string}</p>
              <p className="text-xl font-semibold">{value as string}</p>
              <p className={`text-xs ${c ? TONE[c.tone] : ""}`}>{c ? `${c.text} since last check` : " "}</p>
            </div>
          );
        })}
      </div>
      <div className="rounded-lg border border-slate-200 bg-white p-3">
        <p className="text-sm font-medium">Linking sites: you and your competitors</p>
        <p className="mb-2 text-xs text-slate-500">Different websites with at least one link to each site.</p>
        <ul className="space-y-1.5 text-sm">
          {[...d.profiles].sort((a, b) => (b.referring_domains ?? 0) - (a.referring_domains ?? 0)).map((p) => (
            <li key={p.target} className="grid grid-cols-[9rem_1fr_7rem] items-center gap-2">
              <span className={`truncate ${p.is_brand ? "font-semibold" : ""}`} title={p.target}>{p.name}</span>
              <span className="h-2.5 rounded-sm bg-slate-100">
                <span className={`block h-2.5 rounded-sm ${p.is_brand ? "bg-blue-600" : "bg-slate-400"}`} style={{ width: `${((p.referring_domains ?? 0) / max) * 100}%` }} />
              </span>
              <span className="text-right text-xs text-slate-600">{p.error ? <span className="text-amber-700" title={p.error}>not fetched</span> : n(p.referring_domains)}</span>
            </li>
          ))}
        </ul>
      </div>
      <Table rows={d.profiles} columns={cols} exportName={`${d.name} backlink profiles`} empty="No profiles."
        render={(p) => {
          const c = delta(p.referring_domains, p.prev_referring_domains);
          return (
            <tr key={p.target} className="border-t border-slate-100">
              <td className={`px-3 py-1.5 ${p.is_brand ? "font-semibold" : ""}`}>{p.name} <span className="text-xs font-normal text-slate-500">{p.target}</span></td>
              <td className="px-2 text-right">{n(p.rank)}</td>
              <td className="px-2 text-right">{n(p.referring_domains)}</td>
              <td className={`px-2 text-right text-xs ${c ? TONE[c.tone] : "text-slate-400"}`}>{c?.text ?? "–"}</td>
              <td className="px-2 text-right">{n(p.referring_domains_nofollow)}</td>
              <td className="px-2 text-right">{n(p.backlinks)}</td>
              <td className="px-2 text-right">{n(p.broken_backlinks)}</td>
              <td className="px-3 text-right">{n(p.spam_score)}</td>
            </tr>
          );
        }} />
      {d.history.length > 1 && <History d={d} />}
    </div>
  );
}

function History({ d }: { d: Backlinks }) {
  const names = d.profiles.map((p) => p.name);
  return (
    <div className="space-y-2">
      <p className="text-sm font-medium">Linking sites at each check</p>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr><th className="px-3 py-1.5">Checked</th>{names.map((x) => <th key={x} className="px-2 text-right">{x}</th>)}</tr></thead>
          <tbody>
            {[...d.history].reverse().map((h) => (
              <tr key={h.checked_at} className="border-t border-slate-100">
                <td className="px-3 py-1">{day(h.checked_at)}</td>
                {names.map((x) => <td key={x} className="px-2 text-right">{n(h.values[x] ?? null)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function GapView({ d }: { d: Backlinks }) {
  const [q, setQ] = useState("");
  const [comp, setComp] = useState("all");
  const [hideSpam, setHideSpam] = useState(true);
  const [onlyFollowed, setOnlyFollowed] = useState(false);
  const comps = d.settings.competitors.map((c) => c.name);
  const rows = useMemo(() => d.gaps.filter((g) =>
    (!q.trim() || g.domain.includes(q.trim().toLowerCase()))
    && (comp === "all" || g.competitors.includes(comp))
    && (!hideSpam || !g.likely_spam)
    && (!onlyFollowed || linkKind(g.backlinks, g.nofollow, g.sponsored) === "Followed")), [d.gaps, q, comp, hideSpam, onlyFollowed]);
  const cols = useMemo((): Column<Gap>[] => [
    { key: "domain", label: "Site", value: (g) => g.domain, className: "px-3 py-1.5" },
    { key: "count", label: "Links to", value: (g) => g.competitor_count, exportValue: (g) => g.competitors.join(", "), className: "px-2" },
    { key: "rank", label: "Site rank", value: (g) => g.domain_rank, className: "px-2 text-right" },
    { key: "bl", label: "Links to competitors", value: (g) => g.backlinks, className: "px-2 text-right" },
    { key: "kind", label: "Link type", value: (g) => linkKind(g.backlinks, g.nofollow, g.sponsored), className: "px-2" },
    { key: "spam", label: "Spam score", value: (g) => g.spam_score, className: "px-2 text-right" },
    { key: "seen", label: "Linking since", value: (g) => g.first_seen, first: "desc", exportValue: (g) => day(g.first_seen), className: "px-3" },
  ], []);
  return (
    <div className="space-y-2">
      <p className="text-xs text-slate-500">
        Sites that link to at least one competitor but not to {d.domain}: {n(d.gaps_total)} found{d.gaps_total > d.gaps.length ? `, the best ${n(d.gaps.length)} shown` : ""}. Best prospects first: not flagged as spam, linking to more competitors, higher rank. Mostly sponsored or nofollow links are usually paid or affiliate placements.
      </p>
      <Table rows={rows} columns={cols} exportName={`${d.name} link gap`} empty={d.gaps.length ? "Nothing matches." : "No link gap data yet."}
        toolbar={<>
          <Search value={q} onChange={setQ} label="Search sites" />
          <select value={comp} onChange={(e) => setComp(e.target.value)} aria-label="Competitor" className="rounded border border-slate-300 px-1 py-1 text-sm">
            <option value="all">Any competitor</option>
            {comps.map((c) => <option key={c} value={c}>Links to {c}</option>)}
          </select>
          <label className="inline-flex items-center gap-1 text-xs"><input type="checkbox" checked={hideSpam} onChange={(e) => setHideSpam(e.target.checked)} /> Hide likely spam</label>
          <label className="inline-flex items-center gap-1 text-xs"><input type="checkbox" checked={onlyFollowed} onChange={(e) => setOnlyFollowed(e.target.checked)} /> Followed links only</label>
          <span className="text-xs text-slate-500">{n(rows.length)} sites</span>
        </>}
        render={(g) => (
          <tr key={g.domain} className="border-t border-slate-100">
            <td className="px-3 py-1.5"><a href={`https://${g.domain}`} target="_blank" rel="noopener noreferrer nofollow" className="text-blue-700 hover:underline">{g.domain}</a>{g.likely_spam && SPAM_BADGE}</td>
            <td className="px-2 text-xs">{g.competitors.join(", ")}</td>
            <td className="px-2 text-right">{n(g.domain_rank)}</td>
            <td className="px-2 text-right">{n(g.backlinks)}</td>
            <td className="px-2 text-xs text-slate-600">{linkKind(g.backlinks, g.nofollow, g.sponsored)}</td>
            <td className="px-2 text-right">{n(g.spam_score)}</td>
            <td className="px-3 text-xs text-slate-600">{day(g.first_seen)}</td>
          </tr>
        )} />
    </div>
  );
}

function SitesView({ d }: { d: Backlinks }) {
  const [which, setWhich] = useState<"live" | "new" | "lost">("live");
  const [q, setQ] = useState("");
  const base = which === "new" ? d.new_domains : which === "lost" ? d.lost_domains : d.domains.filter((x) => x.status === "live");
  const rows = useMemo(() => base.filter((x) => !q.trim() || x.domain.includes(q.trim().toLowerCase())), [base, q]);
  const cols = useMemo((): Column<LinkingSite>[] => [
    { key: "domain", label: "Site", value: (x) => x.domain, className: "px-3 py-1.5" },
    { key: "rank", label: "Rank", value: (x) => x.rank, className: "px-2 text-right" },
    { key: "bl", label: "Backlinks", value: (x) => x.backlinks, className: "px-2 text-right" },
    { key: "kind", label: "Link type", value: (x) => linkKind(x.backlinks, x.nofollow, x.sponsored), className: "px-2" },
    { key: "spam", label: "Spam score", value: (x) => x.spam_score, className: "px-2 text-right" },
    { key: "seen", label: "First seen", value: (x) => x.first_seen, first: "desc", exportValue: (x) => day(x.first_seen), className: "px-2" },
    ...(which === "lost" ? [{ key: "lost", label: "Lost", value: (x: LinkingSite) => x.lost_date, first: "desc" as const, exportValue: (x: LinkingSite) => day(x.lost_date), className: "px-3" }] : []),
  ], [which]);
  const labels = { live: `All linking sites (${n(d.domains.filter((x) => x.status === "live").length)})`, new: `New in ${d.recent_days} days (${d.new_domains.length})`, lost: `Lost in ${d.recent_days} days (${d.lost_domains.length})` };
  return (
    <Table key={which} rows={rows} columns={cols} exportName={`${d.name} linking sites ${which}`} empty={base.length ? "Nothing matches." : "None."}
      toolbar={<>
        {(["live", "new", "lost"] as const).map((k) => (
          <button key={k} type="button" onClick={() => setWhich(k)} aria-pressed={which === k}
            className={`rounded-full border px-3 py-0.5 text-sm ${which === k ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>{labels[k]}</button>
        ))}
        <Search value={q} onChange={setQ} label="Search sites" />
      </>}
      render={(x) => (
        <tr key={x.domain + x.status} className="border-t border-slate-100">
          <td className="px-3 py-1.5"><a href={`https://${x.domain}`} target="_blank" rel="noopener noreferrer nofollow" className="text-blue-700 hover:underline">{x.domain}</a>{x.likely_spam && SPAM_BADGE}</td>
          <td className="px-2 text-right">{n(x.rank)}</td>
          <td className="px-2 text-right">{n(x.backlinks)}</td>
          <td className="px-2 text-xs text-slate-600">{linkKind(x.backlinks, x.nofollow, x.sponsored)}</td>
          <td className="px-2 text-right">{n(x.spam_score)}</td>
          <td className="px-2 text-xs text-slate-600">{day(x.first_seen)}</td>
          {which === "lost" && <td className="px-3 text-xs text-slate-600">{day(x.lost_date)}</td>}
        </tr>
      )} />
  );
}

function AnchorsView({ d }: { d: Backlinks }) {
  const [q, setQ] = useState("");
  const rows = useMemo(() => d.anchors.filter((a) => !q.trim() || a.anchor.toLowerCase().includes(q.trim().toLowerCase())), [d.anchors, q]);
  const cols = useMemo((): Column<Anchor>[] => [
    { key: "anchor", label: "Link text", value: (a) => a.anchor, className: "px-3 py-1.5" },
    { key: "rd", label: "Sites", value: (a) => a.referring_domains, className: "px-2 text-right" },
    { key: "bl", label: "Backlinks", value: (a) => a.backlinks, className: "px-2 text-right" },
    { key: "nf", label: "Nofollow", value: (a) => a.nofollow, className: "px-2 text-right" },
    { key: "seen", label: "First seen", value: (a) => a.first_seen, first: "desc", exportValue: (a) => day(a.first_seen), className: "px-3" },
  ], []);
  return (
    <Table rows={rows} columns={cols} exportName={`${d.name} anchors`} empty="No anchors yet."
      toolbar={<><Search value={q} onChange={setQ} label="Search link text" /><span className="text-xs text-slate-500">The words other sites use when they link to you (top 200 by sites).</span></>}
      render={(a) => (
        <tr key={a.anchor} className="border-t border-slate-100">
          <td className="max-w-lg truncate px-3 py-1.5" title={a.anchor}>{a.anchor || <span className="text-slate-400">(no text, e.g. an image)</span>}</td>
          <td className="px-2 text-right">{n(a.referring_domains)}</td>
          <td className="px-2 text-right">{n(a.backlinks)}</td>
          <td className="px-2 text-right">{n(a.nofollow)}</td>
          <td className="px-3 text-xs text-slate-600">{day(a.first_seen)}</td>
        </tr>
      )} />
  );
}

function Settings({ d, onSaved }: { d: Backlinks; onSaved: () => void }) {
  const [comps, setComps] = useState(formatCompetitors(d.settings.competitors));
  const [budget, setBudget] = useState(String(Number(d.settings.monthly_budget_usd)));
  const [weekly, setWeekly] = useState(d.settings.weekly);
  const [msg, setMsg] = useState<string | null>(null);
  const parsed = parseCompetitors(comps);
  const save = async () => {
    setMsg(null);
    try {
      await api("/api/v1/backlinks/settings", { method: "PUT", body: JSON.stringify({ brand_id: d.brand_id, competitors: parsed.competitors, monthly_budget_usd: budget, weekly }) });
      setMsg("Saved. The next check uses these settings.");
      onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not save");
    }
  };
  return (
    <div className="max-w-2xl space-y-3 rounded-lg border border-slate-200 bg-white p-4 text-sm">
      <label className="block text-xs text-slate-500">Competitors, one per line: Name | domain (up to 8)
        <textarea value={comps} onChange={(e) => setComps(e.target.value)} rows={9} className="mt-0.5 block w-full rounded border border-slate-300 px-2 py-1 font-mono text-xs text-slate-900" />
      </label>
      {parsed.errors.length > 0 && <ul className="text-xs text-red-700">{parsed.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
      <div className="flex flex-wrap items-end gap-4">
        <label className="text-xs text-slate-500">Monthly budget (US$)
          <input type="number" min={0} max={500} value={budget} onChange={(e) => setBudget(e.target.value)} className="mt-0.5 block w-24 rounded border border-slate-300 px-2 py-1 text-sm text-slate-900" />
        </label>
        <label className="inline-flex items-center gap-1"><input type="checkbox" checked={weekly} onChange={(e) => setWeekly(e.target.checked)} /> Check every Monday</label>
      </div>
      <p className="text-xs text-slate-500">One check makes about {2 * parsed.competitors.length + 6} DataForSEO calls (about US$0.50 with 8 competitors).</p>
      <div className="flex items-center gap-2">
        <button type="button" className={BTN} onClick={save} disabled={parsed.errors.length > 0}>Save settings</button>
        {msg && <span role="status" className="text-xs text-slate-600">{msg}</span>}
      </div>
    </div>
  );
}

function BrandBacklinks({ brandId }: { brandId: string }) {
  const [reload, setReload] = useState(0);
  const [view, setView] = useState<View>("overview");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const { data: d, error, loading } = useApi<Backlinks>(`/api/v1/backlinks?brand_id=${brandId}&r=${reload}`, "Could not load backlinks");
  useEffect(() => {
    if (!d?.running) return;
    const t = setTimeout(() => setReload((r) => r + 1), POLL_MS);
    return () => clearTimeout(t);
  }, [d]);
  const runNow = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await api("/api/v1/backlinks/runs", { method: "POST", body: JSON.stringify({ brand_id: brandId }) });
      setReload((r) => r + 1);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not start the check");
    } finally {
      setBusy(false);
    }
  };
  if (error && !d) return <p className="text-sm text-red-700">{error}</p>;
  if (!d) return <LoadingBlock />;
  const views: [View, string][] = [["overview", "Overview"], ["gap", `Link gap (${n(d.gaps_total)})`], ["sites", "Linking sites"], ["anchors", "Anchors"], ...(d.can_manage ? [["settings", "Settings"] as [View, string]] : [])];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-medium">{d.name}</h2>
        <span className="text-sm text-slate-500">{d.domain}</span>
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[d.data_status] ?? ""}`} title={`Source: ${d.source}`}>{d.data_status}</span>
        {d.checked_at && <span className="text-xs text-slate-500">checked {relativeTime(d.checked_at)}</span>}
        <Refreshing on={loading && !d.running} label="Loading…" />
      </div>
      <p className="max-w-4xl text-xs text-slate-400">{d.note}</p>
      <RunBar d={d} onRun={runNow} busy={busy} />
      {msg && <p role="status" className="text-sm text-red-700">{msg}</p>}
      <div role="tablist" className="flex flex-wrap gap-1 text-sm">
        {views.map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={view === k} onClick={() => setView(k)}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 ${view === k ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}><TabIcon name={k} />{label}</button>
        ))}
      </div>
      {view === "overview" && <Overview d={d} />}
      {view === "gap" && <GapView d={d} />}
      {view === "sites" && <SitesView d={d} />}
      {view === "anchors" && <AnchorsView d={d} />}
      {view === "settings" && d.can_manage && <Settings key={JSON.stringify(d.settings)} d={d} onSaved={() => setReload((r) => r + 1)} />}
    </div>
  );
}

export default function BacklinksPage() {
  const { me, brand } = useSession();
  const [picked, setPicked] = useState("");
  if (!me) return null;
  const visible = me.brands.filter((b) => b.permissions.includes("dashboard.view"));
  const brandId = brand?.id ?? (picked || visible[0]?.id || "");
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1">
          <h1 className="text-2xl font-semibold">Backlink Intelligence</h1>
          <p className="text-sm text-slate-500">Who links to you and to your competitors, what you gained and lost, and the sites that link to competitors but not to you. Read-only: nothing here contacts any site.</p>
        </div>
        {!brand && visible.length > 1 && (
          <select value={brandId} onChange={(e) => setPicked(e.target.value)} aria-label="Brand" className="rounded border border-slate-300 px-2 py-1 text-sm">
            {visible.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        )}
      </div>
      {brandId ? <BrandBacklinks key={brandId} brandId={brandId} /> : <p className="text-sm text-slate-500">You don&apos;t have access to any brand.</p>}
    </section>
  );
}
