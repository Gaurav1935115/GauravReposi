"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import {
  availableDecisions,
  evidenceRows,
  evidenceTables,
  RULE_LABELS,
  STATUS_TABS,
  type Comment,
  type Recommendation,
  type StatusTab,
  runActive,
  runText,
  type RunState,
} from "@/lib/actions";
import { useSession } from "@/lib/session";
import { LoadingBlock } from "@/components/Spinner";
import { useSortable, type Column } from "@/components/SortableTable";

const RISK: Record<Recommendation["risk"], string> = {
  low: "bg-slate-100 text-slate-700",
  medium: "bg-amber-100 text-amber-800",
  high: "bg-red-100 text-red-800",
};

type Source = { source?: string; table?: string; fetched_at?: string | null };

function Evidence({ e }: { e: Record<string, unknown> }) {
  const sources = (Array.isArray(e.sources) ? e.sources : []) as Source[];
  return (
    <div className="space-y-2 text-xs">
      <table className="w-full">
        <tbody>
          {evidenceRows(e).map(([k, v]) => (
            <tr key={k} className="border-t border-slate-100">
              <td className="py-0.5 pr-3 text-slate-500">{k}</td>
              <td className="py-0.5 font-mono">{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {evidenceTables(e).map((t) => (
        <div key={t.name} className="overflow-x-auto">
          <p className="font-medium capitalize text-slate-600">{t.name}</p>
          <EvidenceTable columns={t.columns} rows={t.rows} />
        </div>
      ))}
      {sources.length > 0 && (
        <p className="text-slate-500">
          Sources: {sources.map((s) => `${s.source ?? "?"} (${s.table ?? "warehouse"}${s.fetched_at ? `, loaded ${new Date(s.fetched_at).toLocaleString()}` : ""})`).join("; ")}
        </p>
      )}
    </div>
  );
}

type EvidenceRow = Record<string, unknown>;

function EvidenceTable({ columns, rows }: { columns: string[]; rows: EvidenceRow[] }) {
  const cols: Column<EvidenceRow>[] = columns.map((c) => ({
    key: c,
    label: c.replaceAll("_", " "),
    className: "pr-3 font-normal",
    value: (r) => {
      const v = r[c];
      return typeof v === "number" || typeof v === "string" ? v : null;
    },
  }));
  const { page, pager, header, exportButton } = useSortable(rows, cols);
  return (
    <>
    <div className="flex justify-end">{exportButton(`evidence ${columns.join(" ")}`.slice(0, 60))}</div>
    <table className="w-full">
      <thead className="text-left text-slate-500">
        <tr>{cols.map((c) => header(c))}</tr>
      </thead>
      <tbody>
        {page.map((row, i) => (
          <tr key={i} className="border-t border-slate-100">
            {columns.map((c) => <td key={c} className="pr-3">{row[c] === null || row[c] === undefined ? "—" : String(row[c])}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
    {pager}
    </>
  );
}

function Card({ r, brandName, userId, onChange }: { r: Recommendation; brandName: string; userId: string | null; onChange: () => void }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [comments, setComments] = useState<Comment[] | null>(null);
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);

  const call = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      onChange();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong");
    }
  };
  const loadComments = async () => setComments(await api<Comment[]>(`/api/v1/actions/${r.id}/comments`));

  return (
    <li className="rounded-lg border border-slate-200 bg-white p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${RISK[r.risk]}`}>{r.risk} risk</span>
        <span className="text-xs text-slate-500">{brandName} · {RULE_LABELS[r.rule_key] ?? r.rule_key} · {r.period_start} to {r.period_end}</span>
        <span className="ml-auto text-xs text-slate-500">{r.status}{r.owner_email ? ` · owner ${r.owner_email}` : ""}</span>
      </div>
      <h2 className="mt-2 font-medium">{r.title}</h2>
      <p className="mt-1 text-slate-700">{r.summary}</p>
      {r.decided_by_email && (
        <p className="mt-1 text-xs text-slate-500">
          {r.status === "rejected" ? "Rejected" : "Approved"} by {r.decided_by_email}
          {r.decided_at ? ` on ${new Date(r.decided_at).toLocaleString()}` : ""}{r.decision_note ? `: ${r.decision_note}` : ""}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button className="rounded border border-slate-300 px-2 py-1" onClick={() => { setOpen(!open); if (!open && comments === null) void loadComments(); }}>
          {open ? "Hide evidence" : "Evidence and comments"}
        </button>
        {availableDecisions(r, userId).map((d) => (
          <button
            key={d}
            className={`rounded px-2 py-1 ${d === "approve" ? "bg-slate-900 text-white" : "border border-slate-300"}`}
            onClick={() => void call(() => api(`/api/v1/actions/${r.id}/decision`, { method: "POST", body: JSON.stringify({ decision: d, note }) }))}
          >
            {{ approve: "Approve", reject: "Reject", done: "Mark done", reopen: "Reopen" }[d]}
          </button>
        ))}
        {r.status === "open" && r.can_decide && (
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Decision note (optional)" className="min-w-48 flex-1 rounded border border-slate-300 px-2 py-1" />
        )}
        {userId && r.owner_user_id !== userId && ["open", "approved"].includes(r.status) && (
          <button className="rounded border border-slate-300 px-2 py-1" onClick={() => void call(() => api(`/api/v1/actions/${r.id}/owner`, { method: "PUT", body: JSON.stringify({ owner_user_id: userId }) }))}>
            Assign to me
          </button>
        )}
      </div>
      {error && <p className="mt-2 text-xs text-red-700">{error}</p>}
      {open && (
        <div className="mt-3 space-y-3 border-t border-slate-100 pt-3">
          <Evidence e={r.evidence} />
          <div className="space-y-1">
            {(comments ?? []).map((c) => (
              <p key={c.id} className="text-xs"><span className="text-slate-500">{c.user_email} · {new Date(c.created_at).toLocaleString()}:</span> {c.body}</p>
            ))}
            <form className="flex gap-2" onSubmit={(e) => {
              e.preventDefault();
              if (!body.trim()) return;
              void call(async () => {
                await api(`/api/v1/actions/${r.id}/comments`, { method: "POST", body: JSON.stringify({ body }) });
                setBody("");
                await loadComments();
              });
            }}>
              <input value={body} onChange={(e) => setBody(e.target.value)} placeholder="Add a comment" className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs" />
              <button type="submit" className="rounded border border-slate-300 px-2 py-1 text-xs">Comment</button>
            </form>
          </div>
        </div>
      )}
    </li>
  );
}

export default function ActionCentrePage() {
  const { me, brand } = useSession();
  const [tab, setTab] = useState<StatusTab>("open");
  const [recs, setRecs] = useState<Recommendation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [run, setRun] = useState<RunState | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [, setTick] = useState(0);
  const canRun = (me?.brands ?? []).some((b) => b.permissions.includes("actions.approve.standard"));

  // Poll while a run is going; reload the list when it finishes.
  useEffect(() => {
    if (!me) return;
    let cancelled = false;
    let wasActive = false;
    const poll = () =>
      api<RunState>("/api/v1/actions/run").then((s) => {
        if (cancelled) return;
        setRun(s);
        if (wasActive && !runActive(s)) setReloadKey((k) => k + 1);
        wasActive = runActive(s);
      }, () => undefined);
    void poll();
    const id = setInterval(() => { setTick((t) => t + 1); if (wasActive) void poll(); }, 2000);
    return () => { cancelled = true; clearInterval(id); };
  }, [me, run?.started_at]);

  const runNow = async () => {
    setRunError(null);
    try {
      setRun(await api<RunState>("/api/v1/actions/run", { method: "POST" }));
    } catch (e) {
      setRunError(e instanceof ApiError ? e.message : "Could not start the run");
    }
  };

  useEffect(() => {
    if (!me) return;
    let cancelled = false;
    const params = new URLSearchParams({ status_filter: tab });
    if (brand) params.set("brand_id", brand.id);
    api<Recommendation[]>(`/api/v1/actions?${params}`).then(
      (r) => { if (!cancelled) { setRecs(r); setError(null); } },
      (e: unknown) => { if (!cancelled) setError(e instanceof ApiError ? e.message : "Could not load recommendations"); },
    );
    return () => { cancelled = true; };
  }, [me, brand, tab, reloadKey]);

  const brandName = (id: string) => me?.brands.find((b) => b.id === id)?.name ?? "";

  return (
    <section className="space-y-4">
      <div className="flex items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold">Action Centre</h1>
        <p className="text-sm text-slate-500">
          Recommendations from fixed rules over your warehouse data, each with the numbers behind it. Approving records the
          decision; nothing is changed in an ad account or store from here.
        </p>
      </div>
      <div className="shrink-0 text-right">
        {canRun && (
          <button type="button" onClick={() => void runNow()} disabled={runActive(run)}
            className="inline-flex items-center gap-2 rounded bg-slate-900 px-3 py-1.5 text-sm text-white hover:bg-slate-700 disabled:cursor-wait disabled:opacity-60">
            {runActive(run) && <span aria-hidden className="h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />}
            {runActive(run) ? "Running…" : "Run now"}
          </button>
        )}
        <p className="mt-1 text-xs text-slate-500" aria-live="polite">{runError ?? runText(run)}</p>
      </div>
      </div>
      <div className="flex gap-1 text-sm">
        {STATUS_TABS.map((t) => (
          <button key={t} onClick={() => setTab(t)} className={`rounded px-3 py-1 capitalize ${tab === t ? "bg-slate-900 text-white" : "border border-slate-300"}`}>{t}</button>
        ))}
      </div>
      {error && <p className="text-sm text-red-700">{error}</p>}
      {recs === null && !error && <LoadingBlock label="Loading recommendations…" />}
      {recs !== null && recs.length === 0 && (
        <p className="text-sm text-slate-500">No {tab === "all" ? "" : tab} recommendations. Rules run every morning at 07:45 after the warehouse refresh.</p>
      )}
      <ul className="space-y-3">
        {(recs ?? []).map((r) => (
          <Card key={r.id} r={r} brandName={brandName(r.brand_id)} userId={me?.id ?? null} onChange={() => setReloadKey((k) => k + 1)} />
        ))}
      </ul>
    </section>
  );
}
