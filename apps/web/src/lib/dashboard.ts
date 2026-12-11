export type Kpi = {
  key: string;
  label: string;
  unit: "currency" | "count" | "ratio" | "percent" | "position";
  value: string | null;
  previous: string | null;
  change: string | null;
  days_covered: number;
  days_in_period: number;
  previous_days_covered: number;
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
  higher_is_better?: boolean;
};

export type Day = {
  date: string;
  orders: number | null;
  net_revenue: string | null;
  ad_cost: string | null;
  sessions: number | null;
  revenue_complete: boolean | null;
};

export type BrandSummary = {
  brand_id: string;
  brand: string;
  name: string;
  currency: string;
  kpis: Kpi[];
  days: Day[];
  revenue_incomplete_days: number;
};

export type Summary = {
  period: string;
  start: string;
  end: string;
  compare_start: string;
  compare_end: string;
  brands: BrandSummary[];
  note: string;
};

/** Periods the API computes; other header choices fall back to the closest one and say so. */
export const SUPPORTED_PERIODS: Record<string, string> = {
  last_7: "Last 7 days",
  last_30: "Last 30 days",
  mtd: "Month to date",
  prev_month: "Previous month",
};

export function apiPeriod(p: string): string {
  return p in SUPPORTED_PERIODS ? p : "last_7";
}

export function formatValue(raw: string | number | null, unit: Kpi["unit"], currency: string): string {
  if (raw === null || raw === undefined) return "—";
  const n = Number(raw);
  if (!Number.isFinite(n)) return "—";
  const locale = currency === "INR" ? "en-IN" : "en-US";
  switch (unit) {
    case "currency":
      return new Intl.NumberFormat(locale, { style: "currency", currency, maximumFractionDigits: n >= 1000 ? 0 : 2 }).format(n);
    case "count":
      return new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(n);
    case "ratio":
      return `${n.toFixed(2)}×`;
    case "percent":
      return `${(n * 100).toFixed(2)}%`;
    case "position":
      return n.toFixed(1);
  }
}

export function formatChange(
  change: string | null,
  higherIsBetter = true,
): { text: string; direction: "up" | "down" | "flat" | "none"; good: boolean | null } {
  if (change === null) return { text: "no comparison", direction: "none", good: null };
  const n = Number(change) * 100;
  if (Math.abs(n) < 0.05) return { text: "0.0%", direction: "flat", good: null };
  const up = n > 0;
  return { text: `${up ? "+" : ""}${n.toFixed(1)}%`, direction: up ? "up" : "down", good: up === higherIsBetter };
}
