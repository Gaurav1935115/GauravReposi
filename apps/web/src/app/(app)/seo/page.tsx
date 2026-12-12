"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { relativeTime, STATUS_STYLE } from "@/lib/integrations";
import {
  filterAndSort, movementLabel, rankLabel, sparkPoints,
  type BrandRanks, type Filter, type KeywordRank, type Rankings,
} from "@/lib/rankings";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LoadingBlock, Refreshing } from "@/components/Spinner";
import { SearchConsoleTab } from "./SearchConsoleTab";
import { useSortable, type Column } from "@/components/SortableTable";
import { TabIcon } from "@/components/TabIcon";

const TONE = { good: "text-green-700", bad: "text-red-700", neutral: "text-slate-500" };
const FILTERS: [Filter, string][] = [["all", "All"], ["top_10", "Top 10"], ["moved", "Moved"], ["not_ranking", "Not ranking"]];

function Spark({ k }: { k: KeywordRank }) {
  const pts = sparkPoints(k.history, k.depth);
  if (!pts) return <span className="text-slate-300">—</span>;
  const title = k.history.map((p) => `${p.date}: ${p.rank === null ? `not in top ${k.depth}` : `#${p.rank}`}`).join("\n");
  return (
    <svg width="80" height="20" viewBox="-1 -1 82 22" role="img" aria-label="Position history">
      <title>{title}</title>
      <polyline points={pts} fill="none" className="stroke-blue-600" strokeWidth="1.5" />
    </svg>
  );
}

const RANK_COLUMNS: Column<KeywordRank>[] = [
  { key: "keyword", label: "Keyword", value: (k) => k.keyword, className: "px-3 py-2" },
  { key: "country", label: "Country", value: (k) => k.country },
  { key: "rank", label: "Position", value: (k) => k.rank, first: "asc" },
  { key: "change", label: "Change", value: (k) => k.change },
  { key: "best", label: "Best", value: (k) => k.best_rank, first: "asc" },
  { key: "history", label: "History" },
  { key: "url", label: "Ranking page", value: (k) => k.url },
  { key: "competitors", label: "Top competitors", className: "pr-3", exportValue: (k) => k.competitors.join(", ") },
  { key: "device", label: "", csv: "Device", exportValue: (k) => k.device },
];

function Tile({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="text-xl font-semibold">{value}</p>
    </div>
  );
}

function BrandBlock({ b }: { b: BrandRanks }) {
  const [filter, setFilter] = useState<Filter>("all");
  const [country, setCountry] = useState("all");
  const [query, setQuery] = useState("");
  const countries = useMemo(() => [...new Set(b.keywords.map((k) => k.country))].sort(), [b.keywords]);
  const filtered = useMemo(() => filterAndSort(b.keywords, filter, "rank", country, query), [b.keywords, filter, country, query]);
  const { sorted: shown, page, pager, header, exportButton } = useSortable(filtered, RANK_COLUMNS);
  const s = b.summary;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-medium">{b.name}</h2>
        {b.domain && <span className="text-sm text-slate-500">{b.domain}</span>}
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${STATUS_STYLE[b.data_status] ?? ""}`}
          title={`Source: ${b.source}. Last check loaded ${b.fetched_at ? new Date(b.fetched_at).toLocaleString() : "never"}.`}>
          {b.data_status}
        </span>
        {b.fetched_at && <span className="text-xs text-slate-500">last checked {relativeTime(b.fetched_at)}</span>}
      </div>

      {!b.tracking && b.keywords.length === 0 ? (
        <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
          Rank tracking isn&apos;t set up for {b.name}. Add it on <Link href="/integrations" className="underline">Integrations</Link> (Track keyword rankings).
        </p>
      ) : b.keywords.length === 0 ? (
        <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
          No ranking checks in the warehouse yet. The first daily check appears here within an hour of running.
        </p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-6">
            <Tile label="Keywords tracked" value={s.tracked} />
            <Tile label="Top 3" value={s.top_3} />
            <Tile label="Top 10" value={s.top_10} />
            <Tile label="Not ranking" value={s.not_ranking} />
            <Tile label="Moved up / new" value={s.up + s.new} />
            <Tile label="Moved down / lost" value={s.down + s.lost} />
          </div>

          <div className="flex flex-wrap items-center gap-2 text-sm">
            {FILTERS.map(([key, label]) => (
              <button key={key} type="button" onClick={() => setFilter(key)}
                className={`rounded border px-2 py-1 ${filter === key ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
                {label}
              </button>
            ))}
            <select value={country} onChange={(e) => setCountry(e.target.value)} className="rounded border border-slate-300 px-1 py-1" aria-label="Country">
              <option value="all">All countries</option>
              {countries.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search keywords"
              className="rounded border border-slate-300 px-2 py-1" aria-label="Search keywords" />
            <span className="text-xs text-slate-500">{shown.length} of {b.keywords.length}</span>
            {exportButton(`${b.name} keyword rankings`)}
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs text-slate-500">
                <tr>{RANK_COLUMNS.filter((c) => c.key !== "device").map((c) => header(c))}</tr>
              </thead>
              <tbody>
                {page.map((k) => {
                  const m = movementLabel(k);
                  return (
                    <tr key={`${k.keyword}|${k.country}|${k.device}`} className="border-t border-slate-100 align-top">
                      <td className="px-3 py-1.5">{k.keyword}{k.device === "mobile" && <span className="ml-1 text-xs text-slate-400">mobile</span>}</td>
                      <td>{k.country}</td>
                      <td className={k.rank === null ? "text-slate-400" : "font-medium"}>{rankLabel(k)}</td>
                      <td className={TONE[m.tone]} title={k.previous_date ? `Compared with ${k.previous_date}` : undefined}>{m.text}</td>
                      <td>{k.best_rank === null ? "—" : `#${k.best_rank}`}</td>
                      <td><Spark k={k} /></td>
                      <td className="max-w-xs truncate">
                        {k.url ? <a href={k.url} target="_blank" rel="noreferrer noopener" className="text-blue-700 underline" title={k.url}>{k.url.replace(/^https?:\/\/(www\.)?/, "")}</a> : "—"}
                      </td>
                      <td className="max-w-sm pr-3 text-xs text-slate-600">{k.competitors.join(", ") || "—"}</td>
                    </tr>
                  );
                })}
                {shown.length === 0 && <tr><td colSpan={8} className="px-3 py-3 text-slate-500">No keywords match.</td></tr>}
              </tbody>
            </table>
          </div>
          {pager}
        </>
      )}
    </div>
  );
}

function RankingsTab() {
  const { me, brand } = useSession();
  const [days, setDays] = useState(30);

  const qs = new URLSearchParams({ days: String(days) });
  if (brand) qs.set("brand_id", brand.id);
  const { data, error, loading } = useApi<Rankings>(me ? `/api/v1/rankings?${qs}` : null, "Could not load rankings");

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-2">
        {data ? <p className="text-xs text-slate-400">{data.note}</p> : <span />}
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded border border-slate-300 px-2 py-1 text-sm" aria-label="History">
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </select>
      </div>
      {error && <p role="status" className="text-sm text-red-700">{error}</p>}
      {!data && !error && loading && <LoadingBlock />}
      <Refreshing on={loading && !!data} label="Loading the new period…" />
      <div className={`space-y-6 transition-opacity ${loading && data ? "opacity-60" : ""}`} aria-busy={loading}>
        {data?.brands.map((b) => <BrandBlock key={b.brand_id} b={b} />)}
      </div>
    </div>
  );
}

const TABS = [["search", "Search Console"], ["rankings", "Keyword rankings"]] as const;

export default function SeoPage() {
  const { me } = useSession();
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("search");
  if (!me) return null;
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">SEO Intelligence</h1>
      <div role="tablist" className="flex gap-1 border-b border-slate-200 text-sm">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`inline-flex items-center gap-1.5 -mb-px border-b-2 px-3 py-1.5 ${tab === key ? "border-slate-900 font-medium" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
            <TabIcon name={key} />
            {label}
          </button>
        ))}
      </div>
      {tab === "search" ? <SearchConsoleTab /> : <RankingsTab />}
    </section>
  );
}
