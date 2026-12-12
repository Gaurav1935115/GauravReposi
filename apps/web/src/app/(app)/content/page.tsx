"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError } from "@/lib/api";
import {
  draftToHtml, draftToMarkdown, EVENT_TEXT, faqToText, lengthHint, lines, outlineToText, STATUS_STYLE, statusLabel,
  textToFaq, textToOutline, wordCount,
  type Brief, type Check, type Draft, type Piece, type PieceList, type PieceSummary, type Suggestion, type Version,
} from "@/lib/content";
import { relativeTime } from "@/lib/integrations";
import { markdownToHtml } from "@/lib/markdown";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing, Spinner } from "@/components/Spinner";
import { useSortable, type Column } from "@/components/SortableTable";
import { TabIcon } from "@/components/TabIcon";

const POLL_MS = 4000;
const BTN = "rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 disabled:opacity-50";
const PRIMARY = "rounded bg-slate-900 px-3 py-1 text-white disabled:opacity-50";
const INPUT = "w-full rounded border border-slate-300 bg-white px-2 py-1";

function message(e: unknown, fallback: string) {
  return e instanceof ApiError ? e.message : fallback;
}

function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function StatusPill({ p }: { p: Pick<PieceSummary, "status" | "job"> }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-semibold ${p.job ? "bg-blue-50 text-blue-800" : STATUS_STYLE[p.status]}`}>
      {p.job && <Spinner className="h-3 w-3" />}
      {statusLabel(p)}
    </span>
  );
}

function ChecksBadge({ errors, warnings }: { errors: number; warnings: number }) {
  if (errors === 0 && warnings === 0) return <span className="text-xs text-slate-400">–</span>;
  return (
    <span className="text-xs">
      {errors > 0 && <span className="font-semibold text-red-700">{errors} to fix</span>}
      {errors > 0 && warnings > 0 && " · "}
      {warnings > 0 && <span className="text-amber-700">{warnings} {warnings === 1 ? "suggestion" : "suggestions"}</span>}
    </span>
  );
}

// --- list ----------------------------------------------------------------------------------------

function NewArticle({ brandId, keyword, onCreated, onCancel }: {
  brandId: string; keyword: string; onCreated: (id: string) => void; onCancel: () => void;
}) {
  const [kw, setKw] = useState(keyword);
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const p = await api<Piece>("/api/v1/content/pieces", {
        method: "POST", body: JSON.stringify({ brand_id: brandId, target_keyword: kw, title, notes }),
      });
      onCreated(p.id);
    } catch (e) {
      setError(message(e, "Could not create the article"));
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2 rounded-lg border border-slate-200 bg-white p-4 text-sm">
      <h2 className="font-semibold">New article</h2>
      <label className="block">
        <span className="text-xs text-slate-500">Target keyword</span>
        <input value={kw} onChange={(e) => setKw(e.target.value)} required minLength={2} maxLength={200} placeholder="e.g. japan esim" className={INPUT} />
      </label>
      <label className="block">
        <span className="text-xs text-slate-500">Working title (optional)</span>
        <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} className={INPUT} />
      </label>
      <label className="block">
        <span className="text-xs text-slate-500">Notes for the writer (optional): angle, audience, what to stress</span>
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} rows={3} className={INPUT} />
      </label>
      <p className="text-xs text-slate-500">
        The AI writes a brief first, using only approved Knowledge Base entries, product facts from Shopify and your Search Console queries. You review it before asking for the draft.
      </p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      <div className="flex gap-2">
        <button type="submit" disabled={busy || kw.trim().length < 2} className={PRIMARY}>{busy ? "Creating…" : "Create and write brief"}</button>
        <button type="button" onClick={onCancel} className={BTN}>Cancel</button>
      </div>
    </form>
  );
}

function Suggestions({ brandId, onPick }: { brandId: string; onPick: (q: string) => void }) {
  const { data, error, loading } = useApi<{ suggestions: Suggestion[]; window: string }>(
    `/api/v1/content/suggestions?brand_id=${brandId}`, "Could not load suggestions",
  );
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm">
      <h2 className="font-semibold">Ideas from Search Console</h2>
      <p className="text-xs text-slate-500">
        Queries where you already show up at positions 4-20 with real demand{data ? ` (${data.window})` : ""}. A dedicated article can move them up.
      </p>
      {loading && !data && <div className="py-4"><Spinner /></div>}
      {error && <p className="mt-2 text-xs text-red-700">{error}</p>}
      {data && data.suggestions.length === 0 && <p className="mt-2 text-xs text-slate-500">No opportunities in this window.</p>}
      <ul className="mt-2 divide-y divide-slate-100">
        {data?.suggestions.slice(0, 15).map((s) => (
          <li key={s.query} className="flex items-center gap-2 py-1.5">
            <span className="min-w-0 flex-1 truncate" title={s.query}>{s.query}</span>
            <span className="text-xs text-slate-500" title="Impressions and average position, last 28 days">
              {s.impressions.toLocaleString("en-IN")} impr · pos {s.position?.toFixed(1) ?? "–"}
            </span>
            {s.has_article
              ? <span className="text-xs text-slate-400">Has article</span>
              : <button type="button" onClick={() => onPick(s.query)} className="text-xs text-blue-700 hover:underline">Use</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ArticleList({ brandId, onOpen }: { brandId: string; onOpen: (id: string) => void }) {
  const { me } = useSession();
  const [reload, setReload] = useState(0);
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [keyword, setKeyword] = useState("");
  const { data, error, loading } = useApi<PieceList>(`/api/v1/content/pieces?brand_id=${brandId}&r=${reload}`, "Could not load articles");
  const canEdit = me?.brands.some((b) => b.id === brandId && b.permissions.includes("content.edit")) ?? false;
  const running = data?.pieces.some((p) => p.job) ?? false;
  useEffect(() => {
    if (!running) return;
    const t = setTimeout(() => setReload((r) => r + 1), POLL_MS);
    return () => clearTimeout(t);
  }, [running, data]);

  const columns = useMemo((): Column<PieceSummary>[] => [
    { key: "title", label: "Article", value: (p) => p.title, className: "px-3 py-2" },
    { key: "keyword", label: "Keyword", value: (p) => p.target_keyword, className: "pr-3" },
    { key: "status", label: "Status", value: (p) => statusLabel(p) },
    { key: "checks", label: "Checks", value: (p) => p.errors * 1000 + p.warnings, exportValue: (p) => `${p.errors} errors, ${p.warnings} warnings` },
    { key: "by", label: "Created by", value: (p) => p.created_by_email },
    { key: "updated", label: "Updated", value: (p) => p.updated_at, first: "desc", className: "pr-3" },
  ], []);
  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (data?.pieces ?? []).filter((p) => !needle || `${p.title} ${p.target_keyword}`.toLowerCase().includes(needle));
  }, [data, q]);
  const { sorted, page, pager, header, exportButton } = useSortable(filtered, columns);

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_22rem]">
      <div className="space-y-3">
        {data && !data.ai_configured && (
          <p className="rounded border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
            AI writing is off: the Claude API key isn&apos;t set up for this environment. You can still create articles, but briefs and drafts won&apos;t be written.
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title or keyword" aria-label="Search articles" className="w-64 rounded border border-slate-300 px-2 py-1" />
          <Refreshing on={loading && !!data && !running} label="Loading…" />
          {running && <Refreshing on label="Writing in progress, this list updates by itself" />}
          <div className="ml-auto flex gap-2">
            {canEdit && !adding && <button type="button" onClick={() => setAdding(true)} className={PRIMARY}>New article</button>}
            {exportButton("content-articles.csv")}
          </div>
        </div>
        {error && <p role="status" className="text-sm text-red-700">{error}</p>}
        {!data && !error && <LoadingBlock label="Loading articles…" />}
        {data && data.pieces.length === 0 && (
          <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-500">
            No articles yet.{canEdit && " Start one with New article, or pick an idea from Search Console."}
          </p>
        )}
        {sorted.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr>{columns.map((c) => header(c, { scope: "col" }))}</tr>
              </thead>
              <tbody>
                {page.map((p) => (
                  <tr key={p.id} className="border-t border-slate-100 hover:bg-slate-50">
                    <td className="px-3 py-2">
                      <button type="button" onClick={() => onOpen(p.id)} className="text-left font-medium text-blue-700 hover:underline">{p.title}</button>
                      {p.last_error && <p className="text-xs text-red-700">{p.last_error}</p>}
                    </td>
                    <td className="pr-3 text-slate-600">{p.target_keyword}</td>
                    <td className="pr-3"><StatusPill p={p} /></td>
                    <td><ChecksBadge errors={p.errors} warnings={p.warnings} /></td>
                    <td className="pr-4 text-xs text-slate-500">{p.created_by_email}</td>
                    <td className="pr-3 text-xs text-slate-500">{relativeTime(p.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pager}
      </div>
      <div className="space-y-4">
        {adding && (
          <NewArticle key={keyword} brandId={brandId} keyword={keyword} onCancel={() => setAdding(false)}
            onCreated={(id) => { setAdding(false); setReload((r) => r + 1); onOpen(id); }} />
        )}
        <Suggestions brandId={brandId} onPick={(kw) => { setKeyword(kw); setAdding(canEdit); }} />
      </div>
    </div>
  );
}

// --- one article ---------------------------------------------------------------------------------

function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="flex justify-between text-xs text-slate-500"><span>{label}</span>{hint && <span>{hint}</span>}</span>
      {children}
    </label>
  );
}

function BriefView({ b }: { b: Brief }) {
  const list = (title: string, items: string[], empty = "None") => (
    <div>
      <h4 className="text-xs font-semibold uppercase text-slate-500">{title}</h4>
      {items.length ? <ul className="ml-4 list-disc">{items.map((x, i) => <li key={i}>{x}</li>)}</ul> : <p className="text-slate-400">{empty}</p>}
    </div>
  );
  return (
    <div className="grid gap-4 text-sm md:grid-cols-2">
      <div className="space-y-3">
        <h3 className="text-lg font-semibold">{b.title}</h3>
        <p><span className="font-medium">Search intent: </span>{b.search_intent}</p>
        <p><span className="font-medium">Audience: </span>{b.audience}</p>
        <p><span className="font-medium">Angle: </span>{b.angle}</p>
        <div>
          <h4 className="text-xs font-semibold uppercase text-slate-500">Outline</h4>
          <ol className="ml-4 list-decimal space-y-1">
            {b.outline.map((s, i) => (
              <li key={i}><span className="font-medium">{s.heading}</span>
                {s.points.length > 0 && <ul className="ml-4 list-disc text-slate-600">{s.points.map((p, j) => <li key={j}>{p}</li>)}</ul>}
              </li>
            ))}
          </ol>
        </div>
      </div>
      <div className="space-y-3">
        {list("FAQ questions", b.faq_questions)}
        {list("Facts to use", b.facts_to_use)}
        {list("Products to feature", b.products_to_feature)}
        <div className="rounded border border-amber-200 bg-amber-50 p-2">
          {list("Gaps: not in your sources", b.gaps, "Nothing missing")}
          {b.gaps.length > 0 && <p className="mt-1 text-xs text-amber-800">Add these to the Knowledge Base (and approve them) if the article should cover them.</p>}
        </div>
      </div>
    </div>
  );
}

function BriefEditor({ b, onSave, onCancel }: { b: Brief; onSave: (b: Brief) => Promise<void>; onCancel: () => void }) {
  const [f, setF] = useState({
    title: b.title, search_intent: b.search_intent, audience: b.audience, angle: b.angle,
    outline: outlineToText(b.outline), faq: b.faq_questions.join("\n"), facts: b.facts_to_use.join("\n"),
    products: b.products_to_feature.join("\n"), gaps: b.gaps.join("\n"),
  });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <form className="grid gap-3 text-sm md:grid-cols-2" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      try {
        await onSave({
          title: f.title, search_intent: f.search_intent, audience: f.audience, angle: f.angle,
          outline: textToOutline(f.outline), faq_questions: lines(f.faq), facts_to_use: lines(f.facts),
          products_to_feature: lines(f.products), gaps: lines(f.gaps),
        });
      } finally {
        setBusy(false);
      }
    }}>
      <div className="space-y-2">
        <Field label="Title"><input value={f.title} onChange={set("title")} className={INPUT} /></Field>
        <Field label="Search intent"><textarea value={f.search_intent} onChange={set("search_intent")} rows={2} className={INPUT} /></Field>
        <Field label="Audience"><input value={f.audience} onChange={set("audience")} className={INPUT} /></Field>
        <Field label="Angle"><textarea value={f.angle} onChange={set("angle")} rows={2} className={INPUT} /></Field>
        <Field label="Outline" hint="## heading, then - points"><textarea value={f.outline} onChange={set("outline")} rows={12} className={`${INPUT} font-mono text-xs`} /></Field>
      </div>
      <div className="space-y-2">
        <Field label="FAQ questions" hint="one per line"><textarea value={f.faq} onChange={set("faq")} rows={5} className={INPUT} /></Field>
        <Field label="Facts to use" hint="one per line"><textarea value={f.facts} onChange={set("facts")} rows={5} className={INPUT} /></Field>
        <Field label="Products to feature" hint="handles, one per line"><textarea value={f.products} onChange={set("products")} rows={3} className={INPUT} /></Field>
        <Field label="Gaps" hint="one per line"><textarea value={f.gaps} onChange={set("gaps")} rows={3} className={INPUT} /></Field>
        <div className="flex gap-2 pt-1">
          <button type="submit" disabled={busy} className={PRIMARY}>{busy ? "Saving…" : "Save brief"}</button>
          <button type="button" onClick={onCancel} className={BTN}>Cancel</button>
        </div>
      </div>
    </form>
  );
}

function DraftPreview({ d }: { d: Draft }) {
  return (
    <div className="space-y-4">
      <div className="rounded border border-slate-200 bg-slate-50 p-3 text-sm" aria-label="Search result preview">
        <p className="text-xs text-slate-500">…/blogs/{d.slug}</p>
        <p className="text-lg text-blue-800">{d.meta_title}</p>
        <p className="text-slate-600">{d.meta_description}</p>
      </div>
      <article className="prose-mos max-w-3xl">
        <h1>{d.h1}</h1>
        {/* markdownToHtml escapes all text and allows only a few tags and safe links */}
        <div dangerouslySetInnerHTML={{ __html: markdownToHtml(d.body_markdown) }} />
        {d.faq.length > 0 && (
          <>
            <h2>FAQ</h2>
            {d.faq.map((f, i) => <div key={i}><h3>{f.question}</h3><p>{f.answer}</p></div>)}
          </>
        )}
      </article>
    </div>
  );
}

function DraftEditor({ d, onSave, onCancel }: { d: Draft; onSave: (d: Draft) => Promise<void>; onCancel: () => void }) {
  const [f, setF] = useState({ ...d, faqText: faqToText(d.faq) });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <form className="space-y-2 text-sm" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      try {
        const { faqText, ...rest } = f;
        await onSave({ ...rest, faq: textToFaq(faqText) });
      } finally {
        setBusy(false);
      }
    }}>
      <div className="grid gap-2 md:grid-cols-2">
        <Field label="Meta title" hint={lengthHint(f.meta_title.length, 30, 60)}><input value={f.meta_title} onChange={set("meta_title")} className={INPUT} /></Field>
        <Field label="Slug"><input value={f.slug} onChange={set("slug")} className={INPUT} /></Field>
      </div>
      <Field label="Meta description" hint={lengthHint(f.meta_description.length, 120, 160)}><textarea value={f.meta_description} onChange={set("meta_description")} rows={2} className={INPUT} /></Field>
      <Field label="H1"><input value={f.h1} onChange={set("h1")} className={INPUT} /></Field>
      <Field label="Body (Markdown)" hint={`${wordCount(f.body_markdown)} words`}><textarea value={f.body_markdown} onChange={set("body_markdown")} rows={24} className={`${INPUT} font-mono text-xs`} /></Field>
      <Field label="FAQ" hint="Q: question, then A: answer"><textarea value={f.faqText} onChange={set("faqText")} rows={8} className={INPUT} /></Field>
      <p className="text-xs text-slate-500">Saving reruns the fact and SEO checks. An approved article goes back for approval.</p>
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className={PRIMARY}>{busy ? "Saving…" : "Save draft"}</button>
        <button type="button" onClick={onCancel} className={BTN}>Cancel</button>
      </div>
    </form>
  );
}

const LEVEL_STYLE = { error: "text-red-700", warning: "text-amber-700", ok: "text-green-700" };
const LEVEL_ICON = { error: "✕", warning: "!", ok: "✓" };

function ChecksView({ checks }: { checks: Check[] }) {
  if (checks.length === 0) return <p className="text-sm text-slate-500">Checks run when there is a draft.</p>;
  const group = (title: string, prefix: string) => {
    const cs = checks.filter((c) => c.id.startsWith(prefix));
    const order = { error: 0, warning: 1, ok: 2 };
    cs.sort((a, b) => order[a.level] - order[b.level]);
    return (
      <div>
        <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">{title}</h4>
        <ul className="space-y-1 text-sm">
          {cs.map((c) => (
            <li key={c.id} className="flex gap-2">
              <span aria-label={c.level} className={`w-4 shrink-0 text-center font-bold ${LEVEL_STYLE[c.level]}`}>{LEVEL_ICON[c.level]}</span>
              <span>{c.message}{c.items.length > 0 && <span className="text-slate-500"> ({c.items.join(", ")})</span>}</span>
            </li>
          ))}
        </ul>
      </div>
    );
  };
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div>
        {group("Facts and claims", "facts.")}
        <div className="mt-2">{group("", "claims.")}</div>
        <p className="mt-2 text-xs text-slate-500">Every data amount, validity, price and percentage must match a product fact or an approved Knowledge Base entry. A failed fact check blocks approval.</p>
      </div>
      {group("SEO (suggestions)", "seo.")}
    </div>
  );
}

function SourcesView({ s }: { s: Piece["sources"] }) {
  if (!s) return <p className="text-sm text-slate-500">Sources are recorded when the AI writes the brief.</p>;
  return (
    <div className="space-y-4 text-sm">
      <p className="text-xs text-slate-500">Exactly what the AI was given for the latest brief or draft. Nothing else was available to it.</p>
      <div>
        <h4 className="text-xs font-semibold uppercase text-slate-500">Approved Knowledge Base entries ({s.kb.length})</h4>
        {s.kb.length === 0 ? <p className="text-slate-400">None approved for this brand yet.</p> : (
          <ul className="ml-4 list-disc">{s.kb.map((k) => <li key={k.id}>{k.title} <span className="text-xs text-slate-500">({k.type.replace("_", " ")}, version {k.version})</span></li>)}</ul>
        )}
      </div>
      <div>
        <h4 className="text-xs font-semibold uppercase text-slate-500">Product facts ({s.facts.length})</h4>
        {s.facts.length === 0 ? <p className="text-slate-400">No product matched the keyword, so the article can&apos;t quote plans or prices.</p> : (
          <div className="max-h-72 overflow-auto rounded border border-slate-200">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-slate-50 text-left text-slate-500"><tr><th className="px-2 py-1">Product</th><th>Plan</th><th>Data</th><th>Validity</th><th className="pr-2 text-right">Price</th></tr></thead>
              <tbody>
                {s.facts.map((f, i) => (
                  <tr key={i} className="border-t border-slate-100"><td className="px-2 py-1">{f.product_title}</td><td>{f.variant_title}</td><td>{f.data ?? "–"}</td><td>{f.validity ?? "–"}</td><td className="pr-2 text-right">{f.price ?? "–"}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <div>
        <h4 className="text-xs font-semibold uppercase text-slate-500">Search Console queries ({s.queries.length})</h4>
        {s.queries.length === 0 ? <p className="text-slate-400">None matched.</p> : (
          <p className="text-slate-600">{s.queries.map((q) => `${q.query} (${q.impressions.toLocaleString("en-IN")})`).join(" · ")}</p>
        )}
      </div>
    </div>
  );
}

function History({ id, revision }: { id: string; revision: number }) {
  const { data, error } = useApi<Version[]>(`/api/v1/content/pieces/${id}/versions?r=${revision}`, "Could not load history");
  if (error) return <p className="text-sm text-red-700">{error}</p>;
  if (!data) return <div className="py-4"><Spinner /></div>;
  return (
    <ol className="space-y-1 text-sm">
      {data.map((v, i) => (
        <li key={i}>
          <span className="text-slate-500">{new Date(v.created_at).toLocaleString()} · </span>
          <span className="font-medium">{EVENT_TEXT[v.event] ?? v.event}</span>
          <span className="text-slate-500"> · {v.changed_by_email ?? "AI"} · revision {v.revision}</span>
          {v.note && <span className="text-slate-500">: {v.note}</span>}
        </li>
      ))}
    </ol>
  );
}

type ViewTab = "brief" | "draft" | "checks" | "sources" | "history";

function ArticleView({ id, onBack }: { id: string; onBack: () => void }) {
  const [reload, setReload] = useState(0);
  const { data: p, error } = useApi<Piece>(`/api/v1/content/pieces/${id}?r=${reload}`, "Could not load the article");
  const [tab, setTab] = useState<ViewTab | null>(null);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [note, setNote] = useState("");

  useEffect(() => {
    if (!p?.job) return;
    const t = setTimeout(() => setReload((r) => r + 1), POLL_MS);
    return () => clearTimeout(t);
  }, [p]);

  if (error) return <p className="text-sm text-red-700">{error}</p>;
  if (!p) return <LoadingBlock label="Loading article…" />;
  const current: ViewTab = tab ?? (p.draft ? "draft" : "brief");

  const act = async (path: string, method: string, body: unknown) => {
    setBusy(true);
    setActionError(null);
    try {
      await api(`/api/v1/content/pieces/${p.id}${path}`, { method, body: JSON.stringify(body) });
      setEditing(false);
      setNote("");
      setReload((r) => r + 1);
    } catch (e) {
      setActionError(message(e, "That didn't work"));
    } finally {
      setBusy(false);
    }
  };
  const generate = (job: "brief" | "draft") => {
    if (job === "brief" && p.draft && !window.confirm("Writing a new brief replaces the current draft (it stays in History). Continue?")) return;
    setTab(job);
    void act("/generate", "POST", { job });
  };
  const errors = p.checks.filter((c) => c.level === "error").length;
  const warnings = p.checks.filter((c) => c.level === "warning").length;
  const tabs: [ViewTab, string][] = [
    ["brief", "Brief"], ["draft", "Draft"], ["checks", `Checks${p.checks.length ? ` (${errors ? `${errors} to fix` : "facts OK"})` : ""}`],
    ["sources", "Sources"], ["history", "History"],
  ];

  return (
    <div className="space-y-4">
      <button type="button" onClick={onBack} className="text-sm text-blue-700 hover:underline">← All articles</button>
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-xl font-semibold">{p.title}</h2>
          <p className="text-sm text-slate-500">
            Keyword <span className="font-medium text-slate-700">{p.target_keyword}</span> · revision {p.revision} · AI cost US${Number(p.ai_cost_usd).toFixed(2)}
            {p.approved_by_email && ` · approved by ${p.approved_by_email}${p.approved_at ? ` on ${new Date(p.approved_at).toLocaleDateString()}` : ""}`}
          </p>
        </div>
        <StatusPill p={p} />
      </div>

      {p.job && (
        <div role="status" className="flex items-center gap-3 rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">
          <Spinner className="h-5 w-5" />
          {p.job === "brief" ? "Writing the brief. This usually takes under a minute." : "Writing the draft. This usually takes one to three minutes."} This page updates by itself.
        </div>
      )}
      {p.last_error && !p.job && <p className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{p.last_error}</p>}
      {actionError && <p className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{actionError}</p>}

      {!p.job && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {p.can_edit && <button type="button" disabled={busy} onClick={() => generate("brief")} className={BTN}>{p.brief ? "Rewrite brief" : "Write brief"}</button>}
          {p.can_edit && p.brief && <button type="button" disabled={busy} onClick={() => generate("draft")} className={p.draft ? BTN : PRIMARY}>{p.draft ? "Rewrite draft" : "Write draft from brief"}</button>}
          {p.draft && (
            <>
              <button type="button" onClick={() => download(`${p.draft!.slug || "article"}.md`, draftToMarkdown(p.draft!), "text/markdown")} className={BTN}>Download .md</button>
              <button type="button" onClick={async () => { await navigator.clipboard.writeText(draftToHtml(p.draft!)); setCopied(true); setTimeout(() => setCopied(false), 2000); }} className={BTN}>
                {copied ? "Copied" : "Copy HTML"}
              </button>
            </>
          )}
          {p.can_approve && (p.status === "draft_ready" || p.status === "brief_ready" || p.status === "new") && (
            <div className="ml-auto flex items-center gap-2">
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" aria-label="Decision note" className="w-48 rounded border border-slate-300 px-2 py-1" />
              {p.status === "draft_ready" && (
                <button type="button" disabled={busy || errors > 0} onClick={() => act("/decision", "POST", { decision: "approve", note })} className={PRIMARY}
                  title={errors > 0 ? "Fix the failed fact checks first" : "Mark ready to publish"}>Approve</button>
              )}
              <button type="button" disabled={busy} onClick={() => act("/decision", "POST", { decision: "reject", note })} className={BTN}>Reject</button>
            </div>
          )}
          {p.can_edit && (p.status === "approved" || p.status === "rejected") && (
            <button type="button" disabled={busy} onClick={() => act("/decision", "POST", { decision: "reopen" })} className={`ml-auto ${BTN}`}>Reopen</button>
          )}
        </div>
      )}
      {p.status === "approved" && (
        <p className="rounded border border-green-200 bg-green-50 p-3 text-sm text-green-800">
          Approved and ready to publish. Copy the HTML into a new Shopify blog post (or download the .md); nothing is posted automatically.
        </p>
      )}

      <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-200 text-sm">
        {tabs.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={current === key} onClick={() => { setTab(key); setEditing(false); }}
            className={`inline-flex items-center gap-1.5 -mb-px border-b-2 px-3 py-1.5 ${current === key ? "border-slate-900 font-medium" : "border-transparent text-slate-500 hover:text-slate-800"} ${key === "checks" && errors ? "text-red-700" : ""}`}>
            <TabIcon name={key} />
            {label}
          </button>
        ))}
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-4">
        {current === "brief" && (!p.brief ? <p className="text-sm text-slate-500">{p.job === "brief" ? "The brief is being written…" : "No brief yet."}</p>
          : editing ? <BriefEditor b={p.brief} onCancel={() => setEditing(false)} onSave={(b) => act("/brief", "PUT", { brief: b })} />
          : (
            <>
              {p.can_edit && !p.job && <button type="button" onClick={() => setEditing(true)} className={`float-right ${BTN} text-sm`}>Edit brief</button>}
              <BriefView b={p.brief} />
            </>
          ))}
        {current === "draft" && (!p.draft ? <p className="text-sm text-slate-500">{p.job === "draft" ? "The draft is being written…" : p.brief ? "No draft yet. Review the brief, then use Write draft from brief." : "Write the brief first."}</p>
          : editing ? <DraftEditor d={p.draft} onCancel={() => setEditing(false)} onSave={(d) => act("/draft", "PUT", { draft: d })} />
          : (
            <>
              <div className="mb-3 flex items-center gap-2 text-sm">
                <ChecksBadge errors={errors} warnings={warnings} />
                {errors > 0 && <button type="button" onClick={() => setTab("checks")} className="text-xs text-blue-700 hover:underline">See checks</button>}
                <span className="text-xs text-slate-500">{wordCount(p.draft.body_markdown)} words</span>
                {p.can_edit && !p.job && <button type="button" onClick={() => setEditing(true)} className={`ml-auto ${BTN}`}>Edit draft</button>}
              </div>
              <DraftPreview d={p.draft} />
            </>
          ))}
        {current === "checks" && <ChecksView checks={p.checks} />}
        {current === "sources" && <SourcesView s={p.sources} />}
        {current === "history" && <History id={p.id} revision={p.revision * 100 + reload} />}
      </div>
    </div>
  );
}

export default function ContentPage() {
  const { me, brand } = useSession();
  const [picked, setPicked] = useState<string>("");
  const [open, setOpen] = useState<string | null>(null);
  if (!me) return null;
  const visible = me.brands.filter((b) => b.permissions.includes("dashboard.view"));
  const brandId = brand?.id ?? (picked || visible[0]?.id || "");
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1">
          <h1 className="text-2xl font-semibold">Content Studio</h1>
          <p className="text-sm text-slate-500">
            From keyword to an approved article: the AI writes a brief and a draft from your approved Knowledge Base and Shopify products, every number is checked, and a person approves it. Nothing is published automatically.
          </p>
        </div>
        {!brand && visible.length > 1 && (
          <select value={brandId} onChange={(e) => { setPicked(e.target.value); setOpen(null); }} aria-label="Brand" className="rounded border border-slate-300 px-2 py-1 text-sm">
            {visible.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        )}
      </div>
      {!brandId ? <p className="text-sm text-slate-500">You don&apos;t have access to any brand.</p>
        : open ? <ArticleView key={open} id={open} onBack={() => setOpen(null)} />
        : <ArticleList key={brandId} brandId={brandId} onOpen={setOpen} />}
    </section>
  );
}
