/** Google Ads section of Performance Marketing: API types and formatting. All numbers come from the API. */

export type AdsUnit = "money" | "count" | "percent" | "ratio";

export type AdsTotal = {
  key: "cost" | "clicks" | "ctr" | "cpc" | "conversions" | "cpa" | "value" | "roas";
  label: string;
  unit: AdsUnit;
  current: number | null;
  previous: number | null;
  change: number | null;
  better: boolean | null;
};

export type AdsDay = { date: string; cost: number | null; conversions: number | null; conversions_value: number | null };

export type Campaign = {
  campaign_id: string;
  name: string | null;
  channel: string | null;
  status: string | null;
  cost: number;
  clicks: number;
  impressions: number;
  conversions: number;
  conversions_value: number;
  cpa: number | null;
  roas: number | null;
  prev_cost: number;
  prev_roas: number | null;
};

export type Term = {
  search_term: string;
  campaign: string | null;
  status: string | null;
  cost: number;
  clicks: number;
  conversions: number;
  cpa: number | null;
  wasted: boolean;
};

export type BrandAds = {
  brand_id: string;
  brand: string;
  name: string;
  currency: string | null;
  start: string | null;
  end: string | null;
  previous_start: string | null;
  previous_end: string | null;
  compared: boolean;
  totals: AdsTotal[];
  daily: AdsDay[];
  campaigns: Campaign[];
  terms: Term[];
  terms_total: number;
  wasted_spend: number | null;
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
};

export type GoogleAds = { days: number; brands: BrandAds[]; note: string };

const SYMBOL: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };

/** Money without decimals above 100 (dashboards, not invoices); ROAS as "3.2×". */
export function fmtAds(value: number | null | undefined, unit: AdsUnit, currency: string | null = null): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (unit === "percent") return `${(value * 100).toFixed(2)}%`;
  if (unit === "ratio") return `${value.toFixed(2)}×`;
  if (unit === "count") return value.toLocaleString("en-IN", { maximumFractionDigits: value < 100 ? 1 : 0 });
  const sym = currency ? (SYMBOL[currency] ?? `${currency} `) : "";
  return `${sym}${value.toLocaleString("en-IN", { maximumFractionDigits: Math.abs(value) < 100 ? 2 : 0 })}`;
}

/** Change line under a tile. Colour follows `better` from the API (spend has no good direction). */
export function adsChange(t: AdsTotal): { text: string; tone: "good" | "bad" | "neutral" } {
  if (t.change === null) return { text: t.previous === null ? "no full earlier period" : "no change", tone: "neutral" };
  const pct = t.change * 100;
  if (Math.abs(pct) < 0.05) return { text: "0.0%", tone: "neutral" };
  const text = `${pct > 0 ? "+" : ""}${pct.toFixed(1)}%`;
  return { text, tone: t.better === null ? "neutral" : t.better ? "good" : "bad" };
}

const CHANNEL: Record<string, string> = {
  SEARCH: "Search",
  PERFORMANCE_MAX: "Performance Max",
  DEMAND_GEN: "Demand Gen",
  DISPLAY: "Display",
  VIDEO: "Video",
  SHOPPING: "Shopping",
  MULTI_CHANNEL: "App",
};

export function channelLabel(c: string | null): string {
  if (!c) return "—";
  return CHANNEL[c] ?? c.charAt(0) + c.slice(1).toLowerCase().replaceAll("_", " ");
}

export function statusLabel(s: string | null): string {
  if (!s) return "—";
  return s.charAt(0) + s.slice(1).toLowerCase().replaceAll("_", " ");
}
