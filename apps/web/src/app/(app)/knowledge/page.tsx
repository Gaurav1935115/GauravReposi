"use client";

import { useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { relativeTime, STATUS_STYLE as DATA_STYLE } from "@/lib/integrations";
import {
  ENTRY_TYPES, entryTypeLabel, factSummary, filterFacts, priceText, READABLE_TEXT, SIM_TEXT, STATUS_STYLE,
  type BrandFacts, type Entry, type EntryType, type FactFilter, type ProductFact, type ProductFacts, type Version,
} from "@/lib/knowledge";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing } from "@/components/Spinner";
import { useSortable, type Column } from "@/components/SortableTable";

const READ_STYLE = { complete: "text-green-700", partial: "text-amber-700", unreadable: "text-slate-400" };
const PAGE = 300;

function Stat({ label, value, title }: { label: string; value: number; title?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2" title={title}>
      <p className="text-xs text-slate-500">{label}</p>
      <p className="text-xl font-semibold">{value.toLocaleString("en-IN")}</p>
    </div>
  );
}

function FactsBlock({ b }: { b: BrandFacts }) {
  const [filter, setFilter] = useState<FactFilter>({ q: "", status: "active", sim: "all", readable: "all" });
  const [limit, setLimit] = useState(PAGE);
  const columns = useMemo((): Column<ProductFact>[] => [
    { key: "destination", label: "Destination", value: (f) => f.destination, className: "px-3 py-2" },
    { key: "product", label: "Product", value: (f) => f.product_title },
    { key: "plan", label: "Plan (as in Shopify)", value: (f) => f.variant_title },
    { key: "data", label: "Data", value: (f) => (f.data_unlimited ? Number.MAX_SAFE_INTEGER : f.data_mb === null ? null : Number(f.data_mb)), exportValue: (f) => f.data },
    { key: "validity", label: "Validity", value: (f) => f.validity_days, exportValue: (f) => f.validity },
    { key: "calls", label: "Calls", value: (f) => f.calls },
    { key: "type", label: "Type", value: (f) => SIM_TEXT[f.sim_type] + (f.recharge ? " recharge" : "") },
    { key: "price", label: `Price (${b.currency})`, value: (f) => (f.price === null ? null : Number(f.price)), className: "pr-4 text-right" },
    { key: "read", label: "Read from title", value: (f) => f.readable, className: "pr-3", exportValue: (f) => READABLE_TEXT[f.readable] },
    { key: "sku", label: "", csv: "SKU", exportValue: (f) => f.sku },
    { key: "status", label: "", csv: "Shopify status", exportValue: (f) => f.status },
  ], [b.currency]);
  const filtered = useMemo(() => filterFacts(b.facts, filter), [b.facts, filter]);
  const { sorted, header, exportButton } = useSortable(filtered, columns);
  const s = factSummary(b.facts);
  const set = (p: Partial<FactFilter>) => { setFilter((f) => ({ ...f, ...p })); setLimit(PAGE); };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">{b.name}</h2>
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${DATA_STYLE[b.data_status] ?? ""}`}>{b.data_status}</span>
        <span className="text-xs text-slate-500">
          {b.fetched_at ? `Shopify products last synced ${relativeTime(b.fetched_at)}` : "No Shopify products synced yet"}
        </span>
      </div>
      {b.facts.length > 0 && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
          <Stat label="Active products" value={s.products} />
          <Stat label="Active plans" value={s.plans} title="Shopify variants of active products" />
          <Stat label="Data and validity read" value={s.complete} />
          <Stat label="Partly read" value={s.partial} title="The title states only one of data or validity" />
          <Stat label="Not stated in title" value={s.unreadable} title="Fix the variant title in Shopify to fill these in" />
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input value={filter.q} onChange={(e) => set({ q: e.target.value })} placeholder="Search destination, product, plan or SKU"
          aria-label="Search product facts" className="w-72 rounded border border-slate-300 px-2 py-1" />
        <select value={filter.status} onChange={(e) => set({ status: e.target.value as FactFilter["status"] })} aria-label="Shopify status" className="rounded border border-slate-300 px-1 py-1">
          <option value="active">Active products</option>
          <option value="all">All statuses</option>
        </select>
        <select value={filter.sim} onChange={(e) => set({ sim: e.target.value as FactFilter["sim"] })} aria-label="Type" className="rounded border border-slate-300 px-1 py-1">
          <option value="all">All types</option>
          <option value="esim">eSIM</option>
          <option value="physical">Physical SIM</option>
          <option value="other">Not stated</option>
        </select>
        <select value={filter.readable} onChange={(e) => set({ readable: e.target.value as FactFilter["readable"] })} aria-label="Read from title" className="rounded border border-slate-300 px-1 py-1">
          <option value="all">Any reading</option>
          <option value="complete">{READABLE_TEXT.complete}</option>
          <option value="partial">{READABLE_TEXT.partial}</option>
          <option value="unreadable">{READABLE_TEXT.unreadable}</option>
        </select>
        <span className="text-xs text-slate-500">{sorted.length.toLocaleString("en-IN")} plans</span>
        {exportButton(`${b.name} product facts`)}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>{columns.filter((c) => c.label !== "").map((c) => header(c))}</tr>
          </thead>
          <tbody>
            {sorted.slice(0, limit).map((f) => (
              <tr key={f.variant_id} className="border-t border-slate-100 align-top">
                <td className="px-3 py-1.5 font-medium">{f.destination ?? "—"}</td>
                <td className="max-w-56 truncate py-1.5" title={f.product_title}>{f.product_title}</td>
                <td className="max-w-64 py-1.5 text-slate-600">{f.variant_title || "—"}</td>
                <td className="py-1.5">{f.data ?? <span className="text-slate-400">not stated</span>}</td>
                <td className="py-1.5">{f.validity ?? <span className="text-slate-400">not stated</span>}</td>
                <td className="max-w-48 py-1.5 text-slate-600">{f.calls ?? "—"}</td>
                <td className="whitespace-nowrap py-1.5">{SIM_TEXT[f.sim_type]}{f.recharge && <span className="ml-1 text-xs text-slate-500">recharge</span>}</td>
                <td className="whitespace-nowrap py-1.5 pr-4 text-right tabular-nums">{priceText(f.price, b.currency)}</td>
                <td className={`whitespace-nowrap py-1.5 pr-3 text-xs ${READ_STYLE[f.readable]}`}>{READABLE_TEXT[f.readable]}</td>
              </tr>
            ))}
            {sorted.length === 0 && (
              <tr><td colSpan={9} className="px-3 py-3 text-slate-500">{b.facts.length ? "Nothing matches." : "No Shopify products for this brand yet."}</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {sorted.length > limit && (
        <button type="button" onClick={() => setLimit((l) => l + PAGE * 3)} className="rounded border border-slate-300 px-3 py-1 text-sm hover:bg-slate-100">
          Show more ({(sorted.length - limit).toLocaleString("en-IN")} not shown)
        </button>
      )}
    </div>
  );
}

function ProductFactsTab() {
  const { me, brand } = useSession();
  const qs = new URLSearchParams();
  if (brand) qs.set("brand_id", brand.id);
  const { data, error, loading } = useApi<ProductFacts>(me ? `/api/v1/knowledge/products?${qs}` : null, "Could not load product facts");
  return (
    <div className="space-y-6">
      {data && <p className="max-w-4xl text-xs text-slate-400">{data.note}</p>}
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {!data && !error && loading && <LoadingBlock label="Loading product facts…" />}
      <Refreshing on={loading && !!data} />
      {data?.brands.map((b) => <FactsBlock key={b.brand_id} b={b} />)}
    </div>
  );
}

// --- entries --------------------------------------------------------------------------------------

type Draft = { title: string; body: string; source_url: string };

function EntryForm({ initial, onSave, onCancel, saveLabel }: {
  initial: Draft; onSave: (d: Draft) => Promise<void>; onCancel?: () => void; saveLabel: string;
}) {
  const [d, setD] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form className="space-y-2" onSubmit={(e) => {
      e.preventDefault();
      setBusy(true);
      setError(null);
      onSave(d).catch((err: unknown) => setError(err instanceof ApiError ? err.message : "Could not save")).finally(() => setBusy(false));
    }}>
      <input required maxLength={300} value={d.title} onChange={(e) => setD({ ...d, title: e.target.value })} placeholder="Title"
        aria-label="Title" className="w-full rounded border border-slate-300 px-2 py-1 text-sm" />
      <textarea required maxLength={20000} rows={5} value={d.body} onChange={(e) => setD({ ...d, body: e.target.value })}
        placeholder="The fact, rule or statement, written the way content should use it" aria-label="Text"
        className="w-full rounded border border-slate-300 px-2 py-1 text-sm" />
      <input type="url" value={d.source_url} onChange={(e) => setD({ ...d, source_url: e.target.value })}
        placeholder="Source link (optional): where this is stated or proven" aria-label="Source link"
        className="w-full rounded border border-slate-300 px-2 py-1 text-sm" />
      <div className="flex items-center gap-2">
        <button type="submit" disabled={busy} className="rounded bg-slate-900 px-3 py-1 text-sm text-white disabled:opacity-60">{busy ? "Saving…" : saveLabel}</button>
        {onCancel && <button type="button" onClick={onCancel} className="rounded border border-slate-300 px-3 py-1 text-sm">Cancel</button>}
        <span className="text-xs text-slate-500">Saved as a draft. Someone with approval rights approves it before AI features may use it.</span>
      </div>
      {error && <p className="text-xs text-red-700">{error}</p>}
    </form>
  );
}

function EntryCard({ e, brandName, onChange }: { e: Entry; brandName: string | null; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [history, setHistory] = useState<Version[] | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const decide = (decision: "approve" | "archive" | "restore") => {
    setError(null);
    api(`/api/v1/knowledge/entries/${e.id}/decision`, { method: "POST", body: JSON.stringify({ decision }) }).then(
      () => { setHistory(null); onChange(); },
      (err: unknown) => setError(err instanceof ApiError ? err.message : "Something went wrong"),
    );
  };
  const toggleHistory = () => {
    setShowHistory(!showHistory);
    if (!showHistory && history === null) {
      api<Version[]>(`/api/v1/knowledge/entries/${e.id}/versions`).then(setHistory, () => setHistory([]));
    }
  };

  return (
    <li className="rounded-lg border border-slate-200 bg-white p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[e.status]}`}>{e.status}</span>
        <span className="text-xs text-slate-500">{brandName ? `${brandName} · ` : ""}version {e.version}</span>
        <span className="ml-auto text-xs text-slate-500">
          {e.status === "approved" && e.approved_by_email
            ? `Approved by ${e.approved_by_email}${e.approved_at ? ` on ${new Date(e.approved_at).toLocaleDateString()}` : ""}`
            : `Last edited by ${e.updated_by_email ?? "unknown"} on ${new Date(e.updated_at).toLocaleDateString()}`}
        </span>
      </div>
      {editing ? (
        <div className="mt-2">
          <EntryForm initial={{ title: e.title, body: e.body, source_url: e.source_url ?? "" }} saveLabel="Save changes"
            onCancel={() => setEditing(false)}
            onSave={async (d) => {
              await api(`/api/v1/knowledge/entries/${e.id}`, { method: "PUT", body: JSON.stringify({ title: d.title, body: d.body, source_url: d.source_url || null }) });
              setEditing(false);
              setHistory(null);
              onChange();
            }} />
        </div>
      ) : (
        <>
          <h3 className="mt-2 font-medium">{e.title}</h3>
          <p className="mt-1 whitespace-pre-wrap text-slate-700">{e.body}</p>
          {e.source_url && (
            <p className="mt-1 text-xs"><a href={e.source_url} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline">Source</a></p>
          )}
        </>
      )}
      {!editing && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {e.status === "draft" && e.can_approve && (
            <button type="button" onClick={() => decide("approve")} className="rounded bg-slate-900 px-2 py-1 text-white">Approve</button>
          )}
          {e.status !== "archived" && e.can_edit && (
            <button type="button" onClick={() => setEditing(true)} className="rounded border border-slate-300 px-2 py-1">Edit</button>
          )}
          {e.status !== "archived" && e.can_edit && (
            <button type="button" onClick={() => decide("archive")} className="rounded border border-slate-300 px-2 py-1">Archive</button>
          )}
          {e.status === "archived" && e.can_edit && (
            <button type="button" onClick={() => decide("restore")} className="rounded border border-slate-300 px-2 py-1">Restore as draft</button>
          )}
          <button type="button" onClick={toggleHistory} className="rounded border border-slate-300 px-2 py-1">{showHistory ? "Hide history" : "History"}</button>
        </div>
      )}
      {error && <p className="mt-2 text-xs text-red-700">{error}</p>}
      {showHistory && (
        <ol className="mt-3 space-y-2 border-t border-slate-100 pt-3 text-xs">
          {history === null && <li className="text-slate-500">Loading history…</li>}
          {history?.map((v, i) => (
            <li key={i}>
              <span className="text-slate-500">{new Date(v.created_at).toLocaleString()} · {v.changed_by_email ?? "unknown"} · </span>
              version {v.version}, <span className="font-medium">{v.status}</span>
              {v.note && <span className="text-slate-500">: {v.note}</span>}
              {i < history.length - 1 && history[i + 1].body !== v.body && (
                <details className="mt-1"><summary className="cursor-pointer text-slate-500">Text of this version</summary><p className="mt-1 whitespace-pre-wrap text-slate-700">{v.body}</p></details>
              )}
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}

function EntriesTab({ type }: { type: EntryType }) {
  const { me, brand } = useSession();
  const [status, setStatus] = useState<"current" | "approved" | "draft" | "archived" | "all">("current");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [reload, setReload] = useState(0);
  const [adding, setAdding] = useState(false);
  const editable = (me?.brands ?? []).filter((b) => b.permissions.includes("content.edit"));
  const [newBrand, setNewBrand] = useState<string>("");
  const targetBrand = brand && editable.some((b) => b.id === brand.id) ? brand.id : newBrand || editable[0]?.id || "";

  const qs = new URLSearchParams({ type, status, r: String(reload) });
  if (brand) qs.set("brand_id", brand.id);
  if (query) qs.set("q", query);
  const { data, error, loading } = useApi<Entry[]>(me ? `/api/v1/knowledge/entries?${qs}` : null, "Could not load entries");
  const names = new Map((me?.brands ?? []).map((b) => [b.id, b.name]));
  const info = ENTRY_TYPES.find((t) => t.key === type);

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">{info?.hint}</p>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <form onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }} className="flex gap-1">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${entryTypeLabel(type).toLowerCase()}`}
            aria-label="Search entries" className="w-64 rounded border border-slate-300 px-2 py-1" />
          <button type="submit" className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100">Search</button>
        </form>
        <select value={status} onChange={(e) => setStatus(e.target.value as typeof status)} aria-label="Status" className="rounded border border-slate-300 px-1 py-1">
          <option value="current">Approved and drafts</option>
          <option value="approved">Approved only</option>
          <option value="draft">Drafts only</option>
          <option value="archived">Archived</option>
          <option value="all">All</option>
        </select>
        <Refreshing on={loading && !!data} label="Loading…" />
        {editable.length > 0 && !adding && (
          <button type="button" onClick={() => setAdding(true)} className="ml-auto rounded bg-slate-900 px-3 py-1 text-white">
            New {info?.one ?? "entry"}
          </button>
        )}
      </div>
      {adding && (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          {!brand && editable.length > 1 && (
            <select value={targetBrand} onChange={(e) => setNewBrand(e.target.value)} aria-label="Brand" className="mb-2 rounded border border-slate-300 px-1 py-1 text-sm">
              {editable.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          )}
          <EntryForm initial={{ title: "", body: "", source_url: "" }} saveLabel="Save draft" onCancel={() => setAdding(false)}
            onSave={async (d) => {
              await api("/api/v1/knowledge/entries", { method: "POST", body: JSON.stringify({ brand_id: targetBrand, type, title: d.title, body: d.body, source_url: d.source_url || null }) });
              setAdding(false);
              setReload((r) => r + 1);
            }} />
        </div>
      )}
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {!data && !error && loading && <LoadingBlock label="Loading entries…" />}
      {data && data.length === 0 && (
        <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-500">
          {query ? "Nothing matches your search." : `No ${entryTypeLabel(type).toLowerCase()} yet.`}
          {editable.length > 0 && !query && " Add the first one with the button above."}
        </p>
      )}
      <ul className={`space-y-3 transition-opacity ${loading && data ? "opacity-60" : ""}`}>
        {data?.map((e) => (
          <EntryCard key={`${e.id}-${e.version}-${e.status}`} e={e} brandName={brand ? null : names.get(e.brand_id) ?? null} onChange={() => setReload((r) => r + 1)} />
        ))}
      </ul>
    </div>
  );
}

type Tab = "products" | EntryType;

export default function KnowledgePage() {
  const { me } = useSession();
  const [tab, setTab] = useState<Tab>("products");
  if (!me) return null;
  const tabs: [Tab, string][] = [["products", "Product facts"], ...ENTRY_TYPES.map((t): [Tab, string] => [t.key, t.label])];
  return (
    <section className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Knowledge Base</h1>
        <p className="text-sm text-slate-500">
          The facts content and AI features are allowed to use. Product facts come from Shopify; everything else is written by your team and only counts once approved.
        </p>
      </div>
      <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-200 text-sm">
        {tabs.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`-mb-px border-b-2 px-3 py-1.5 ${tab === key ? "border-slate-900 font-medium" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
            {label}
          </button>
        ))}
      </div>
      {tab === "products" ? <ProductFactsTab /> : <EntriesTab key={tab} type={tab} />}
    </section>
  );
}
