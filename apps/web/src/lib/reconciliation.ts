/** Order reconciliation (Conversion Intelligence): API types and helpers. All numbers come from the API. */

export type ReconTotal = {
  key: string;
  label: string;
  unit: "count" | "money" | "percent" | "ratio";
  current: number | null;
  previous: number | null;
  change: number | null;
  better: boolean | null;
};

export type ReconDay = {
  date: string;
  shopify_orders: number | null;
  ga4_purchases: number | null;
  matched_orders: number | null;
  ad_conversions: number | null;
  shopify_revenue: number | null;
  ga4_revenue: number | null;
  ad_conversions_value: number | null;
};

export type SalesChannel = {
  key: string;
  label: string;
  orders: number;
  revenue: number;
  share: number | null;
  matched: number;
  tracked_rate: number | null;
  missed: number;
  ga4_only: number;
  prev_orders: number | null;
  prev_tracked_rate: number | null;
};

export type Ga4Channel = {
  key: string;
  paid: boolean;
  purchases: number;
  matched: number;
  shopify_revenue: number;
  ga4_revenue: number;
  prev_purchases: number | null;
};

export type BrandRecon = {
  brand_id: string;
  brand: string;
  name: string;
  currency: string | null;
  start: string | null;
  end: string | null;
  previous_start: string | null;
  previous_end: string | null;
  compared: boolean;
  shopify_from: string | null;
  totals: ReconTotal[];
  daily: ReconDay[];
  sales_channels: SalesChannel[];
  ga4_channels: Ga4Channel[];
  unconverted_orders: number;
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
};

export type Reconciliation = { days: number; brands: BrandRecon[]; note: string };

/** Three sources on one chart, each with its own colour and legend entry. */
export const SERIES = {
  orders: [
    { key: "shopify_orders", label: "Shopify orders", color: "var(--color-blue-600)" },
    { key: "ga4_purchases", label: "GA4 purchases", color: "var(--color-orange-600)" },
    { key: "ad_conversions", label: "Google Ads conversions", color: "var(--color-emerald-600)" },
  ],
  revenue: [
    { key: "shopify_revenue", label: "Shopify revenue", color: "var(--color-blue-600)" },
    { key: "ga4_revenue", label: "GA4 revenue", color: "var(--color-orange-600)" },
    { key: "ad_conversions_value", label: "Google Ads conversion value", color: "var(--color-emerald-600)" },
  ],
} as const satisfies Record<string, readonly { key: keyof ReconDay; label: string; color: string }[]>;

/** Tone for a share of orders tracked: below 90% of online-store orders usually means a tagging gap. */
export function trackedTone(rate: number | null): "good" | "bad" | "neutral" {
  if (rate === null) return "neutral";
  return rate >= 0.9 ? "good" : rate < 0.5 ? "bad" : "neutral";
}
