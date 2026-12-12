/** AI Visibility: API types and small helpers. All numbers come from the API. */
import type { WebDay, WebRow, WebTotal } from "./website";

export type AiBreakdownKey = "engines" | "landing_pages" | "countries" | "devices";

export type BrandAiTraffic = {
  brand_id: string;
  brand: string;
  name: string;
  currency: string | null;
  start: string | null;
  end: string | null;
  previous_start: string | null;
  previous_end: string | null;
  compared: boolean;
  totals: WebTotal[];
  share_of_sessions: number | null;
  prev_share_of_sessions: number | null;
  site_conversion_rate: number | null;
  daily: WebDay[];
  previous_daily: WebDay[];
  landing_pages_total: number;
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
} & Record<AiBreakdownKey, WebRow[]>;

export type AiTraffic = { days: number; engines_tracked: string[]; brands: BrandAiTraffic[]; note: string };

export const AI_TILES = ["sessions", "transactions", "conversion_rate", "revenue", "engagement_rate"] as const;

/** Change in share of sessions, in percentage points: "+0.6 pts". */
export function pointsChange(cur: number | null, prev: number | null): string | null {
  if (cur === null || prev === null) return null;
  const pts = (cur - prev) * 100;
  return `${pts >= 0 ? "+" : ""}${pts.toFixed(1)} pts`;
}

/** How AI visitors convert compared with the whole site: "2.4× the site average". */
export function vsSite(ai: number | null | undefined, site: number | null): string | null {
  if (ai === null || ai === undefined || !site) return null;
  const x = ai / site;
  return `${x.toFixed(1)}× the site average`;
}
