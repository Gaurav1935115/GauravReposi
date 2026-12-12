"use client";

import { Fragment, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Check } from "@/lib/content";
import {
  adGroups, cleanUrl, DEFAULT_AD_FILTERS, DESCRIPTION_MAX, displayLength, distinct, editorCsv, HEADLINE_MAX,
  matchesAd, PATH_MAX, SET_STATUS_STYLE, setStatusLabel, STRENGTH_STYLE, titleCase, VERDICT_STYLE, VERDICT_TEXT,
  type Ad, type AdCopy, type AdFilters, type AssetStat, type CopySet, type Library, type SetList, type SetSummary,
} from "@/lib/creative";
import { downloadCsv } from "@/lib/csv";
import { fmtAds } from "@/lib/googleAds";
import { relativeTime } from "@/lib/integrations";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing, Spinner } from "@/components/Spinner";
import { useSortable, type Column } from "@/components/SortableTable";
import { TabIcon } from "@/components/TabIcon";

const POLL_MS = 4000;
const BTN = "rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 disabled:opacity-50";
const PRIMARY = "rounded bg-slate-900 px-3 py-1 text-white disabled:opacity-50";
const INPUT = "w-full rounded border border-slate-300 bg-white px-2 py-1";
const SELECT = "rounded border border-slate-300 bg-white px-2 py-1";
const LANGUAGES = [["en", "English"], ["hi", "Hindi"], ["fr", "French"], ["de", "German"], ["es", "Spanish"], ["it", "Italian"], ["ar", "Arabic"]];

function message(e: unknown, fallback: string) {
  return e instanceof ApiError ? e.message : fallback;
}

function Verdict({ v }: { v: string }) {
  return <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${VERDICT_STYLE[v] ?? VERDICT_STYLE.UNRATED}`}>{VERDICT_TEXT[v] ?? v}</span>;
}

function AssetChip({ text, label, pinned }: { text: string; label: string; pinned?: string | null }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs ${VERDICT_STYLE[label] ?? VERDICT_STYLE.UNRATED} border-transparent`}
      title={`${VERDICT_TEXT[label] ?? label}${pinned ? ` · pinned to ${pinned.replace("_", " ").toLowerCase()}` : ""}`}>
      {text}
      {pinned && <span className="text-[10px] opacity-70">📌</span>}
    </span>
  );
}

// --- ad library ----------------------------------------------------------------------------------

function AdsTable({ lib, canEdit, onWrite }: { lib: Library; canEdit: boolean; onWrite: (a: Ad) => void }) {
  const [f, setF] = useState<AdFilters>(DEFAULT_AD_FILTERS);
  const [open, setOpen] = useState<string | null>(null);
  const cur = lib.currency;
  const domains = useMemo(() => distinct(lib.ads.map((a) => a.domain)), [lib]);
  const statuses = useMemo(() => distinct(lib.ads.map((a) => a.status)), [lib]);
  const strengths = useMemo(() => distinct(lib.ads.map((a) => a.ad_strength)), [lib]);
  const rows = useMemo(() => lib.ads.filter((a) => matchesAd(a, f)), [lib, f]);
  const columns = useMemo((): Column<Ad>[] => [
    { key: "ad", label: "Ad", value: (a) => `${a.campaign ?? ""} / ${a.ad_group ?? ""}`, className: "px-3 py-2" },
    { key: "status", label: "Status", value: (a) => a.status },
    { key: "strength", label: "Ad strength", value: (a) => a.ad_strength },
    { key: "page", label: "Landing page", value: (a) => a.final_url },
    { key: "cost", label: "Cost", value: (a) => a.cost, first: "desc", className: "text-right" },
    { key: "clicks", label: "Clicks", value: (a) => a.clicks, first: "desc", className: "text-right" },
    { key: "ctr", label: "CTR", value: (a) => a.ctr, first: "desc", className: "text-right" },
    { key: "conv", label: "Conv.", value: (a) => a.conversions, first: "desc", className: "text-right" },
    { key: "cpa", label: "CPA", value: (a) => a.cpa, className: "text-right" },
    { key: "roas", label: "ROAS", value: (a) => a.roas, first: "desc", className: "pr-3 text-right" },
    { key: "headlines", label: "Headlines", exportValue: (a) => a.headlines.map((h) => `${h.text} [${h.label}]`).join(" | ") },
    { key: "descriptions", label: "Descriptions", exportValue: (a) => a.descriptions.map((h) => `${h.text} [${h.label}]`).join(" | ") },
  ], []);
  const shown = columns.filter((c) => c.key !== "headlines" && c.key !== "descriptions");
  const { page, pager, header, exportButton } = useSortable(rows, columns, { key: "cost", dir: "desc" });
  const set = (k: keyof AdFilters) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <select value={f.status} onChange={set("status")} aria-label="Status" className={SELECT}>
          <option value="all">All statuses</option>
          {statuses.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
        </select>
        <select value={f.domain} onChange={set("domain")} aria-label="Website" className={SELECT}>
          <option value="all">All websites</option>
          {domains.map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
        <select value={f.strength} onChange={set("strength")} aria-label="Ad strength" className={SELECT}>
          <option value="all">Any ad strength</option>
          {strengths.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
        </select>
        <input value={f.q} onChange={set("q")} placeholder="Search campaign, ad group, headline" aria-label="Search ads" className="w-72 rounded border border-slate-300 px-2 py-1" />
        <span className="text-xs text-slate-500">{rows.length.toLocaleString("en-IN")} of {lib.total_ads.toLocaleString("en-IN")} ads</span>
        <div className="ml-auto">{exportButton("creative-ads.csv")}</div>
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>{shown.map((c) => header(c, { scope: "col" }))}</tr></thead>
          <tbody>
            {page.map((a) => (
              <Fragment key={a.ad_id}>
                <tr className="cursor-pointer border-t border-slate-100 hover:bg-slate-50" onClick={() => setOpen(open === a.ad_id ? null : a.ad_id)}>
                  <td className="px-3 py-2">
                    <span className="mr-1 text-slate-400">{open === a.ad_id ? "▾" : "▸"}</span>
                    <span className="font-medium">{a.ad_group ?? a.ad_group_id}</span>
                    <p className="text-xs text-slate-500">{a.campaign}</p>
                  </td>
                  <td className="pr-3 text-xs">{titleCase(a.status)}</td>
                  <td className={`pr-3 text-xs font-medium ${STRENGTH_STYLE[a.ad_strength ?? ""] ?? "text-slate-500"}`}>{titleCase(a.ad_strength)}</td>
                  <td className="max-w-[16rem] truncate pr-3 text-xs" title={a.final_url ?? ""}>
                    {a.final_url ? <a href={a.final_url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="text-blue-700 hover:underline">{cleanUrl(a.final_url).replace(/^https?:\/\//, "")}</a> : "–"}
                  </td>
                  <td className="text-right">{fmtAds(a.cost, "money", cur)}</td>
                  <td className="text-right">{fmtAds(a.clicks, "count")}</td>
                  <td className="text-right">{fmtAds(a.ctr, "percent")}</td>
                  <td className="text-right">{fmtAds(a.conversions, "count")}</td>
                  <td className="text-right">{fmtAds(a.cpa, "money", cur)}</td>
                  <td className="pr-3 text-right">{fmtAds(a.roas, "ratio")}</td>
                </tr>
                {open === a.ad_id && (
                  <tr className="bg-slate-50/60">
                    <td colSpan={shown.length} className="space-y-2 px-6 py-3">
                      <div>
                        <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">Headlines ({a.headlines.length})</h4>
                        <div className="flex flex-wrap gap-1">{a.headlines.map((h, i) => <AssetChip key={i} {...h} />)}</div>
                      </div>
                      <div>
                        <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">Descriptions ({a.descriptions.length})</h4>
                        <div className="flex flex-wrap gap-1">{a.descriptions.map((h, i) => <AssetChip key={i} {...h} />)}</div>
                      </div>
                      <div className="flex items-center gap-3 text-xs text-slate-500">
                        <span>Display path: /{[a.path1, a.path2].filter(Boolean).join("/") || "–"}</span>
                        <span>Approval: {titleCase(a.approval_status)}</span>
                        {canEdit && <button type="button" onClick={() => onWrite(a)} className={`ml-auto ${BTN} text-slate-800`}>Write new copy for this ad group</button>}
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {pager}
    </div>
  );
}

function AssetsTable({ items, kind, currency }: { items: AssetStat[]; kind: "headline" | "description"; currency: string | null }) {
  const [verdict, setVerdict] = useState("all");
  const [q, setQ] = useState("");
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return items.filter((s) => (verdict === "all" || s.verdict === verdict) && (!needle || s.text.toLowerCase().includes(needle)));
  }, [items, verdict, q]);
  const max = kind === "headline" ? HEADLINE_MAX : DESCRIPTION_MAX;
  const columns = useMemo((): Column<AssetStat>[] => [
    { key: "text", label: kind === "headline" ? "Headline" : "Description", value: (s) => s.text, className: "px-3 py-2" },
    { key: "len", label: "Length", value: (s) => displayLength(s.text), className: "text-right" },
    { key: "verdict", label: "Google rating", value: (s) => ["BEST", "GOOD", "LEARNING", "UNRATED", "LOW"].indexOf(s.verdict), exportValue: (s) => VERDICT_TEXT[s.verdict] },
    { key: "best", label: "Best", value: (s) => s.best, first: "desc", className: "text-right" },
    { key: "good", label: "Good", value: (s) => s.good, first: "desc", className: "text-right" },
    { key: "low", label: "Low", value: (s) => s.low, first: "desc", className: "text-right" },
    { key: "ads", label: "Ads using it", value: (s) => s.ads, first: "desc", className: "text-right" },
    { key: "cost", label: "Spend of those ads", value: (s) => s.cost, first: "desc", className: "text-right" },
    { key: "conv", label: "Their conv.", value: (s) => s.conversions, first: "desc", className: "pr-3 text-right" },
  ], [kind]);
  const { page, pager, header, exportButton } = useSortable(rows, columns);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <select value={verdict} onChange={(e) => setVerdict(e.target.value)} aria-label="Google rating" className={SELECT}>
          <option value="all">Any rating</option>
          {["BEST", "GOOD", "LOW", "LEARNING", "UNRATED"].map((v) => <option key={v} value={v}>{VERDICT_TEXT[v]}</option>)}
        </select>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${kind}s`} aria-label={`Search ${kind}s`} className="w-64 rounded border border-slate-300 px-2 py-1" />
        <span className="text-xs text-slate-500">{rows.length.toLocaleString("en-IN")} distinct {kind}s</span>
        <div className="ml-auto">{exportButton(`creative-${kind}s.csv`)}</div>
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>{columns.map((c) => header(c, { scope: "col" }))}</tr></thead>
          <tbody>
            {page.map((s) => (
              <tr key={s.text} className="border-t border-slate-100">
                <td className="px-3 py-2">{s.text}</td>
                <td className={`pr-3 text-right text-xs ${displayLength(s.text) > max ? "text-red-700" : "text-slate-500"}`}>{displayLength(s.text)}</td>
                <td className="pr-3"><Verdict v={s.verdict} /></td>
                <td className="text-right">{s.best || "–"}</td>
                <td className="text-right">{s.good || "–"}</td>
                <td className="text-right">{s.low || "–"}</td>
                <td className="text-right" title={`${s.enabled_ads} enabled`}>{s.ads}</td>
                <td className="text-right">{fmtAds(s.cost, "money", currency)}</td>
                <td className="pr-3 text-right">{fmtAds(s.conversions, "count")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pager}
      <p className="text-xs text-slate-500">
        Best, Good and Low count how many ads Google rated this {kind} that way. Spend and conversions belong to the ads that use it, not to the {kind} itself: Google doesn&apos;t report them per asset.
      </p>
    </div>
  );
}

// --- ad copy -------------------------------------------------------------------------------------

type Prefill = { keyword: string; final_url: string; ad_group_id: string; ad_group_name: string; campaign_name: string };
const EMPTY: Prefill = { keyword: "", final_url: "", ad_group_id: "", ad_group_name: "", campaign_name: "" };

function NewSet({ brandId, lib, prefill, onCreated, onCancel }: {
  brandId: string; lib: Library | undefined; prefill: Prefill; onCreated: (id: string) => void; onCancel: () => void;
}) {
  const [f, setF] = useState({ ...prefill, name: "", notes: "", language: "en" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const groups = useMemo(() => adGroups(lib?.ads ?? []).slice(0, 300), [lib]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const pickGroup = (id: string) => {
    const g = groups.find((x) => x.id === id);
    setF((x) => ({ ...x, ad_group_id: id, ad_group_name: g?.name ?? "", campaign_name: g?.campaign ?? "", final_url: x.final_url || cleanUrl(g?.final_url ?? null) }));
  };
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const s = await api<CopySet>("/api/v1/creative/sets", { method: "POST", body: JSON.stringify({ brand_id: brandId, ...f }) });
      onCreated(s.id);
    } catch (e) {
      setError(message(e, "Could not create the ad copy"));
      setBusy(false);
    }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="space-y-2 rounded-lg border border-slate-200 bg-white p-4 text-sm">
      <h2 className="font-semibold">New ad copy</h2>
      <label className="block">
        <span className="text-xs text-slate-500">Keyword or theme</span>
        <input value={f.keyword} onChange={set("keyword")} required minLength={2} maxLength={200} placeholder="e.g. japan esim" className={INPUT} />
      </label>
      <label className="block">
        <span className="text-xs text-slate-500">For ad group (optional; its best assets guide the AI)</span>
        <select value={f.ad_group_id} onChange={(e) => pickGroup(e.target.value)} className={`${SELECT} w-full`} aria-label="Ad group">
          <option value="">New ad group</option>
          {groups.map((g) => <option key={g.id} value={g.id}>{g.name} · {g.campaign}</option>)}
        </select>
      </label>
      <label className="block">
        <span className="text-xs text-slate-500">Landing page</span>
        <input value={f.final_url} onChange={set("final_url")} type="url" placeholder="https://…" className={INPUT} />
      </label>
      <div className="grid grid-cols-2 gap-2">
        <label className="block">
          <span className="text-xs text-slate-500">Name (optional)</span>
          <input value={f.name} onChange={set("name")} maxLength={300} className={INPUT} />
        </label>
        <label className="block">
          <span className="text-xs text-slate-500">Language</span>
          <select value={f.language} onChange={set("language")} className={`${SELECT} w-full`} aria-label="Language">
            {LANGUAGES.map(([c, n]) => <option key={c} value={c}>{n}</option>)}
          </select>
        </label>
      </div>
      <label className="block">
        <span className="text-xs text-slate-500">Notes for the writer (optional): offer, tone, what to stress</span>
        <textarea value={f.notes} onChange={set("notes")} maxLength={4000} rows={3} className={INPUT} />
      </label>
      <p className="text-xs text-slate-500">
        The AI writes 15 headlines and 4 descriptions from your approved Knowledge Base, Shopify plans and the ad assets Google rates best in your account. Every number is checked before you can approve.
      </p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      <div className="flex gap-2">
        <button type="submit" disabled={busy || f.keyword.trim().length < 2} className={PRIMARY}>{busy ? "Creating…" : "Create and write copy"}</button>
        <button type="button" onClick={onCancel} className={BTN}>Cancel</button>
      </div>
    </form>
  );
}

function StatusPill({ s }: { s: Pick<SetSummary, "status" | "job"> }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-semibold ${s.job ? "bg-blue-50 text-blue-800" : SET_STATUS_STYLE[s.status]}`}>
      {s.job && <Spinner className="h-3 w-3" />}
      {setStatusLabel(s)}
    </span>
  );
}

function SetsList({ brandId, lib, prefill, onOpen, onPrefillUsed }: {
  brandId: string; lib: Library | undefined; prefill: Prefill | null; onOpen: (id: string) => void; onPrefillUsed: () => void;
}) {
  const { me } = useSession();
  const [reload, setReload] = useState(0);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("all");
  const [adding, setAdding] = useState(false);
  const { data, error, loading } = useApi<SetList>(`/api/v1/creative/sets?brand_id=${brandId}&r=${reload}`, "Could not load ad copy");
  const canEdit = me?.brands.some((b) => b.id === brandId && b.permissions.includes("content.edit")) ?? false;
  const running = data?.sets.some((s) => s.job) ?? false;
  useEffect(() => {
    if (!running) return;
    const t = setTimeout(() => setReload((r) => r + 1), POLL_MS);
    return () => clearTimeout(t);
  }, [running, data]);
  const columns = useMemo((): Column<SetSummary>[] => [
    { key: "name", label: "Ad copy", value: (s) => s.name, className: "px-3 py-2" },
    { key: "keyword", label: "Keyword", value: (s) => s.keyword },
    { key: "group", label: "Ad group", value: (s) => s.ad_group_name ?? "" },
    { key: "status", label: "Status", value: (s) => setStatusLabel(s) },
    { key: "assets", label: "Assets", value: (s) => s.headlines, exportValue: (s) => `${s.headlines} headlines, ${s.descriptions} descriptions` },
    { key: "checks", label: "Checks", value: (s) => s.errors * 1000 + s.warnings, exportValue: (s) => `${s.errors} errors, ${s.warnings} warnings` },
    { key: "updated", label: "Updated", value: (s) => s.updated_at, first: "desc", className: "pr-3" },
  ], []);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (data?.sets ?? []).filter((s) => (status === "all" || s.status === status) && (!needle || `${s.name} ${s.keyword} ${s.ad_group_name ?? ""}`.toLowerCase().includes(needle)));
  }, [data, q, status]);
  const { page, pager, header, exportButton } = useSortable(rows, columns);
  const showForm = canEdit && (adding || !!prefill);
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_24rem]">
      <div className="space-y-3">
        {data && !data.ai_configured && (
          <p className="rounded border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">AI writing is off: the Claude API key isn&apos;t set up for this environment.</p>
        )}
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status" className={SELECT}>
            <option value="all">All statuses</option>
            <option value="draft_ready">Ready for review</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="new">New</option>
          </select>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, keyword, ad group" aria-label="Search ad copy" className="w-64 rounded border border-slate-300 px-2 py-1" />
          <Refreshing on={running} label="Writing in progress, this list updates by itself" />
          <Refreshing on={loading && !!data && !running} label="Loading…" />
          <div className="ml-auto flex gap-2">
            {canEdit && !showForm && <button type="button" onClick={() => setAdding(true)} className={PRIMARY}>New ad copy</button>}
            {exportButton("creative-ad-copy.csv")}
          </div>
        </div>
        {error && <p role="status" className="text-sm text-red-700">{error}</p>}
        {!data && !error && <LoadingBlock label="Loading ad copy…" />}
        {data && data.sets.length === 0 && (
          <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-500">
            No ad copy yet.{canEdit && " Start with New ad copy, or open an ad in the Ads tab and choose Write new copy for this ad group."}
          </p>
        )}
        {rows.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>{columns.map((c) => header(c, { scope: "col" }))}</tr></thead>
              <tbody>
                {page.map((s) => (
                  <tr key={s.id} className="border-t border-slate-100 hover:bg-slate-50">
                    <td className="px-3 py-2">
                      <button type="button" onClick={() => onOpen(s.id)} className="text-left font-medium text-blue-700 hover:underline">{s.name}</button>
                      {s.last_error && <p className="text-xs text-red-700">{s.last_error}</p>}
                    </td>
                    <td className="pr-3 text-slate-600">{s.keyword}</td>
                    <td className="pr-3 text-xs text-slate-600">{s.ad_group_name ?? <span className="text-slate-400">new</span>}</td>
                    <td className="pr-3"><StatusPill s={s} /></td>
                    <td className="pr-3 text-xs text-slate-600">{s.headlines ? `${s.headlines} + ${s.descriptions}` : "–"}</td>
                    <td className="pr-3 text-xs">
                      {s.errors > 0 && <span className="font-semibold text-red-700">{s.errors} to fix</span>}
                      {s.errors === 0 && s.warnings > 0 && <span className="text-amber-700">{s.warnings} suggestions</span>}
                      {s.errors === 0 && s.warnings === 0 && <span className="text-slate-400">–</span>}
                    </td>
                    <td className="pr-3 text-xs text-slate-500">{relativeTime(s.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pager}
      </div>
      <div>
        {showForm && (
          <NewSet key={JSON.stringify(prefill)} brandId={brandId} lib={lib} prefill={prefill ?? EMPTY}
            onCancel={() => { setAdding(false); onPrefillUsed(); }}
            onCreated={(id) => { setAdding(false); onPrefillUsed(); setReload((r) => r + 1); onOpen(id); }} />
        )}
        {!showForm && (
          <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">
            <h2 className="font-semibold text-slate-900">How it works</h2>
            <ol className="ml-4 mt-2 list-decimal space-y-1">
              <li>Pick a keyword and landing page, or start from an existing ad group.</li>
              <li>The AI writes headlines and descriptions; anything over Google&apos;s limits is dropped.</li>
              <li>Checks flag lengths, duplicates, policy basics and any number not in your sources.</li>
              <li>Edit, approve, then export for Google Ads Editor. The ad goes in paused; nothing is sent to Google Ads from here.</li>
            </ol>
          </div>
        )}
      </div>
    </div>
  );
}

function AdPreview({ ad, url }: { ad: AdCopy; url: string | null }) {
  let host = "";
  try { host = url ? new URL(url).hostname.replace(/^www\./, "") : ""; } catch { host = ""; }
  const path = [ad.path1, ad.path2].filter(Boolean).join("/");
  return (
    <div className="max-w-xl rounded-lg border border-slate-200 bg-white p-3 text-sm shadow-sm" aria-label="Search ad preview">
      <p className="text-xs text-slate-600"><span className="font-semibold">Sponsored</span> · {host || "your-site.com"}{path && `/${path}`}</p>
      <p className="text-lg leading-snug text-blue-800">{ad.headlines.slice(0, 3).join(" | ")}</p>
      <p className="text-slate-600">{ad.descriptions.slice(0, 2).join(" ")}</p>
      <p className="mt-1 text-[11px] text-slate-400">One possible combination: Google mixes headlines and descriptions.</p>
    </div>
  );
}

function ListEditor({ label, items, max, limit, onChange }: { label: string; items: string[]; max: number; limit: number; onChange: (v: string[]) => void }) {
  return (
    <div>
      <h4 className="mb-1 flex justify-between text-xs font-semibold uppercase text-slate-500"><span>{label} ({items.length}/{max})</span><span className="normal-case font-normal">up to {limit} characters</span></h4>
      <ul className="space-y-1">
        {items.map((t, i) => {
          const n = displayLength(t);
          return (
            <li key={i} className="flex items-center gap-2">
              <input value={t} onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))} aria-label={`${label} ${i + 1}`} className={INPUT} />
              <span className={`w-10 shrink-0 text-right text-xs ${n > limit ? "font-semibold text-red-700" : "text-slate-500"}`}>{n}/{limit}</span>
              <button type="button" onClick={() => onChange(items.filter((_, j) => j !== i))} aria-label={`Remove ${label.toLowerCase()} ${i + 1}`} className="text-xs text-slate-400 hover:text-red-700">✕</button>
            </li>
          );
        })}
      </ul>
      {items.length < max && <button type="button" onClick={() => onChange([...items, ""])} className="mt-1 text-xs text-blue-700 hover:underline">+ Add</button>}
    </div>
  );
}

function CopyEditor({ s, onSave, onCancel }: { s: CopySet; onSave: (ad: AdCopy, url: string) => Promise<void>; onCancel: () => void }) {
  const [ad, setAd] = useState<AdCopy>(s.ad ?? { headlines: [], descriptions: [], path1: "", path2: "" });
  const [url, setUrl] = useState(s.final_url ?? "");
  const [busy, setBusy] = useState(false);
  return (
    <form className="space-y-4 text-sm" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      try { await onSave({ ...ad, headlines: ad.headlines.filter((h) => h.trim()), descriptions: ad.descriptions.filter((d) => d.trim()) }, url); } finally { setBusy(false); }
    }}>
      <label className="block">
        <span className="text-xs text-slate-500">Landing page</span>
        <input value={url} onChange={(e) => setUrl(e.target.value)} type="url" placeholder="https://…" className={INPUT} />
      </label>
      <div className="grid gap-4 md:grid-cols-2">
        <ListEditor label="Headlines" items={ad.headlines} max={15} limit={HEADLINE_MAX} onChange={(headlines) => setAd({ ...ad, headlines })} />
        <div className="space-y-4">
          <ListEditor label="Descriptions" items={ad.descriptions} max={4} limit={DESCRIPTION_MAX} onChange={(descriptions) => setAd({ ...ad, descriptions })} />
          <div className="grid grid-cols-2 gap-2">
            {(["path1", "path2"] as const).map((k, i) => (
              <label key={k} className="block">
                <span className="flex justify-between text-xs text-slate-500"><span>Path {i + 1}</span><span className={ad[k].length > PATH_MAX ? "text-red-700" : ""}>{ad[k].length}/{PATH_MAX}</span></span>
                <input value={ad[k]} onChange={(e) => setAd({ ...ad, [k]: e.target.value })} className={INPUT} />
              </label>
            ))}
          </div>
        </div>
      </div>
      <p className="text-xs text-slate-500">Saving reruns the checks. Approved copy goes back for approval.</p>
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className={PRIMARY}>{busy ? "Saving…" : "Save copy"}</button>
        <button type="button" onClick={onCancel} className={BTN}>Cancel</button>
      </div>
    </form>
  );
}

const LEVEL_STYLE = { error: "text-red-700", warning: "text-amber-700", ok: "text-green-700" };
const LEVEL_ICON = { error: "✕", warning: "!", ok: "✓" };

function ChecksList({ checks }: { checks: Check[] }) {
  const order = { error: 0, warning: 1, ok: 2 };
  const sorted = [...checks].sort((a, b) => order[a.level] - order[b.level]);
  if (!sorted.length) return <p className="text-sm text-slate-500">Checks run when there is copy.</p>;
  return (
    <ul className="space-y-1 text-sm">
      {sorted.map((c) => (
        <li key={c.id} className="flex gap-2">
          <span aria-label={c.level} className={`w-4 shrink-0 text-center font-bold ${LEVEL_STYLE[c.level]}`}>{LEVEL_ICON[c.level]}</span>
          <span>{c.message}{c.items.length > 0 && <span className="text-slate-500"> ({c.items.join(", ")})</span>}</span>
        </li>
      ))}
    </ul>
  );
}

function Sources({ s }: { s: CopySet["sources"] }) {
  if (!s) return <p className="text-sm text-slate-500">Sources are recorded when the AI writes the copy.</p>;
  const ex = s.examples ?? {};
  const list = (title: string, items: string[] | undefined) => (
    <div>
      <h4 className="text-xs font-semibold uppercase text-slate-500">{title} ({items?.length ?? 0})</h4>
      {items?.length ? <p className="text-slate-600">{items.join(" · ")}</p> : <p className="text-slate-400">None</p>}
    </div>
  );
  return (
    <div className="space-y-3 text-sm">
      <p className="text-xs text-slate-500">Exactly what the AI was given for the latest copy.</p>
      {list("Approved Knowledge Base entries", s.kb.map((k) => `${k.title} (v${k.version})`))}
      {list("Product facts", s.facts.map((f) => `${f.product_title}: ${f.variant_title}${f.price ? ` at ${f.price}` : ""}`))}
      {list("Headlines Google rates Best or Good", ex.strong_headlines)}
      {list("Headlines Google rates Low (avoided)", ex.weak_headlines)}
      {list("Descriptions Google rates Best or Good", ex.strong_descriptions)}
      {s.dropped && (s.dropped.headlines.length + s.dropped.descriptions.length > 0) && list("Dropped: over the limit or repeated", [...s.dropped.headlines, ...s.dropped.descriptions])}
    </div>
  );
}

function SetView({ id, onBack }: { id: string; onBack: () => void }) {
  const [reload, setReload] = useState(0);
  const { data: s, error } = useApi<CopySet>(`/api/v1/creative/sets/${id}?r=${reload}`, "Could not load the ad copy");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  useEffect(() => {
    if (!s?.job) return;
    const t = setTimeout(() => setReload((r) => r + 1), POLL_MS);
    return () => clearTimeout(t);
  }, [s]);
  if (error) return <p className="text-sm text-red-700">{error}</p>;
  if (!s) return <LoadingBlock label="Loading ad copy…" />;
  const act = async (path: string, method: string, body: unknown) => {
    setBusy(true);
    setActionError(null);
    try {
      await api(`/api/v1/creative/sets/${s.id}${path}`, { method, body: JSON.stringify(body) });
      setEditing(false);
      setNote("");
      setReload((r) => r + 1);
    } catch (e) {
      setActionError(message(e, "That didn't work"));
    } finally {
      setBusy(false);
    }
  };
  const errors = s.checks.filter((c) => c.level === "error").length;
  return (
    <div className="space-y-4">
      <button type="button" onClick={onBack} className="text-sm text-blue-700 hover:underline">← All ad copy</button>
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-xl font-semibold">{s.name}</h2>
          <p className="text-sm text-slate-500">
            Keyword <span className="font-medium text-slate-700">{s.keyword}</span>
            {s.ad_group_name && <> · ad group <span className="font-medium text-slate-700">{s.ad_group_name}</span>{s.campaign_name && ` (${s.campaign_name})`}</>}
            {" "}· revision {s.revision} · AI cost US${Number(s.ai_cost_usd).toFixed(2)}
            {s.approved_by_email && ` · approved by ${s.approved_by_email}`}
          </p>
        </div>
        <StatusPill s={s} />
      </div>
      {s.job && (
        <div role="status" className="flex items-center gap-3 rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">
          <Spinner className="h-5 w-5" /> Writing the ad copy. This usually takes under a minute; the page updates by itself.
        </div>
      )}
      {s.last_error && !s.job && <p className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{s.last_error}</p>}
      {actionError && <p className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{actionError}</p>}
      {!s.job && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {s.can_edit && <button type="button" disabled={busy} onClick={() => { if (!s.ad || window.confirm("Rewrite replaces the current copy (it stays in history). Continue?")) void act("/generate", "POST", {}); }} className={BTN}>{s.ad ? "Rewrite copy" : "Write copy"}</button>}
          {s.can_edit && s.ad && !editing && <button type="button" onClick={() => setEditing(true)} className={BTN}>Edit copy</button>}
          {s.status === "approved" && (
            <button type="button" onClick={() => downloadCsv(`ads-editor-${s.keyword}.csv`, editorCsv([s]))} className={PRIMARY}>Export for Google Ads Editor</button>
          )}
          {s.can_approve && s.status === "draft_ready" && (
            <div className="ml-auto flex items-center gap-2">
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" aria-label="Decision note" className="w-48 rounded border border-slate-300 px-2 py-1" />
              <button type="button" disabled={busy || errors > 0 || !s.final_url} onClick={() => act("/decision", "POST", { decision: "approve", note })} className={PRIMARY}
                title={errors > 0 ? "Fix the failed checks first" : !s.final_url ? "Set the landing page first" : "Approve this copy"}>Approve</button>
              <button type="button" disabled={busy} onClick={() => act("/decision", "POST", { decision: "reject", note })} className={BTN}>Reject</button>
            </div>
          )}
          {s.can_edit && (s.status === "approved" || s.status === "rejected") && (
            <button type="button" disabled={busy} onClick={() => act("/decision", "POST", { decision: "reopen" })} className={`ml-auto ${BTN}`}>Reopen</button>
          )}
        </div>
      )}
      {s.status === "approved" && (
        <p className="rounded border border-green-200 bg-green-50 p-3 text-sm text-green-800">
          Approved. Export the file and import it in Google Ads Editor (Account → Import → From file), review, then post. The ad is created paused; nothing is sent to Google Ads from here.
        </p>
      )}
      {!s.ad ? (
        <p className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-500">{s.job ? "The copy is being written…" : "No copy yet."}</p>
      ) : editing ? (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <CopyEditor s={s} onCancel={() => setEditing(false)} onSave={(ad, url) => act("/copy", "PUT", { ad, final_url: url })} />
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1fr_24rem]">
          <div className="space-y-4 rounded-lg border border-slate-200 bg-white p-4">
            <AdPreview ad={s.ad} url={s.final_url} />
            <p className="text-xs text-slate-500">Landing page: {s.final_url ? <a href={s.final_url} target="_blank" rel="noreferrer" className="text-blue-700 hover:underline">{s.final_url}</a> : <span className="text-red-700">not set</span>}</p>
            <div className="grid gap-4 md:grid-cols-2 text-sm">
              <div>
                <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">Headlines ({s.ad.headlines.length}/15)</h4>
                <ol className="ml-5 list-decimal space-y-0.5">
                  {s.ad.headlines.map((h, i) => <li key={i}>{h} <span className={`text-xs ${displayLength(h) > HEADLINE_MAX ? "text-red-700" : "text-slate-400"}`}>{displayLength(h)}</span></li>)}
                </ol>
              </div>
              <div>
                <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">Descriptions ({s.ad.descriptions.length}/4)</h4>
                <ol className="ml-5 list-decimal space-y-1">
                  {s.ad.descriptions.map((d, i) => <li key={i}>{d} <span className={`text-xs ${displayLength(d) > DESCRIPTION_MAX ? "text-red-700" : "text-slate-400"}`}>{displayLength(d)}</span></li>)}
                </ol>
                <p className="mt-2 text-xs text-slate-500">Display path: /{[s.ad.path1, s.ad.path2].filter(Boolean).join("/") || "–"}</p>
              </div>
            </div>
          </div>
          <div className="space-y-4">
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><TabIcon name="checks" />Checks</h3>
              <ChecksList checks={s.checks} />
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><TabIcon name="sources" />Sources</h3>
              <Sources s={s.sources} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// --- page ----------------------------------------------------------------------------------------

type Tab = "library" | "headlines" | "descriptions" | "copy";
const TABS: [Tab, string][] = [["library", "Ads"], ["headlines", "Headlines"], ["descriptions", "Descriptions"], ["copy", "Ad copy"]];

function Studio({ brandId }: { brandId: string }) {
  const { me } = useSession();
  const [tab, setTab] = useState<Tab>("library");
  const [open, setOpen] = useState<string | null>(null);
  const [prefill, setPrefill] = useState<Prefill | null>(null);
  const { data: lib, error, loading } = useApi<Library>(`/api/v1/creative/library?brand_id=${brandId}`, "Could not load the ad library");
  const canEdit = me?.brands.some((b) => b.id === brandId && b.permissions.includes("content.edit")) ?? false;
  const write = (a: Ad) => {
    setPrefill({ keyword: a.ad_group ?? "", final_url: cleanUrl(a.final_url), ad_group_id: a.ad_group_id, ad_group_name: a.ad_group ?? "", campaign_name: a.campaign ?? "" });
    setOpen(null);
    setTab("copy");
  };
  return (
    <div className="space-y-4">
      <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-200 text-sm">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => { setTab(key); setOpen(null); }}
            className={`-mb-px inline-flex items-center gap-1.5 border-b-2 px-3 py-1.5 ${tab === key ? "border-slate-900 font-medium" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
            <TabIcon name={key} />{label}
          </button>
        ))}
        {tab !== "copy" && lib && (
          <span className="ml-auto self-center text-xs text-slate-500">
            Last 28 days ({lib.window}) · {lib.data_status === "unavailable" ? "no data" : `updated ${lib.fetched_at ? relativeTime(lib.fetched_at) : "–"}`}
          </span>
        )}
      </div>
      {tab === "copy" ? (
        open ? <SetView key={open} id={open} onBack={() => setOpen(null)} />
          : <SetsList brandId={brandId} lib={lib} prefill={canEdit ? prefill : null} onOpen={setOpen} onPrefillUsed={() => setPrefill(null)} />
      ) : (
        <>
          {error && <p role="status" className="text-sm text-red-700">{error}</p>}
          {loading && !lib && <LoadingBlock label="Loading ads from Google Ads…" />}
          {lib && lib.total_ads === 0 && (
            <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-500">No responsive search ads found for this brand in the Google Ads export (data unavailable).</p>
          )}
          {lib && lib.total_ads > 0 && tab === "library" && <AdsTable lib={lib} canEdit={canEdit} onWrite={write} />}
          {lib && lib.total_ads > 0 && tab === "headlines" && <AssetsTable items={lib.headlines} kind="headline" currency={lib.currency} />}
          {lib && lib.total_ads > 0 && tab === "descriptions" && <AssetsTable items={lib.descriptions} kind="description" currency={lib.currency} />}
          {lib && <p className="text-xs text-slate-500">{lib.note}</p>}
        </>
      )}
    </div>
  );
}

export default function CreativePage() {
  const { me, brand } = useSession();
  const [picked, setPicked] = useState<string>("");
  if (!me) return null;
  const visible = me.brands.filter((b) => b.permissions.includes("dashboard.view"));
  const brandId = brand?.id ?? (picked || visible[0]?.id || "");
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1">
          <h1 className="text-2xl font-semibold">Creative Studio</h1>
          <p className="text-sm text-slate-500">
            See which ads and headlines Google rates best, then write new search ad copy from your approved sources. Every number is checked, a person approves it, and it is exported for Google Ads Editor. Nothing is changed in Google Ads from here.
          </p>
        </div>
        {!brand && visible.length > 1 && (
          <select value={brandId} onChange={(e) => setPicked(e.target.value)} aria-label="Brand" className={SELECT}>
            {visible.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        )}
      </div>
      {!brandId ? <p className="text-sm text-slate-500">You don&apos;t have access to any brand.</p> : <Studio key={brandId} brandId={brandId} />}
    </section>
  );
}
