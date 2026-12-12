"use client";

import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import {
  cellScore, cellView, ENGINE_KEYS, formatCompetitors, parseCompetitors, parsePrompts, pct,
  type AnswerDetail, type AnswerRun, type AnswersData, type CitedDomain, type EngineKey, type PromptIdea, type PromptResult,
} from "@/lib/aiVisibility";
import { relativeTime } from "@/lib/integrations";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing, Spinner } from "@/components/Spinner";
import { useSortable, type Column } from "@/components/SortableTable";

const POLL_MS = 4000;
const BTN = "rounded border border-slate-300 bg-white px-2.5 py-1 text-sm hover:bg-slate-100 disabled:opacity-40";
const CELL_TONE = {
  good: "bg-emerald-50 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  warn: "bg-amber-50 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  bad: "bg-rose-50 text-rose-800 dark:bg-rose-950 dark:text-rose-300",
  muted: "text-slate-400",
};
const PRIMARY = "rounded border border-slate-800 bg-slate-800 px-2.5 py-1 text-sm text-white hover:bg-slate-700 disabled:opacity-40";
const usd = (v: string | number) => `US$${Number(v).toFixed(2)}`;

function RunBar({ d, onRun, busy }: { d: AnswersData; onRun: () => void; busy: boolean }) {
  const last = d.runs[0] as AnswerRun | undefined;
  const pctDone = last && last.planned ? Math.round((last.done / last.planned) * 100) : null;
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-3 text-sm">
      {d.running && last ? (
        <div className="flex min-w-64 flex-1 items-center gap-2" role="status">
          <Spinner />
          <span>Asking the assistants: {last.done} of {last.planned || "…"} answers</span>
          {pctDone !== null && (
            <span className="h-2 w-40 rounded bg-slate-100">
              <span className="block h-2 rounded bg-blue-600 transition-all" style={{ width: `${pctDone}%` }} />
            </span>
          )}
        </div>
      ) : (
        <p className="flex-1 text-slate-600">
          {last
            ? <>Last check {relativeTime(last.finished_at ?? last.started_at)} ({last.trigger === "schedule" ? "weekly" : "run by hand"}): {last.done} answers{last.errors ? `, ${last.errors} failed` : ""}, {usd(last.cost_usd)}. {last.status !== "done" && <span className="text-amber-700">{last.message}</span>}</>
            : "No check has run yet."}
          {" "}{d.settings.weekly ? "Runs every Monday at 8:30 AM IST." : "The weekly check is off."}
        </p>
      )}
      <span className="text-xs text-slate-500" title="DataForSEO's own cost per answer, this calendar month">
        {usd(d.month_spend_usd)} of {usd(d.settings.monthly_budget_usd)} spent this month
      </span>
      {d.can_manage && (
        <button type="button" onClick={onRun} disabled={busy || d.running || d.prompts.every((p) => !p.active)} className={PRIMARY}
          title={`Ask every active prompt on ${d.settings.engines.map((e) => d.engine_labels[e]).join(", ")} now`}>
          {d.running ? "Running…" : "Run now"}
        </button>
      )}
    </div>
  );
}

function Summary({ d }: { d: AnswersData }) {
  if (d.summary.length === 0) return null;
  return (
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
      {d.summary.map((s) => (
        <div key={s.engine} className="rounded-lg border border-slate-200 bg-white px-3 py-2">
          <p className="text-xs text-slate-500">{s.label}</p>
          <p className="text-xl font-semibold" title={`${s.mentioned} of ${s.answers} answers name ${d.name}`}>{pct(s.mention_rate)} <span className="text-xs font-normal text-slate-500">mention you</span></p>
          <p className="text-xs text-slate-600">
            {s.mentioned} of {s.answers} answers · cited in {pct(s.citation_rate)}
            {s.avg_position !== null && <> · average position {s.avg_position.toFixed(1)}</>}
          </p>
        </div>
      ))}
    </div>
  );
}

function Voice({ d }: { d: AnswersData }) {
  const rows = d.share_of_voice.filter((v) => v.answers > 0 || v.is_brand);
  if (d.summary.length === 0 || rows.length === 0) return null;
  const max = Math.max(...rows.map((v) => v.answers), 1);
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <p className="text-sm font-medium">Who the assistants recommend</p>
      <p className="mb-2 text-xs text-slate-500">Share of the latest answers that name each brand, and how often it is named first.</p>
      <ul className="space-y-1.5 text-sm">
        {rows.map((v) => (
          <li key={v.name} className="grid grid-cols-[8rem_1fr_auto] items-center gap-2">
            <span className={`truncate ${v.is_brand ? "font-semibold" : ""}`}>{v.name}</span>
            <span className="h-2.5 rounded-sm bg-slate-100">
              <span className={`block h-2.5 rounded-sm ${v.is_brand ? "bg-blue-600" : "bg-slate-400"}`} style={{ width: `${(v.answers / max) * 100}%` }} />
            </span>
            <span className="w-48 text-right text-xs text-slate-600">{pct(v.share)} of answers · first in {v.first}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Grid({ d, onOpen, onToggle }: { d: AnswersData; onOpen: (id: string) => void; onToggle: (id: string, active: boolean) => void }) {
  const [q, setQ] = useState("");
  const engines = useMemo(() => ENGINE_KEYS.filter((e) => d.settings.engines.includes(e) || d.results.some((r) => r.engines[e])), [d]);
  const columns = useMemo((): Column<PromptResult>[] => [
    { key: "text", label: "Prompt", value: (r) => r.text, className: "px-3 py-2" },
    ...engines.map((e): Column<PromptResult> => ({
      key: e, label: d.engine_labels[e] ?? e, value: (r) => cellScore(r.engines[e]), exportValue: (r) => cellView(r.engines[e]).text, className: "px-2",
    })),
    { key: "named", label: "Named by", value: (r) => engines.filter((e) => r.engines[e]?.mentioned).length, className: "px-2",
      exportValue: (r) => `${engines.filter((e) => r.engines[e]?.mentioned).length} of ${engines.filter((e) => r.engines[e] && !r.engines[e]?.error).length}` },
  ], [d, engines]);
  const rows = useMemo(() => {
    const n = q.trim().toLowerCase();
    return d.results.filter((r) => !n || r.text.toLowerCase().includes(n));
  }, [d, q]);
  const { sorted, page, pager, header, exportButton } = useSortable(rows, columns);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm font-medium">Prompts and answers</p>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search prompts" aria-label="Search prompts" className="w-56 rounded border border-slate-300 px-2 py-1 text-sm" />
        {exportButton(`${d.name} AI answers`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>{columns.map((c) => header(c))}{d.can_edit && <th className="px-2" />}</tr>
          </thead>
          <tbody>
            {sorted.length === 0 && (
              <tr><td colSpan={columns.length + 1} className="px-3 py-6 text-center text-slate-500">{d.results.length ? "No prompt matches." : "No prompts yet. Add the questions your customers ask below."}</td></tr>
            )}
            {page.map((r) => {
              const named = engines.filter((e) => r.engines[e]?.mentioned).length;
              const checked = engines.filter((e) => r.engines[e] && !r.engines[e]?.error).length;
              return (
                <tr key={r.prompt_id ?? r.text} className={`border-t border-slate-100 ${r.active ? "" : "opacity-50"}`}>
                  <td className="max-w-md px-3 py-1.5">{r.text}{!r.active && <span className="ml-1 text-xs text-slate-500">(paused)</span>}</td>
                  {engines.map((e) => {
                    const c = r.engines[e];
                    const v = cellView(c);
                    return (
                      <td key={e} className="px-2 py-1">
                        {c ? (
                          <button type="button" onClick={() => onOpen(c.answer_id)} title={`${v.title} Click to read the answer.`}
                            className={`rounded px-1.5 py-0.5 text-xs font-medium hover:underline ${CELL_TONE[v.tone]}`}>{v.text}</button>
                        ) : <span className={`text-xs ${CELL_TONE.muted}`} title={v.title}>{v.text}</span>}
                      </td>
                    );
                  })}
                  <td className="px-2 text-xs text-slate-600">{checked ? `${named} of ${checked}` : "–"}</td>
                  {d.can_edit && (
                    <td className="px-2 text-right">
                      {r.prompt_id && (
                        <button type="button" onClick={() => onToggle(r.prompt_id!, !r.active)} className="text-xs text-blue-700 hover:underline">
                          {r.active ? "Pause" : "Resume"}
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

function AddPrompts({ d, onAdded }: { d: AnswersData; onAdded: () => void }) {
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showIdeas, setShowIdeas] = useState(false);
  const ideas = useApi<PromptIdea[]>(showIdeas ? `/api/v1/ai-visibility/prompt-ideas?brand_id=${d.brand_id}&n=${d.prompts.length}` : null, "Could not load ideas");
  const add = async (texts: string[]) => {
    if (texts.length === 0) return;
    setBusy(true);
    setMsg(null);
    try {
      const added = await api<unknown[]>("/api/v1/ai-visibility/prompts", { method: "POST", body: JSON.stringify({ brand_id: d.brand_id, texts }) });
      setMsg(added.length ? `Added ${added.length} ${added.length === 1 ? "prompt" : "prompts"}.` : "Those prompts are already tracked.");
      setText("");
      onAdded();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not add the prompts");
    } finally {
      setBusy(false);
    }
  };
  const parsed = parsePrompts(text);
  return (
    <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
      <p className="text-sm font-medium">Add prompts</p>
      <p className="text-xs text-slate-500">One question per line, written the way a traveller would ask an assistant, for example &quot;What is the best eSIM for a 2 week trip to Japan?&quot;. Up to 100 active prompts.</p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={4} aria-label="New prompts" className="w-full rounded border border-slate-300 px-2 py-1 text-sm" />
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={BTN} disabled={busy || parsed.length === 0} onClick={() => add(parsed)}>
          {busy ? "Adding…" : `Add ${parsed.length || ""} ${parsed.length === 1 ? "prompt" : "prompts"}`}
        </button>
        <button type="button" className="text-xs text-blue-700 hover:underline" onClick={() => setShowIdeas((s) => !s)}>
          {showIdeas ? "Hide ideas" : "Ideas from Search Console"}
        </button>
        {msg && <span role="status" className="text-xs text-slate-600">{msg}</span>}
      </div>
      {showIdeas && (
        <div className="max-h-64 overflow-y-auto rounded border border-slate-100">
          {ideas.loading && !ideas.data && <LoadingBlock label="Loading ideas…" />}
          {ideas.error && <p className="p-2 text-xs text-red-700">{ideas.error}</p>}
          {ideas.data?.length === 0 && <p className="p-2 text-xs text-slate-500">No longer search queries found in the last 28 days.</p>}
          <ul className="divide-y divide-slate-100 text-sm">
            {ideas.data?.map((i) => (
              <li key={i.text} className="flex items-center gap-2 px-2 py-1">
                <span className="flex-1">{i.text}</span>
                <span className="text-xs text-slate-500">{i.impressions.toLocaleString()} impressions</span>
                <button type="button" className="text-xs text-blue-700 hover:underline" disabled={busy} onClick={() => add([i.text])}>Add</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function Domains({ d }: { d: AnswersData }) {
  const columns = useMemo((): Column<CitedDomain>[] => [
    { key: "domain", label: "Cited site", value: (r) => r.domain, className: "px-3 py-1.5" },
    { key: "who", label: "Whose", value: (r) => (r.is_brand ? d.name : r.competitor ?? ""), className: "px-2" },
    { key: "answers", label: "Answers citing it", value: (r) => r.answers, className: "px-3 text-right" },
  ], [d]);
  const { page, pager, header, exportButton } = useSortable(d.cited_domains, columns);
  if (d.cited_domains.length === 0) return null;
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <p className="text-sm font-medium">Sites the assistants cite</p>
        {exportButton(`${d.name} AI cited sites`)}
      </div>
      <div className="max-h-80 overflow-y-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-slate-50 text-left text-xs text-slate-500"><tr>{columns.map((c) => header(c))}</tr></thead>
          <tbody>
            {page.map((r) => (
              <tr key={r.domain} className="border-t border-slate-100">
                <td className={`px-3 py-1 ${r.is_brand ? "font-semibold" : ""}`}>{r.domain}</td>
                <td className="px-2 text-xs text-slate-600">{r.is_brand ? "You" : r.competitor ?? "Other"}</td>
                <td className="px-3 text-right">{r.answers}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

function Runs({ d }: { d: AnswersData }) {
  const columns = useMemo((): Column<AnswerRun>[] => [
    { key: "started", label: "Started", value: (r) => r.started_at, first: "desc", exportValue: (r) => new Date(r.started_at).toLocaleString(), className: "px-3 py-1.5" },
    { key: "trigger", label: "How", value: (r) => r.trigger, className: "px-2" },
    { key: "status", label: "Status", value: (r) => r.status, className: "px-2" },
    { key: "done", label: "Answers", value: (r) => r.done, className: "px-2 text-right" },
    { key: "rate", label: "Mention rate", value: (r) => r.mention_rate ?? -1, exportValue: (r) => pct(r.mention_rate), className: "px-2 text-right" },
    { key: "cost", label: "Cost", value: (r) => Number(r.cost_usd), className: "px-3 text-right" },
  ], []);
  const { page, pager, header, exportButton } = useSortable(d.runs, columns);
  if (d.runs.length === 0) return null;
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <p className="text-sm font-medium">Recent checks</p>
        {exportButton(`${d.name} AI answer checks`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>{columns.map((c) => header(c))}</tr></thead>
          <tbody>
            {page.map((r) => (
              <tr key={r.id} className="border-t border-slate-100" title={r.message ?? undefined}>
                <td className="px-3 py-1">{new Date(r.started_at).toLocaleString()}</td>
                <td className="px-2 text-xs">{r.trigger === "schedule" ? "Weekly" : "Run now"}</td>
                <td className="px-2 text-xs">{r.status}{r.message ? ` (${r.message})` : ""}</td>
                <td className="px-2 text-right">{r.done}{r.errors ? ` (${r.errors} failed)` : ""}</td>
                <td className="px-2 text-right">{pct(r.mention_rate)}</td>
                <td className="px-3 text-right">{usd(r.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

function Settings({ d, onSaved }: { d: AnswersData; onSaved: () => void }) {
  const s = d.settings;
  const [engines, setEngines] = useState<EngineKey[]>(s.engines);
  const [country, setCountry] = useState(s.country);
  const [budget, setBudget] = useState(String(Number(s.monthly_budget_usd)));
  const [weekly, setWeekly] = useState(s.weekly);
  const [terms, setTerms] = useState(s.brand_terms.join(", "));
  const [comps, setComps] = useState(formatCompetitors(s.competitors));
  const [msg, setMsg] = useState<string | null>(null);
  const parsed = parseCompetitors(comps);
  const perRun = d.prompts.filter((p) => p.active).length * engines.length;
  const save = async () => {
    setMsg(null);
    try {
      await api("/api/v1/ai-visibility/settings", {
        method: "PUT",
        body: JSON.stringify({
          brand_id: d.brand_id, engines, models: s.models, country: country.toUpperCase(), monthly_budget_usd: budget, weekly,
          brand_terms: terms.split(",").map((t) => t.trim()).filter(Boolean), competitors: parsed.competitors,
        }),
      });
      setMsg("Saved.");
      onSaved();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not save");
    }
  };
  return (
    <details className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
      <summary className="cursor-pointer font-medium">Settings: assistants, country, competitors, budget</summary>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <fieldset className="space-y-1">
          <legend className="text-xs text-slate-500">Assistants to ask</legend>
          {ENGINE_KEYS.map((e) => (
            <label key={e} className="mr-3 inline-flex items-center gap-1">
              <input type="checkbox" checked={engines.includes(e)} onChange={(ev) => setEngines((xs) => ev.target.checked ? [...xs, e] : xs.filter((x) => x !== e))} />
              {d.engine_labels[e] ?? e}
            </label>
          ))}
          <p className="text-xs text-slate-500">{perRun} answers per check at the current prompts (about US$0.01 to 0.05 each).</p>
        </fieldset>
        <div className="flex flex-wrap gap-3">
          <label className="text-xs text-slate-500">Country (2 letters)
            <input value={country} onChange={(e) => setCountry(e.target.value)} maxLength={2} className="mt-0.5 block w-16 rounded border border-slate-300 px-2 py-1 text-sm uppercase text-slate-900" />
          </label>
          <label className="text-xs text-slate-500">Monthly budget (US$)
            <input type="number" min={0} max={500} step={1} value={budget} onChange={(e) => setBudget(e.target.value)} className="mt-0.5 block w-24 rounded border border-slate-300 px-2 py-1 text-sm text-slate-900" />
          </label>
          <label className="mt-4 inline-flex items-center gap-1">
            <input type="checkbox" checked={weekly} onChange={(e) => setWeekly(e.target.checked)} /> Check every Monday
          </label>
        </div>
        <label className="text-xs text-slate-500 md:col-span-2">Other names for {d.name} (comma separated; the name and {d.domain} always count)
          <input value={terms} onChange={(e) => setTerms(e.target.value)} className="mt-0.5 block w-full rounded border border-slate-300 px-2 py-1 text-sm text-slate-900" />
        </label>
        <label className="text-xs text-slate-500 md:col-span-2">Competitors, one per line: Name | other names, comma separated | domain
          <textarea value={comps} onChange={(e) => setComps(e.target.value)} rows={6} className="mt-0.5 block w-full rounded border border-slate-300 px-2 py-1 font-mono text-xs text-slate-900" />
        </label>
        {parsed.errors.length > 0 && <ul className="text-xs text-red-700 md:col-span-2">{parsed.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
        <div className="flex items-center gap-2 md:col-span-2">
          <button type="button" className={BTN} onClick={save} disabled={engines.length === 0 || parsed.errors.length > 0 || !/^[A-Za-z]{2}$/.test(country)}>Save settings</button>
          {msg && <span role="status" className="text-xs text-slate-600">{msg}</span>}
        </div>
      </div>
    </details>
  );
}

function Answer({ id, labels, onClose }: { id: string; labels: Record<string, string>; onClose: () => void }) {
  const { data: a, error } = useApi<AnswerDetail>(`/api/v1/ai-visibility/answers/${id}`, "Could not load the answer");
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/30" onClick={onClose}>
      <aside role="dialog" aria-label="Answer" className="h-full w-full max-w-2xl overflow-y-auto bg-white p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-start gap-2">
          <h3 className="flex-1 text-lg font-medium">{a ? `${labels[a.engine] ?? a.engine}: “${a.prompt_text}”` : "Answer"}</h3>
          <button type="button" onClick={onClose} className={BTN} aria-label="Close">Close</button>
        </div>
        {error && <p className="text-sm text-red-700">{error}</p>}
        {!a && !error && <LoadingBlock label="Loading answer…" />}
        {a && (
          <div className="space-y-3 text-sm">
            <p className="text-xs text-slate-500">
              {a.model} · asked from {a.country} · {new Date(a.checked_at).toLocaleString()} · {usd(a.cost_usd)}
            </p>
            {a.error ? <p className="text-red-700">{a.error}</p> : (
              <>
                <p>
                  {a.mentioned ? <span className="font-medium text-emerald-700">Named {a.position === 1 ? "first" : `#${a.position}`}</span> : <span className="font-medium text-rose-700">Not named</span>}
                  {a.cited && <span className="font-medium text-emerald-700"> · your site is cited</span>}
                  {a.brands_in_order.length > 0 && <span className="text-slate-600"> · brands in order: {a.brands_in_order.join(", ")}</span>}
                </p>
                <p className="text-xs text-slate-500">The answer as the assistant&apos;s API gave it (external text, shown as-is):</p>
                <div className="whitespace-pre-wrap rounded border border-slate-200 bg-slate-50 p-3 text-sm leading-relaxed">{a.answer_text}</div>
                {a.citations.length > 0 && (
                  <div>
                    <p className="mb-1 font-medium">Sources cited ({a.citations.length})</p>
                    <ol className="list-decimal space-y-0.5 pl-5 text-xs">
                      {a.citations.map((c) => (
                        <li key={c.url}>
                          <a href={c.url} target="_blank" rel="noopener noreferrer nofollow" className="text-blue-700 hover:underline">{c.title || c.domain}</a>
                          <span className="text-slate-500"> · {c.domain}</span>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}

export function AiAnswers({ brandId }: { brandId: string }) {
  const [reload, setReload] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const { data: d, error, loading } = useApi<AnswersData>(`/api/v1/ai-visibility/answers?brand_id=${brandId}&r=${reload}`, "Could not load AI answers");
  useEffect(() => {
    if (!d?.running) return;
    const t = setTimeout(() => setReload((r) => r + 1), POLL_MS);
    return () => clearTimeout(t);
  }, [d]);
  const again = () => setReload((r) => r + 1);
  const runNow = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await api("/api/v1/ai-visibility/runs", { method: "POST", body: JSON.stringify({ brand_id: brandId }) });
      again();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not start the check");
    } finally {
      setBusy(false);
    }
  };
  const toggle = async (id: string, active: boolean) => {
    try {
      await api(`/api/v1/ai-visibility/prompts/${id}`, { method: "PATCH", body: JSON.stringify({ active }) });
      again();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not change the prompt");
    }
  };
  if (error && !d) return <p className="text-sm text-red-700">{error}</p>;
  if (!d) return <LoadingBlock />;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="max-w-4xl flex-1 text-xs text-slate-400">{d.note}</p>
        <Refreshing on={loading && !d.running} label="Loading…" />
      </div>
      <RunBar d={d} onRun={runNow} busy={busy} />
      {msg && <p role="status" className="text-sm text-red-700">{msg}</p>}
      <Summary d={d} />
      <Voice d={d} />
      <Grid d={d} onOpen={setOpen} onToggle={toggle} />
      <div className="grid gap-4 lg:grid-cols-2">
        {d.can_edit && <AddPrompts d={d} onAdded={again} />}
        <Domains d={d} />
      </div>
      <Runs d={d} />
      {d.can_manage && <Settings key={JSON.stringify(d.settings)} d={d} onSaved={again} />}
      {open && <Answer id={open} labels={d.engine_labels} onClose={() => setOpen(null)} />}
    </div>
  );
}
