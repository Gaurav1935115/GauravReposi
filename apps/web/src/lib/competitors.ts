/** Competitor Intelligence: API types and small helpers. All numbers come from the API. */

import type { Competitor } from "@/lib/backlinks";

export type CompetitorSettings = {
  location_name: string;
  markets: string[];
  monthly_budget_usd: string;
  weekly: boolean;
};
/** One market in one search language: its own competitors and topic words. */
export type MarketSettings = {
  key: string;
  label: string;
  market: string;
  language_code: string;
  language_name: string;
  competitors: Competitor[];
  topic_words: string[];
  saved: boolean;
};
export type Snapshot = {
  name: string;
  domain: string;
  is_brand: boolean;
  keywords: number | null;
  etv: number | null;
  top3: number | null;
  top10: number | null;
  pos_11_20: number | null;
  traffic_value: number | null;
  is_new: number | null;
  is_lost: number | null;
  error: string | null;
  prev_keywords: number | null;
  prev_etv: number | null;
  prev_top10: number | null;
};
export type Market = { name: string; label: string; tracked: boolean; checked_at: string | null; running: boolean };
export type Suggestion = { domain: string; shared_keywords: number; avg_position: number | null; keywords: number; etv: number };
export type KeywordRow = {
  keyword: string;
  search_volume: number | null;
  cpc: number | null;
  difficulty: number | null;
  intent: string | null;
  our_position: number | null;
  our_url: string | null;
  competitors: { name: string; position: number | null; url: string | null }[];
  competitor_count: number;
  best_position: number | null;
  is_new: boolean;
};
export type CompetitorRun = {
  id: string;
  trigger: string;
  status: "running" | "done" | "stopped" | "failed";
  started_at: string;
  finished_at: string | null;
  planned: number;
  done: number;
  errors: number;
  cost_usd: string;
  message: string | null;
};
export type Competitors = {
  brand_id: string;
  name: string;
  domain: string;
  settings: CompetitorSettings;
  locations: { key: string; label: string }[];
  markets: Market[];
  market: string;
  market_settings: MarketSettings;
  checked_at: string | null;
  location_name: string | null;
  language_code: string | null;
  previous_checked_at: string | null;
  snapshots: Snapshot[];
  history: { checked_at: string; values: Record<string, number | null> }[];
  suggestions: Suggestion[];
  gap: KeywordRow[];
  gap_total: number;
  gap_new: number;
  behind: KeywordRow[];
  behind_total: number;
  behind_new: number;
  runs: CompetitorRun[];
  running: boolean;
  month_spend_usd: string;
  can_manage: boolean;
  countries: { market: string; languages: { code: string; name: string }[] }[];
  tracked_settings: MarketSettings[];
  source: string;
  data_status: "cached" | "unavailable";
  note: string;
};

/** Whole numbers for counts and estimated visits. */
export const whole = (v: number | null | undefined) => (v === null || v === undefined ? "–" : Math.round(v).toLocaleString("en-IN"));

/** "+12%" / "-3%" / null when there is nothing to compare. */
export function pct(cur: number | null, prev: number | null): { text: string; tone: "good" | "bad" | "neutral" } | null {
  if (cur === null || prev === null || prev === 0) return null;
  const p = Math.round(((cur - prev) / prev) * 100);
  return { text: p === 0 ? "no change" : `${p > 0 ? "+" : ""}${p}%`, tone: p > 0 ? "good" : p < 0 ? "bad" : "neutral" };
}

export type Change = { name: string; text: string; tone: "good" | "bad" | "neutral"; size: number };

/**
 * What moved since the previous check, biggest first: estimated visits (±5% or more) and page-one keywords
 * (±10 or more) per site, then new gap and outranked keywords. Empty on the first check in a market.
 */
export function changes(d: Pick<Competitors, "snapshots" | "previous_checked_at" | "gap_new" | "behind_new">): Change[] {
  if (!d.previous_checked_at) return [];
  const out: Change[] = [];
  for (const s of d.snapshots) {
    if (s.error) continue;
    const who = s.is_brand ? `${s.name} (you)` : s.name;
    if (s.etv !== null && s.prev_etv) {
      const r = (s.etv - s.prev_etv) / s.prev_etv;
      if (Math.abs(r) >= 0.05) {
        const good = s.is_brand ? r > 0 : r < 0;
        out.push({ name: who, text: `estimated visits ${r > 0 ? "up" : "down"} ${Math.abs(Math.round(r * 100))}% to ${whole(s.etv)} a month`, tone: good ? "good" : "bad", size: Math.abs(r) });
      }
    }
    if (s.top10 !== null && s.prev_top10 !== null) {
      const k = s.top10 - s.prev_top10;
      if (Math.abs(k) >= 10) {
        const good = s.is_brand ? k > 0 : k < 0;
        out.push({ name: who, text: `${k > 0 ? "gained" : "lost"} ${Math.abs(k).toLocaleString("en-IN")} page-one keywords (now ${whole(s.top10)})`, tone: good ? "good" : "bad", size: Math.abs(k) / Math.max(s.prev_top10, 1) });
      }
    }
  }
  out.sort((a, b) => b.size - a.size);
  if (d.gap_new) out.push({ name: "Keyword gap", text: `${d.gap_new} new ${d.gap_new === 1 ? "keyword" : "keywords"} where a competitor is on page one and you don't rank`, tone: "bad", size: 0 });
  if (d.behind_new) out.push({ name: "Outranked", text: `${d.behind_new} new ${d.behind_new === 1 ? "keyword" : "keywords"} where a competitor now ranks above you`, tone: "bad", size: 0 });
  return out;
}

/** Topic words: comma or new line separated, lower case, no duplicates. */
export function parseWords(text: string): string[] {
  const out: string[] = [];
  for (const w of text.split(/[,\n]/)) {
    const x = w.trim().toLowerCase().replace(/\s+/g, " ");
    if (x && !out.includes(x)) out.push(x);
  }
  return out;
}

/** Text for a keyword's competitors: "Airalo #2, Holafly #5". */
export const whoRanks = (k: KeywordRow) => k.competitors.map((c) => `${c.name} #${c.position ?? "?"}`).join(", ");
