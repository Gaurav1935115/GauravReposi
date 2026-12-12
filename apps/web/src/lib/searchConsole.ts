/** Search Console section of the SEO page: API types and formatting. All numbers come from the API. */

export type Total = {
  key: "clicks" | "impressions" | "ctr" | "position";
  label: string;
  unit: "count" | "percent" | "position";
  current: number | null;
  previous: number | null;
  change: number | null;
  better: boolean | null;
};

export type Day = { date: string; clicks: number | null; impressions: number | null; ctr: number | null; position: number | null };

export type Stat = {
  key: string;
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
  prev_clicks: number;
  prev_impressions: number;
  prev_position: number | null;
  click_change: number;
  position_change: number | null;
  top_page?: string | null;
  queries?: number | null;
};

export type BrandSearch = {
  brand_id: string;
  brand: string;
  name: string;
  property: string | null;
  connected: boolean;
  start: string | null;
  end: string | null;
  previous_start: string | null;
  previous_end: string | null;
  totals: Total[];
  daily: Day[];
  previous_daily: Day[]; // same length as `daily`; day i lines up with daily[i]
  queries: Stat[];
  pages: Stat[];
  opportunities: Stat[];
  opportunity_min_impressions: number;
  countries: Stat[];
  devices: Stat[];
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
};

export type SearchConsole = { days: number; brands: BrandSearch[]; note: string };

export type Metric = "clicks" | "impressions" | "ctr" | "position";

const COUNT = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export function fmt(value: number | null | undefined, unit: Total["unit"]): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (unit === "percent") return `${(value * 100).toFixed(2)}%`;
  if (unit === "position") return value.toFixed(1);
  return COUNT.format(value);
}

export const UNIT: Record<Metric, Total["unit"]> = { clicks: "count", impressions: "count", ctr: "percent", position: "position" };

/** Change line under a tile: relative change for counts and rates, positions gained for position. */
export function changeText(t: Total): { text: string; tone: "good" | "bad" | "neutral" } {
  if (t.change === null) return { text: t.previous === null ? "no earlier data" : "no change", tone: "neutral" };
  if (t.unit === "position") {
    if (Math.abs(t.change) < 0.05) return { text: "no change", tone: "neutral" };
    return { text: `${t.change > 0 ? "up" : "down"} ${Math.abs(t.change).toFixed(1)} positions`, tone: t.change > 0 ? "good" : "bad" };
  }
  const pct = t.change * 100;
  if (Math.abs(pct) < 0.05) return { text: "0.0%", tone: "neutral" };
  return { text: `${pct > 0 ? "+" : ""}${pct.toFixed(1)}%`, tone: pct > 0 ? "good" : "bad" };
}

export function signed(n: number | null, digits = 0): string {
  if (n === null) return "—";
  if (n === 0) return "0";
  return `${n > 0 ? "+" : "−"}${Math.abs(n).toFixed(digits)}`;
}

/** Shortens a page URL for display: drops the scheme and "www.". */
export function shortUrl(url: string): string {
  return url.replace(/^https?:\/\/(www\.)?/, "") || url;
}

/** Search Console country codes are ISO 3166 alpha-3 in lower case. */
export function countryName(code: string): string {
  return code === "zzz" ? "Unknown" : code.toUpperCase();
}

export type Point = { x: number; y: number; day: Day; value: number };

/**
 * Plot points for one metric (one series, one axis). Days without data are left out, so the line
 * breaks into segments rather than dropping to zero. Position is drawn with 1 at the top.
 */
export function chartPoints(days: Day[], metric: Metric, width: number, height: number): { segments: Point[][]; min: number; max: number } {
  const vals = days.map((d) => d[metric]);
  const known = vals.filter((v): v is number => v !== null && Number.isFinite(v));
  if (known.length === 0) return { segments: [], min: 0, max: 0 };
  const invert = metric === "position";
  const min = invert ? Math.min(...known) : 0;
  const max = Math.max(...known);
  const span = max - min || 1;
  const step = days.length > 1 ? width / (days.length - 1) : 0;
  const segments: Point[][] = [];
  let current: Point[] = [];
  days.forEach((d, i) => {
    const v = vals[i];
    if (v === null || !Number.isFinite(v)) {
      if (current.length) segments.push(current);
      current = [];
      return;
    }
    const frac = (v - min) / span;
    const y = invert ? frac * height : height - frac * height;
    current.push({ x: i * step, y, day: d, value: v });
  });
  if (current.length) segments.push(current);
  return { segments, min, max };
}
