/** Creative Studio: types and pure helpers for the ad library and responsive search ad copy. */
import { toCsv } from "./csv";
import type { Check } from "./content";

export type Asset = { text: string; label: string; pinned: string | null };
export type Ad = {
  ad_id: string; ad_group_id: string; ad_group: string | null; campaign: string | null; status: string | null;
  ad_strength: string | null; approval_status: string | null; final_url: string | null; domain: string | null;
  path1: string | null; path2: string | null; headlines: Asset[]; descriptions: Asset[];
  cost: number; clicks: number; impressions: number; ctr: number | null; conversions: number;
  conversions_value: number; cpa: number | null; roas: number | null;
};
export type AssetStat = {
  text: string; verdict: string; ads: number; enabled_ads: number; best: number; good: number; low: number;
  learning: number; cost: number; impressions: number; clicks: number; conversions: number;
};
export type Library = {
  ads: Ad[]; total_ads: number; headlines: AssetStat[]; descriptions: AssetStat[]; window: string; currency: string | null;
  fetched_at: string | null; data_status: "live" | "cached" | "unavailable"; note: string;
};
export type AdCopy = { headlines: string[]; descriptions: string[]; path1: string; path2: string };
export type SetStatus = "new" | "draft_ready" | "approved" | "rejected";
export type SetSummary = {
  id: string; brand_id: string; name: string; keyword: string; final_url: string | null;
  campaign_name: string | null; ad_group_id: string | null; ad_group_name: string | null; language: string;
  status: SetStatus; job: string | null; last_error: string | null; revision: number; errors: number;
  warnings: number; headlines: number; descriptions: number; ai_cost_usd: string; created_by_email: string | null;
  approved_by_email: string | null; approved_at: string | null; created_at: string; updated_at: string;
};
export type CopySet = SetSummary & {
  notes: string | null; ad: AdCopy | null; checks: Check[]; can_edit: boolean; can_approve: boolean;
  sources: {
    facts: { product_title: string; variant_title: string; price: string | null }[];
    kb: { id: string; title: string; type: string; version: number }[];
    examples: Record<string, string[]>;
    dropped?: { headlines: string[]; descriptions: string[] };
  } | null;
};
export type SetList = { sets: SetSummary[]; ai_configured: boolean };

export const HEADLINE_MAX = 30;
export const DESCRIPTION_MAX = 90;
export const PATH_MAX = 15;

export const VERDICT_STYLE: Record<string, string> = {
  BEST: "bg-green-100 text-green-800",
  GOOD: "bg-emerald-50 text-emerald-700",
  LOW: "bg-red-50 text-red-700",
  LEARNING: "bg-slate-100 text-slate-600",
  PENDING: "bg-slate-100 text-slate-600",
  UNRATED: "bg-slate-50 text-slate-400",
};
export const VERDICT_TEXT: Record<string, string> = {
  BEST: "Best", GOOD: "Good", LOW: "Low", LEARNING: "Learning", PENDING: "Pending", UNRATED: "Not rated",
};
export const STRENGTH_STYLE: Record<string, string> = {
  EXCELLENT: "text-green-700", GOOD: "text-emerald-700", AVERAGE: "text-amber-700", POOR: "text-red-700",
};

export const SET_STATUS_STYLE: Record<SetStatus, string> = {
  new: "bg-slate-100 text-slate-700",
  draft_ready: "bg-amber-50 text-amber-800",
  approved: "bg-green-100 text-green-800",
  rejected: "bg-red-50 text-red-700",
};

export function setStatusLabel(s: Pick<SetSummary, "status" | "job">): string {
  if (s.job) return "Writing…";
  return { new: "New", draft_ready: "Ready for review", approved: "Approved", rejected: "Rejected" }[s.status];
}

/** Characters Google counts: a keyword-insertion asset counts its default text, not the braces. */
export function displayLength(text: string): number {
  return text.replace(/\{\s*keyword\s*:([^}]*)\}/gi, "$1").length;
}

export function titleCase(s: string | null): string {
  if (!s) return "–";
  return s.charAt(0) + s.slice(1).toLowerCase();
}

export type AdFilters = { status: string; domain: string; strength: string; q: string };
export const DEFAULT_AD_FILTERS: AdFilters = { status: "ENABLED", domain: "all", strength: "all", q: "" };

export function matchesAd(a: Ad, f: AdFilters): boolean {
  if (f.status !== "all" && a.status !== f.status) return false;
  if (f.domain !== "all" && a.domain !== f.domain) return false;
  if (f.strength !== "all" && a.ad_strength !== f.strength) return false;
  const needle = f.q.trim().toLowerCase();
  if (!needle) return true;
  const hay = [a.campaign, a.ad_group, a.final_url, ...a.headlines.map((h) => h.text), ...a.descriptions.map((d) => d.text)]
    .join(" ").toLowerCase();
  return hay.includes(needle);
}

export function distinct(values: (string | null)[]): string[] {
  return [...new Set(values.filter((v): v is string => !!v))].sort();
}

/** Ad groups seen in the library, for "start from an ad group" (one entry per ad group, busiest first). */
export function adGroups(ads: Ad[]): { id: string; name: string; campaign: string; final_url: string | null; cost: number }[] {
  const by = new Map<string, { id: string; name: string; campaign: string; final_url: string | null; cost: number }>();
  for (const a of ads) {
    const g = by.get(a.ad_group_id) ?? { id: a.ad_group_id, name: a.ad_group ?? a.ad_group_id, campaign: a.campaign ?? "", final_url: a.final_url, cost: 0 };
    g.cost += a.cost;
    by.set(a.ad_group_id, g);
  }
  return [...by.values()].sort((x, y) => y.cost - x.cost || x.name.localeCompare(y.name));
}

/** A landing page without tracking parameters: the ad copy's default final URL. */
export function cleanUrl(url: string | null): string {
  if (!url) return "";
  try {
    const u = new URL(url);
    return `${u.origin}${u.pathname}`;
  } catch {
    return url;
  }
}

/** One row per approved set in Google Ads Editor's column layout, as a new paused responsive search ad. */
export function editorCsv(sets: CopySet[]): string {
  const heads = Array.from({ length: 15 }, (_, i) => `Headline ${i + 1}`);
  const descs = Array.from({ length: 4 }, (_, i) => `Description ${i + 1}`);
  const header = ["Campaign", "Ad group", "Ad type", "Status", ...heads, ...descs, "Path 1", "Path 2", "Final URL"];
  const rows = sets.filter((s) => s.ad).map((s) => {
    const ad = s.ad!;
    return [
      s.campaign_name ?? "", s.ad_group_name ?? "", "Responsive search ad", "Paused",
      ...heads.map((_, i) => ad.headlines[i] ?? ""), ...descs.map((_, i) => ad.descriptions[i] ?? ""),
      ad.path1, ad.path2, s.final_url ?? "",
    ];
  });
  return toCsv(header, rows);
}

export function lines(text: string): string[] {
  return text.split("\n").map((l) => l.trim()).filter(Boolean);
}
