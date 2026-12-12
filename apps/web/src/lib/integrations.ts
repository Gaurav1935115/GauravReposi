export type Connection = {
  id: string;
  brand_id: string;
  integration_key: string;
  external_account_id: string;
  display_name: string;
  status: "connected" | "degraded" | "error" | "disconnected";
  automation_level: number;
  scopes_granted: string[];
  sync_frequency_minutes: number;
  last_success_at: string | null;
  last_error_at: string | null;
  last_error_message: string | null;
  backfill_until: string | null;
  backfill_completed_at: string | null;
  data_status: "live" | "cached" | "unavailable";
  usage_30d: Record<string, number>;
  quality: { check: string; status: string; observed: string; expected: string }[];
  keywords?: Keyword[] | null;
  monthly_budget_usd?: string | null;
};

export type Keyword = { keyword: string; country: string; device?: string; language?: string };

/**
 * Parse one keyword per line as "keyword | country | device", e.g. "europe esim | US | mobile".
 * Device defaults to desktop. Lines without a two-letter country are reported, not guessed.
 */
export function parseKeywords(text: string): { keywords: Keyword[]; errors: string[] } {
  const keywords: Keyword[] = [];
  const errors: string[] = [];
  text.split("\n").forEach((line, i) => {
    const parts = line.split("|").map((p) => p.trim());
    if (!parts[0]) return;
    const [keyword, country, device] = parts;
    if (!country || !/^[A-Za-z]{2}$/.test(country)) {
      errors.push(`Line ${i + 1}: add a two-letter country, e.g. "${keyword} | US"`);
      return;
    }
    if (device && !["desktop", "mobile"].includes(device.toLowerCase())) {
      errors.push(`Line ${i + 1}: device must be desktop or mobile`);
      return;
    }
    keywords.push({ keyword, country: country.toUpperCase(), device: (device || "desktop").toLowerCase() });
  });
  return { keywords, errors };
}

export function formatKeywords(keywords: Keyword[] | null | undefined): string {
  return (keywords ?? []).map((k) => `${k.keyword} | ${k.country} | ${k.device ?? "desktop"}`).join("\n");
}

export type Run = {
  id: string;
  kind: string;
  status: string;
  rows_in: number;
  rows_valid: number;
  rows_rejected: number;
  started_at: string;
  finished_at: string | null;
  error: string | null;
  sample_errors: string[];
};

export type CatalogItem = { key: string; name: string; phase: number; available: boolean };

const RTF = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** "5 minutes ago" style; returns "never" for null. */
export function relativeTime(iso: string | null, now: Date = new Date()): string {
  if (!iso) return "never";
  const secs = Math.round((new Date(iso).getTime() - now.getTime()) / 1000);
  const abs = Math.abs(secs);
  if (abs < 60) return RTF.format(secs, "second");
  if (abs < 3600) return RTF.format(Math.round(secs / 60), "minute");
  if (abs < 86400) return RTF.format(Math.round(secs / 3600), "hour");
  return RTF.format(Math.round(secs / 86400), "day");
}

export const STATUS_STYLE: Record<string, string> = {
  connected: "bg-green-100 text-green-800",
  degraded: "bg-amber-100 text-amber-800",
  error: "bg-red-100 text-red-800",
  disconnected: "bg-slate-100 text-slate-600",
  live: "bg-green-100 text-green-800",
  cached: "bg-amber-100 text-amber-800",
  unavailable: "bg-slate-100 text-slate-600",
};
