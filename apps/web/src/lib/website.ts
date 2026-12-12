/** Website analytics (GA4): API types and formatting. All numbers come from the API. */

export type WebUnit = "count" | "percent" | "money" | "seconds" | "decimal";

export type WebTotal = {
  key: string;
  label: string;
  unit: WebUnit;
  current: number | null;
  previous: number | null;
  change: number | null;
  better: boolean | null;
};

export type WebDay = { date: string; sessions: number | null; users: number | null; transactions: number | null; revenue: number | null };

export type WebRow = {
  key: string;
  sessions: number;
  share: number | null;
  users: number;
  new_users: number;
  engagement_rate: number | null;
  avg_engagement_seconds: number | null;
  pages_per_session: number | null;
  transactions: number;
  conversion_rate: number | null;
  revenue: number;
  revenue_per_session: number | null;
  prev_sessions: number | null;
  sessions_change: number | null;
  prev_conversion_rate: number | null;
};

export type FunnelStep = {
  key: string;
  label: string;
  sessions: number;
  of_start: number | null;
  of_previous: number | null;
  prev_sessions: number | null;
  prev_of_start: number | null;
};

export type BreakdownKey = "channels" | "sources" | "campaigns" | "landing_pages" | "devices" | "countries";

export type BrandWeb = {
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
  daily: WebDay[];
  previous_daily: WebDay[];
  funnel: FunnelStep[];
  landing_pages_total: number;
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
} & Record<BreakdownKey, WebRow[]>;

export type WebsiteAnalytics = { days: number; brands: BrandWeb[]; note: string };

const SYMBOL: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };

/** INR amounts use Indian digit grouping (lakh); other currencies and counts use the usual grouping. */
export function fmtWeb(value: number | null | undefined, unit: WebUnit, currency: string | null = null): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (unit === "percent") return `${(value * 100).toFixed(value < 0.1 ? 2 : 1)}%`;
  if (unit === "decimal") return value.toFixed(2);
  if (unit === "seconds") {
    const s = Math.round(value);
    return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
  }
  const locale = currency === "INR" ? "en-IN" : "en-US";
  if (unit === "count") return Math.round(value).toLocaleString(locale);
  const sym = currency ? (SYMBOL[currency] ?? `${currency} `) : "";
  return `${sym}${value.toLocaleString(locale, { maximumFractionDigits: Math.abs(value) < 100 ? 2 : 0 })}`;
}

/** Change line under a tile; colour follows `better` from the API. */
export function webChange(t: Pick<WebTotal, "change" | "previous" | "better">): { text: string; tone: "good" | "bad" | "neutral" } {
  if (t.change === null) return { text: t.previous === null ? "no full earlier period" : "no change", tone: "neutral" };
  const pct = t.change * 100;
  if (Math.abs(pct) < 0.05) return { text: "0.0%", tone: "neutral" };
  return { text: `${pct > 0 ? "+" : ""}${pct.toFixed(1)}%`, tone: t.better === null ? "neutral" : t.better ? "good" : "bad" };
}

/** Landing pages are stored as host + path; link them back to the live page. */
export function pageUrl(key: string): string | null {
  return key.startsWith("(") ? null : `https://${key}`;
}

const DEVICE: Record<string, string> = { desktop: "Desktop", mobile: "Mobile", tablet: "Tablet", "smart tv": "Smart TV" };
export function deviceLabel(d: string): string {
  return DEVICE[d] ?? d;
}
