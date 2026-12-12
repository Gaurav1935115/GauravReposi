"use client";

import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { delta, formatCompetitors, parseCompetitors } from "@/lib/backlinks";
import {
  changes, parseWords, pct, whole, whoRanks,
  type CompetitorRun, type Competitors, type KeywordRow, type MarketSettings, type Snapshot, type Suggestion,
} from "@/lib/competitors";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing, Spinner } from "@/components/Spinner";
import { useSortable, type Column } from "@/components/SortableTable";
import { TabIcon } from "@/components/TabIcon";

const POLL_MS = 4000;
const MAX_MARKETS = 10;
const BTN = "rounded border border-slate-300 bg-white px-2.5 py-1 text-sm hover:bg-slate-100 disabled:opacity-40";
const PRIMARY = "rounded border border-slate-800 bg-slate-800 px-2.5 py-1 text-sm text-white hover:bg-slate-700 disabled:opacity-40";
const TONE = { good: "text-emerald-700", bad: "text-rose-700", neutral: "text-slate-500" };
const usd = (v: string | number) => `US$${Number(v).toFixed(2)}`;
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–");
const NEW_BADGE = <span className="ml-1 rounded bg-blue-50 px-1 text-[10px] font-semibold uppercase text-blue-700" title="Not in the previous check's list">new</span>;

type View = "overview" | "keyword_gap" | "behind" | "suggestions" | "settings";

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

function MarketPicker({ d, onPick }: { d: Competitors; onPick: (m: string) => void }) {
  const label = (m: Competitors["markets"][number]) =>
    `${m.label} · ${m.running ? "checking…" : m.checked_at ? `checked ${relativeTime(m.checked_at)}` : "not checked yet"}${m.tracked ? "" : " · not tracked"}`;
  const tracked = d.markets.filter((m) => m.tracked);
  const old = d.markets.filter((m) => !m.tracked);
  return (
    <label className="inline-flex items-center gap-2 text-sm">
      <span className="inline-flex items-center gap-1 text-slate-500"><TabIcon name="countries" /> Market</span>
      <select value={d.market} onChange={(e) => onPick(e.target.value)} aria-label="Market" className="rounded border border-slate-300 px-2 py-1 text-sm">
        {tracked.map((m) => <option key={m.name} value={m.name}>{label(m)}</option>)}
        {old.length > 0 && (
          <optgroup label="Earlier checks (not tracked now)">
            {old.map((m) => <option key={m.name} value={m.name}>{label(m)}</option>)}
          </optgroup>
        )}
      </select>
      {d.markets.some((m) => m.running) && <Spinner />}
    </label>
  );
}

function RunBar({ d, onRun, busy }: { d: Competitors; onRun: (all: boolean) => void; busy: boolean }) {
  const tracked = d.markets.filter((m) => m.tracked);
  const here = tracked.some((m) => m.name === d.market);
  const last = d.runs[0] as CompetitorRun | undefined;
  const p = last && last.planned ? Math.round((last.done / last.planned) * 100) : null;
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-3 text-sm">
      {d.running && last ? (
        <div className="flex min-w-64 flex-1 items-center gap-2" role="status">
          <Spinner />
          <span>Checking {d.market_settings.label}: step {last.done} of {last.planned || "…"}</span>
          {p !== null && (
            <span className="h-2 w-40 rounded bg-slate-100">
              <span className="block h-2 rounded bg-blue-600 transition-all" style={{ width: `${p}%` }} />
            </span>
          )}
        </div>
      ) : (
        <p className="flex-1 text-slate-600">
          {last
            ? <>Last check {relativeTime(last.finished_at ?? last.started_at)} ({last.trigger === "schedule" ? "weekly" : "run by hand"}){last.errors ? `, ${last.errors} steps failed` : ""}, {usd(last.cost_usd)}. {last.status !== "done" && <span className="text-amber-700">{last.message}</span>}</>
            : "No check has run yet."}
          {" "}{d.settings.weekly ? "Runs every Monday at 9:30 AM IST." : "The weekly check is off."}
        </p>
      )}
      <span className="text-xs text-slate-500" title="DataForSEO's own cost per call, this calendar month">
        {usd(d.month_spend_usd)} of {usd(d.settings.monthly_budget_usd)} spent this month
      </span>
      {d.can_manage && tracked.length > 1 && (
        <button type="button" onClick={() => onRun(true)} disabled={busy || tracked.every((m) => m.running)} className={BTN}>Run all {tracked.length} markets</button>
      )}
      {d.can_manage && here && (
        <button type="button" onClick={() => onRun(false)} disabled={busy || d.running} className={PRIMARY}>{d.running ? "Running…" : `Run ${d.market_settings.label} now`}</button>
      )}
    </div>
  );
}

function Bars({ d }: { d: Competitors }) {
  const rows = [...d.snapshots].sort((a, b) => (b.etv ?? 0) - (a.etv ?? 0));
  const max = Math.max(...rows.map((s) => s.etv ?? 0), 1);
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <p className="text-sm font-medium">Estimated monthly visits from Google ({d.market_settings.label})</p>
      <p className="mb-2 text-xs text-slate-500">DataForSEO&apos;s estimate from each site&apos;s rankings and search volumes; compare sites, not exact visits.</p>
      <ul className="space-y-1.5 text-sm">
        {rows.map((s) => {
          const c = pct(s.etv, s.prev_etv);
          return (
            <li key={s.domain} className="grid grid-cols-[9rem_1fr_6rem_4rem] items-center gap-2">
              <span className={`truncate ${s.is_brand ? "font-semibold" : ""}`} title={s.domain}>{s.name}</span>
              <span className="h-2.5 rounded-sm bg-slate-100">
                <span className={`block h-2.5 rounded-sm ${s.is_brand ? "bg-blue-600" : "bg-slate-400"}`} style={{ width: `${((s.etv ?? 0) / max) * 100}%` }} />
              </span>
              <span className="text-right text-xs text-slate-600">{s.error ? <span className="text-amber-700" title={s.error}>not fetched</span> : whole(s.etv)}</span>
              <span className={`text-right text-xs ${c ? TONE[c.tone] : "text-slate-400"}`}>{c?.text ?? ""}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Overview({ d, go }: { d: Competitors; go: (v: View) => void }) {
  const own = d.snapshots.find((s) => s.is_brand);
  const cols = useMemo((): Column<Snapshot>[] => [
    { key: "name", label: "Site", value: (s) => s.name, className: "px-3 py-1.5" },
    { key: "etv", label: "Est. visits / month", value: (s) => s.etv, className: "px-2 text-right" },
    { key: "etvc", label: "Change", value: (s) => (s.etv !== null && s.prev_etv ? (s.etv - s.prev_etv) / s.prev_etv : null), className: "px-2 text-right" },
    { key: "kw", label: "Keywords", value: (s) => s.keywords, className: "px-2 text-right" },
    { key: "top3", label: "Top 3", value: (s) => s.top3, className: "px-2 text-right" },
    { key: "top10", label: "Page one", value: (s) => s.top10, className: "px-2 text-right" },
    { key: "p2", label: "Page two", value: (s) => s.pos_11_20, className: "px-2 text-right" },
    { key: "tv", label: "Traffic value (US$)", value: (s) => s.traffic_value, className: "px-3 text-right" },
  ], []);
  if (!own) return <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-500">No check yet. {d.can_manage ? "Click Run now to take the first one (about a minute)." : "Ask an admin to run the first check."}</p>;
  const list = changes(d);
  const cards: [string, string, ReturnType<typeof delta>, View | null][] = [
    ["Your est. visits / month", whole(own.etv), pct(own.etv, own.prev_etv), null],
    ["Your page-one keywords", whole(own.top10), delta(own.top10, own.prev_top10), null],
    ["Your keywords ranked", whole(own.keywords), delta(own.keywords, own.prev_keywords), null],
    ["Keyword gap", whole(d.gap_total), null, "keyword_gap"],
    ["Outranked by a competitor", whole(d.behind_total), null, "behind"],
    ["Suggested competitors", whole(d.suggestions.length), null, "suggestions"],
  ];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
        {cards.map(([label, value, c, target]) => {
          const body = (
            <>
              <p className="text-xs text-slate-500">{label}</p>
              <p className="text-xl font-semibold">{value}</p>
              <p className={`text-xs ${c ? TONE[c.tone] : "text-slate-400"}`}>{c ? `${c.text} since last check` : target ? "See the list →" : " "}</p>
            </>
          );
          return target
            ? <button key={label} type="button" onClick={() => go(target)} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-left hover:border-slate-400">{body}</button>
            : <div key={label} className="rounded-lg border border-slate-200 bg-white px-3 py-2">{body}</div>;
        })}
      </div>
      <div className="rounded-lg border border-slate-200 bg-white p-3">
        <p className="text-sm font-medium">What changed since the last check{d.previous_checked_at ? ` (${day(d.previous_checked_at)})` : ""}</p>
        {!d.previous_checked_at ? (
          <p className="mt-1 text-xs text-slate-500">Changes show from the second check in {d.market_settings.label}.</p>
        ) : list.length === 0 ? (
          <p className="mt-1 text-xs text-slate-500">No big moves: every site&apos;s visits changed under 5% and page-one keywords by fewer than 10.</p>
        ) : (
          <ul className="mt-1 space-y-1 text-sm">
            {list.map((c) => (
              <li key={c.name + c.text} className="flex gap-2">
                <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${c.tone === "good" ? "bg-emerald-500" : c.tone === "bad" ? "bg-rose-500" : "bg-slate-400"}`} aria-hidden="true" />
                <span><span className="font-medium">{c.name}</span>: {c.text}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Bars d={d} />
      <Table rows={d.snapshots} columns={cols} exportName={`${d.name} competitor footprints`} empty="No sites."
        render={(s) => {
          const c = pct(s.etv, s.prev_etv);
          return (
            <tr key={s.domain} className="border-t border-slate-100">
              <td className={`px-3 py-1.5 ${s.is_brand ? "font-semibold" : ""}`}>{s.name} <span className="text-xs font-normal text-slate-500">{s.domain}</span>{s.error && <span className="ml-1 text-xs text-amber-700" title={s.error}>not fetched</span>}</td>
              <td className="px-2 text-right">{whole(s.etv)}</td>
              <td className={`px-2 text-right text-xs ${c ? TONE[c.tone] : "text-slate-400"}`}>{c?.text ?? "–"}</td>
              <td className="px-2 text-right">{whole(s.keywords)}</td>
              <td className="px-2 text-right">{whole(s.top3)}</td>
              <td className="px-2 text-right">{whole(s.top10)}</td>
              <td className="px-2 text-right">{whole(s.pos_11_20)}</td>
              <td className="px-3 text-right">{whole(s.traffic_value)}</td>
            </tr>
          );
        }} />
      {d.history.length > 1 && <History d={d} />}
    </div>
  );
}

function History({ d }: { d: Competitors }) {
  const names = d.snapshots.map((s) => s.name);
  return (
    <div className="space-y-2">
      <p className="text-sm font-medium">Estimated visits at each check</p>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr><th className="px-3 py-1.5">Checked</th>{names.map((x) => <th key={x} className="px-2 text-right">{x}</th>)}</tr></thead>
          <tbody>
            {[...d.history].reverse().map((h) => (
              <tr key={h.checked_at} className="border-t border-slate-100">
                <td className="px-3 py-1">{day(h.checked_at)}</td>
                {names.map((x) => <td key={x} className="px-2 text-right">{whole(h.values[x] ?? null)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function KeywordsView({ d, kind }: { d: Competitors; kind: "gap" | "behind" }) {
  const all = kind === "gap" ? d.gap : d.behind;
  const total = kind === "gap" ? d.gap_total : d.behind_total;
  const [q, setQ] = useState("");
  const [comp, setComp] = useState("all");
  const [onlyNew, setOnlyNew] = useState(false);
  const comps = d.market_settings.competitors.map((c) => c.name);
  const rows = useMemo(() => all.filter((k) =>
    (!q.trim() || k.keyword.toLowerCase().includes(q.trim().toLowerCase()))
    && (comp === "all" || k.competitors.some((c) => c.name === comp))
    && (!onlyNew || k.is_new)), [all, q, comp, onlyNew]);
  const cols = useMemo((): Column<KeywordRow>[] => [
    { key: "kw", label: "Keyword", value: (k) => k.keyword, className: "px-3 py-1.5" },
    { key: "vol", label: "Searches / month", value: (k) => k.search_volume, className: "px-2 text-right" },
    { key: "who", label: "Who ranks", value: (k) => k.competitor_count, exportValue: whoRanks, className: "px-2" },
    { key: "best", label: "Best position", value: (k) => k.best_position, first: "asc", className: "px-2 text-right" },
    ...(kind === "behind" ? [{ key: "ours", label: "Your position", value: (k: KeywordRow) => k.our_position, first: "asc" as const, className: "px-2 text-right" }] : []),
    { key: "kd", label: "Difficulty", value: (k) => k.difficulty, className: "px-2 text-right" },
    { key: "cpc", label: "CPC (US$)", value: (k) => k.cpc, className: "px-2 text-right" },
    { key: "intent", label: "Intent", value: (k) => k.intent, className: "px-3" },
  ], [kind]);
  const intro = kind === "gap"
    ? `Keywords where a competitor is on Google's page one in ${d.market_settings.label} and ${d.domain} doesn't rank in the top 100`
    : `Keywords where you both rank in ${d.market_settings.label} and a competitor is higher`;
  return (
    <div className="space-y-2">
      <p className="text-xs text-slate-500">{intro}: {whole(total)} found{total > all.length ? `, the top ${whole(all.length)} by search volume shown` : ""}. Only keywords with this market&apos;s topic words; branded keywords (any tracked brand&apos;s name) are left out. Biggest search volume first.</p>
      <Table rows={rows} columns={cols} exportName={`${d.name} ${kind === "gap" ? "keyword gap" : "outranked keywords"}`} empty={all.length ? "Nothing matches." : "No keywords yet."}
        toolbar={<>
          <Search value={q} onChange={setQ} label="Search keywords" />
          <select value={comp} onChange={(e) => setComp(e.target.value)} aria-label="Competitor" className="rounded border border-slate-300 px-1 py-1 text-sm">
            <option value="all">Any competitor</option>
            {comps.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <label className="inline-flex items-center gap-1 text-xs"><input type="checkbox" checked={onlyNew} onChange={(e) => setOnlyNew(e.target.checked)} /> New since last check</label>
          <span className="text-xs text-slate-500">{whole(rows.length)} keywords</span>
        </>}
        render={(k) => (
          <tr key={k.keyword} className="border-t border-slate-100">
            <td className="px-3 py-1.5">{k.keyword}{k.is_new && NEW_BADGE}</td>
            <td className="px-2 text-right">{whole(k.search_volume)}</td>
            <td className="px-2 text-xs">
              {k.competitors.map((c, i) => (
                <span key={c.name}>{i > 0 && ", "}{c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer nofollow" className="text-blue-700 hover:underline" title={c.url}>{c.name}</a> : c.name} #{c.position ?? "?"}</span>
              ))}
            </td>
            <td className="px-2 text-right">{whole(k.best_position)}</td>
            {kind === "behind" && <td className="px-2 text-right">{k.our_url ? <a href={k.our_url} target="_blank" rel="noopener noreferrer nofollow" className="text-blue-700 hover:underline" title={k.our_url}>{whole(k.our_position)}</a> : whole(k.our_position)}</td>}
            <td className="px-2 text-right">{whole(k.difficulty)}</td>
            <td className="px-2 text-right">{k.cpc === null ? "–" : k.cpc.toFixed(2)}</td>
            <td className="px-3 text-xs capitalize text-slate-600">{k.intent ?? "–"}</td>
          </tr>
        )} />
    </div>
  );
}

function SuggestionsView({ d }: { d: Competitors }) {
  const cols = useMemo((): Column<Suggestion>[] => [
    { key: "domain", label: "Site", value: (s) => s.domain, className: "px-3 py-1.5" },
    { key: "shared", label: "Keywords shared with you", value: (s) => s.shared_keywords, className: "px-2 text-right" },
    { key: "avg", label: "Their avg. position", value: (s) => s.avg_position, first: "asc", className: "px-2 text-right" },
    { key: "kw", label: "Their keywords", value: (s) => s.keywords, className: "px-2 text-right" },
    { key: "etv", label: "Their est. visits", value: (s) => s.etv, className: "px-3 text-right" },
  ], []);
  return (
    <div className="space-y-2">
      <p className="text-xs text-slate-500">Sites that rank for many of the same keywords as {d.domain} in {d.market_settings.label} and aren&apos;t tracked yet. Some are blogs or carriers rather than eSIM sellers; add the real competitors in Settings.</p>
      <Table rows={d.suggestions} columns={cols} exportName={`${d.name} suggested competitors`} empty="No suggestions yet."
        render={(s) => (
          <tr key={s.domain} className="border-t border-slate-100">
            <td className="px-3 py-1.5"><a href={`https://${s.domain}`} target="_blank" rel="noopener noreferrer nofollow" className="text-blue-700 hover:underline">{s.domain}</a></td>
            <td className="px-2 text-right">{whole(s.shared_keywords)}</td>
            <td className="px-2 text-right">{s.avg_position === null ? "–" : s.avg_position.toFixed(1)}</td>
            <td className="px-2 text-right">{whole(s.keywords)}</td>
            <td className="px-3 text-right">{whole(s.etv)}</td>
          </tr>
        )} />
    </div>
  );
}

function Settings({ d, onSaved }: { d: Competitors; onSaved: () => void }) {
  const [pick, setPick] = useState({ market: d.market_settings.market, lang: d.market_settings.language_code });
  return (
    <div className="max-w-5xl space-y-4">
      <MarketCard d={d} pick={pick} setPick={setPick} onSaved={onSaved} />
      <TrackedTable d={d} onEdit={(t) => { setPick({ market: t.market, lang: t.language_code }); window.scrollTo({ top: 0, behavior: "smooth" }); }} onSaved={onSaved} />
      <BudgetRow key={JSON.stringify(d.settings)} d={d} onSaved={onSaved} />
    </div>
  );
}

const CARD = "space-y-3 rounded-lg border border-slate-200 bg-white p-4 text-sm";
const INPUT = "mt-0.5 block w-full rounded border border-slate-300 px-2 py-1 text-slate-900";
type Pick = { market: string; lang: string };

/** One card: market, language, its competitors and its topic words; saving also starts tracking it. */
function MarketCard({ d, pick, setPick, onSaved }: { d: Competitors; pick: Pick; setPick: (p: Pick) => void; onSaved: () => void }) {
  const languages = d.countries.find((c) => c.market === pick.market)?.languages ?? [];
  const key = languages[0]?.code === pick.lang ? pick.market : `${pick.market}|${pick.lang}`;
  const tracked = d.settings.markets.includes(key);
  const [loaded, setLoaded] = useState<MarketSettings | null>(null);
  const [comps, setComps] = useState("");
  const [words, setWords] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    let live = true;
    api<MarketSettings>(`/api/v1/competitors/markets?brand_id=${d.brand_id}&market=${encodeURIComponent(pick.market)}&language_code=${pick.lang}`)
      .then((m) => { if (!live) return; setLoaded(m); setComps(formatCompetitors(m.competitors)); setWords(m.topic_words.join(", ")); })
      .catch((e) => { if (live) setMsg(e instanceof ApiError ? e.message : "Could not load this market"); });
    return () => { live = false; };
  }, [d.brand_id, pick.market, pick.lang]);
  const parsed = parseCompetitors(comps);
  const full = !tracked && d.settings.markets.length >= MAX_MARKETS;
  const save = async () => {
    setMsg(null);
    setSaving(true);
    try {
      await api("/api/v1/competitors/markets", { method: "PUT", body: JSON.stringify({
        brand_id: d.brand_id, market: pick.market, language_code: pick.lang, competitors: parsed.competitors, topic_words: parseWords(words), track: true,
      }) });
      setMsg(tracked ? `Saved. The next check of ${loaded?.label ?? pick.market} uses these.` : `Saved and now tracking ${loaded?.label ?? pick.market}. Run it now from the bar above, or wait for Monday.`);
      onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not save");
    } finally {
      setSaving(false);
    }
  };
  const langName = languages.find((l) => l.code === pick.lang)?.name ?? pick.lang;
  return (
    <div className={CARD}>
      <div>
        <h3 className="font-medium">Market settings</h3>
        <p className="text-xs text-slate-500">Choose a market and language, then set who you compete with there and the words its keyword lists must contain. Each market and language keeps its own settings and history.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-xs text-slate-500">Market
          <select value={pick.market} aria-label="Settings market" onChange={(e) => {
            const m = e.target.value;
            setPick({ market: m, lang: d.countries.find((c) => c.market === m)?.languages[0]?.code ?? "en" });
          }} className={`${INPUT} text-sm`}>
            {d.countries.map((c) => <option key={c.market} value={c.market}>{c.market}</option>)}
          </select>
        </label>
        <label className="block text-xs text-slate-500">Language
          <select value={pick.lang} aria-label="Settings language" onChange={(e) => setPick({ ...pick, lang: e.target.value })} disabled={languages.length < 2} className={`${INPUT} text-sm`}>
            {languages.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
          </select>
          {languages.length < 2 && <span className="mt-0.5 block">DataForSEO only offers {langName} for {pick.market}.</span>}
        </label>
      </div>
      <p className="text-xs">
        {tracked
          ? <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-emerald-800">Tracked</span>
          : <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">Not tracked yet</span>}
        {loaded && !loaded.saved && <span className="ml-2 text-slate-500">Nothing saved for {pick.market} in {langName} yet: these are starting suggestions.</span>}
      </p>
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="rounded border border-slate-200 p-3">
          <label className="block text-xs font-medium text-slate-600">Competitors in {pick.market} ({langName})
            <span className="block font-normal text-slate-500">One per line: Name | domain (up to 8)</span>
            <textarea value={comps} onChange={(e) => setComps(e.target.value)} rows={9} className={`${INPUT} font-mono text-xs`} />
          </label>
          {parsed.errors.length > 0 && <ul className="mt-1 text-xs text-red-700">{parsed.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
        </div>
        <div className="rounded border border-slate-200 p-3">
          <label className="block text-xs font-medium text-slate-600">Keywords: topic words
            <span className="block font-normal text-slate-500">Keyword lists keep only keywords containing one of these, so use words people search with in {langName} (comma separated)</span>
            <textarea value={words} onChange={(e) => setWords(e.target.value)} rows={7} className={`${INPUT} text-sm`} />
          </label>
        </div>
      </div>
      <p className="text-xs text-slate-500">A check makes {3 * parsed.competitors.length + 2} DataForSEO calls (about US$0.75 a week with 8 competitors).</p>
      {full && <p className="text-xs text-amber-700">{MAX_MARKETS} markets are tracked already: stop tracking one below first.</p>}
      <div className="flex items-center gap-2">
        <button type="button" className={PRIMARY} onClick={save} disabled={!loaded || saving || parsed.errors.length > 0 || full}>{saving ? "Saving…" : tracked ? "Save" : "Save and track"}</button>
        {msg && <span role="status" className="text-xs text-slate-600">{msg}</span>}
      </div>
    </div>
  );
}

/** What is tracked now: one row per market and language. */
function TrackedTable({ d, onEdit, onSaved }: { d: Competitors; onEdit: (t: MarketSettings) => void; onSaved: () => void }) {
  const [msg, setMsg] = useState<string | null>(null);
  const checked = (k: string) => d.markets.find((m) => m.name === k)?.checked_at ?? null;
  const cols = useMemo((): Column<MarketSettings>[] => [
    { key: "market", label: "Market", value: (t) => t.market, className: "px-3 py-1.5" },
    { key: "lang", label: "Language", value: (t) => t.language_name, className: "px-2" },
    { key: "comps", label: "Competitors", value: (t) => t.competitors.length, exportValue: (t) => t.competitors.map((c) => c.name).join(", "), className: "px-2" },
    { key: "words", label: "Topic words", value: (t) => t.topic_words.length, exportValue: (t) => t.topic_words.join(", "), className: "px-2" },
    { key: "checked", label: "Last checked", value: (t) => checked(t.key), className: "px-2" },
    { key: "actions", label: "Actions", value: () => null, className: "px-3" },
  // eslint-disable-next-line react-hooks/exhaustive-deps
  ], [d.markets]);
  const stop = async (key: string) => {
    setMsg(null);
    try {
      await api("/api/v1/competitors/settings", { method: "PUT", body: JSON.stringify({
        brand_id: d.brand_id, markets: d.settings.markets.filter((m) => m !== key), monthly_budget_usd: d.settings.monthly_budget_usd, weekly: d.settings.weekly,
      }) });
      onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not update");
    }
  };
  return (
    <div className="space-y-1">
      <h3 className="text-sm font-medium">Tracking now ({d.tracked_settings.length} of {MAX_MARKETS})</h3>
      <Table rows={d.tracked_settings} columns={cols} exportName={`${d.name} tracked markets`} empty="Nothing tracked yet."
        render={(t) => (
          <tr key={t.key} className="border-t border-slate-100 align-top">
            <td className="px-3 py-1.5">{t.market}</td>
            <td className="px-2">{t.language_name}</td>
            <td className="px-2 text-xs">{t.competitors.map((c) => c.name).join(", ") || "–"}</td>
            <td className="px-2 text-xs">{t.topic_words.join(", ") || "– (all keywords)"}</td>
            <td className="px-2 text-xs text-slate-600">{checked(t.key) ? relativeTime(checked(t.key)!) : "not checked yet"}</td>
            <td className="whitespace-nowrap px-3 text-xs">
              <button type="button" onClick={() => onEdit(t)} className="text-blue-700 hover:underline">Edit</button>
              {d.tracked_settings.length > 1 && <button type="button" onClick={() => stop(t.key)} className="ml-3 text-rose-700 hover:underline">Stop tracking</button>}
            </td>
          </tr>
        )} />
      <p className="text-xs text-slate-500">Stopping keeps the market&apos;s settings and earlier checks; adding it again picks them up.</p>
      {msg && <p role="status" className="text-xs text-red-700">{msg}</p>}
    </div>
  );
}

/** Brand-wide: the monthly budget all markets share and the weekly schedule. */
function BudgetRow({ d, onSaved }: { d: Competitors; onSaved: () => void }) {
  const [budget, setBudget] = useState(String(Number(d.settings.monthly_budget_usd)));
  const [weekly, setWeekly] = useState(d.settings.weekly);
  const [msg, setMsg] = useState<string | null>(null);
  const save = async () => {
    setMsg(null);
    try {
      await api("/api/v1/competitors/settings", { method: "PUT", body: JSON.stringify({
        brand_id: d.brand_id, markets: d.settings.markets, monthly_budget_usd: budget, weekly,
      }) });
      setMsg("Saved.");
      onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not save");
    }
  };
  const n = d.settings.markets.length;
  return (
    <div className="flex flex-wrap items-end gap-4 rounded-lg border border-slate-200 bg-white p-4 text-sm">
      <label className="text-xs text-slate-500">Monthly budget, all markets (US$)
        <input type="number" min={0} max={500} value={budget} onChange={(e) => setBudget(e.target.value)} className="mt-0.5 block w-24 rounded border border-slate-300 px-2 py-1 text-sm text-slate-900" />
      </label>
      <label className="inline-flex items-center gap-1"><input type="checkbox" checked={weekly} onChange={(e) => setWeekly(e.target.checked)} /> Check every Monday</label>
      <button type="button" className={BTN} onClick={save}>Save</button>
      <span className="text-xs text-slate-500">{n} tracked {n === 1 ? "market costs" : "markets cost"} up to about US${(0.75 * n).toFixed(2)} a week.</span>
      {msg && <span role="status" className="text-xs text-slate-600">{msg}</span>}
    </div>
  );
}

function BrandCompetitors({ brandId }: { brandId: string }) {
  const [reload, setReload] = useState(0);
  const [view, setView] = useState<View>("overview");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [market, setMarket] = useState("");
  const q = market ? `&location_name=${encodeURIComponent(market)}` : "";
  const { data: d, error, loading } = useApi<Competitors>(`/api/v1/competitors?brand_id=${brandId}${q}&r=${reload}`, "Could not load competitors");
  useEffect(() => {
    if (!d?.markets.some((m) => m.running)) return;
    const t = setTimeout(() => setReload((r) => r + 1), POLL_MS);
    return () => clearTimeout(t);
  }, [d]);
  const runNow = async (all: boolean) => {
    setBusy(true);
    setMsg(null);
    try {
      await api("/api/v1/competitors/runs", { method: "POST", body: JSON.stringify({ brand_id: brandId, ...(all ? {} : { location_name: d?.market }) }) });
      setReload((r) => r + 1);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not start the check");
    } finally {
      setBusy(false);
    }
  };
  if (error && !d) return <p className="text-sm text-red-700">{error}</p>;
  if (!d) return <LoadingBlock />;
  const views: [View, string][] = [
    ["overview", "Overview"], ["keyword_gap", `Keyword gap (${whole(d.gap_total)})`], ["behind", `Outranked (${whole(d.behind_total)})`],
    ["suggestions", "Suggested competitors"], ...(d.can_manage ? [["settings", "Settings"] as [View, string]] : []),
  ];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-medium">{d.name}</h2>
        <span className="text-sm text-slate-500">{d.domain}</span>
        <MarketPicker d={d} onPick={setMarket} />
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[d.data_status] ?? ""}`} title={`Source: ${d.source}`}>{d.data_status}</span>
        {d.checked_at && <span className="text-xs text-slate-500">checked {relativeTime(d.checked_at)} in {d.market_settings.language_name}</span>}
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
      {view === "overview" && <Overview d={d} go={setView} />}
      {view === "keyword_gap" && <KeywordsView key="gap" d={d} kind="gap" />}
      {view === "behind" && <KeywordsView key="behind" d={d} kind="behind" />}
      {view === "suggestions" && <SuggestionsView d={d} />}
      {view === "settings" && d.can_manage && <Settings d={d} onSaved={() => setReload((r) => r + 1)} />}
    </div>
  );
}

export default function CompetitorsPage() {
  const { me, brand } = useSession();
  const [picked, setPicked] = useState("");
  if (!me) return null;
  const visible = me.brands.filter((b) => b.permissions.includes("dashboard.view"));
  const brandId = brand?.id ?? (picked || visible[0]?.id || "");
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1">
          <h1 className="text-2xl font-semibold">Competitor Intelligence</h1>
          <p className="text-sm text-slate-500">How you and your competitors do in Google search, the keywords they win that you don&apos;t, and what changed since last week. Read-only: nothing here contacts any site.</p>
        </div>
        {!brand && visible.length > 1 && (
          <select value={brandId} onChange={(e) => setPicked(e.target.value)} aria-label="Brand" className="rounded border border-slate-300 px-2 py-1 text-sm">
            {visible.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        )}
      </div>
      {brandId ? <BrandCompetitors key={brandId} brandId={brandId} /> : <p className="text-sm text-slate-500">You don&apos;t have access to any brand.</p>}
    </section>
  );
}
