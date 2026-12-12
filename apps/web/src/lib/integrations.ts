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
  running?: Running | null;
  google_account?: string | null;
};

export type Running = { kind: string; started_at: string; progress_done: number | null; progress_total: number | null };

/** What a running sync has done so far, for the progress line (connectors that don't report show none). */
export function progressText(r: Running, integrationKey: string): { label: string; percent: number | null } {
  if (r.progress_total == null || r.progress_done == null || r.progress_total === 0) {
    return { label: "Sync running", percent: null };
  }
  const what = integrationKey === "dataforseo" ? "keywords checked" : integrationKey === "search_console" ? "days loaded" : "done";
  return {
    label: `${r.progress_done} of ${r.progress_total} ${what}`,
    percent: Math.min(100, Math.round((100 * r.progress_done) / r.progress_total)),
  };
}

export type Keyword = { keyword: string; country: string; device?: string; language?: string };

/** Countries the rank tracker supports (must match the API's LOCATIONS), with the names people type. */
export const COUNTRIES: Record<string, string[]> = {
  US: ["united states", "usa", "america", "united states of america"],
  GB: ["united kingdom", "uk", "great britain", "britain", "england"],
  IN: ["india"], AU: ["australia"], CA: ["canada"], DE: ["germany", "deutschland"], FR: ["france"],
  IT: ["italy", "italia"], ES: ["spain", "espana", "españa"], NL: ["netherlands", "holland"],
  AE: ["united arab emirates", "uae"], SG: ["singapore"], JP: ["japan"], TH: ["thailand"],
  NZ: ["new zealand"], IE: ["ireland"],
};

/** Search language per country when the line doesn't give one. */
const LANGUAGE: Record<string, string> = { DE: "de", FR: "fr", IT: "it", ES: "es", NL: "nl", JP: "ja", TH: "th", AE: "ar" };

const BY_NAME = new Map<string, string>(
  Object.entries(COUNTRIES).flatMap(([code, names]): [string, string][] => [
    [code.toLowerCase(), code], ...names.map((n): [string, string] => [n, code]),
  ]),
);

export function countryCode(value: string): string | null {
  return BY_NAME.get(value.trim().toLowerCase().replace(/\s+/g, " ")) ?? null;
}

/**
 * Parse one keyword per line as "keyword | country | device | language", e.g. "esim usa | Germany | mobile".
 * Country may be a name or a two-letter code. Device defaults to desktop; language defaults to the
 * country's main search language (German for Germany, English for the US). Bad lines are summarised in
 * one message rather than listed one by one.
 */
export function parseKeywords(text: string): { keywords: Keyword[]; errors: string[] } {
  const keywords: Keyword[] = [];
  const badCountry: number[] = [];
  const badDevice: number[] = [];
  const unknown = new Set<string>();
  text.split("\n").forEach((line, i) => {
    const parts = line.split("|").map((p) => p.trim());
    if (!parts[0]) return;
    const [keyword, country = "", device = "", language = ""] = parts;
    // A pasted header row ("keyword | country | device") is not a keyword.
    if (keyword.toLowerCase() === "keyword" && (!country || country.toLowerCase() === "country")) return;
    const code = countryCode(country);
    if (!code) {
      badCountry.push(i + 1);
      if (country) unknown.add(country);
      return;
    }
    if (device && !["desktop", "mobile"].includes(device.toLowerCase())) {
      badDevice.push(i + 1);
      return;
    }
    keywords.push({
      keyword, country: code, device: (device || "desktop").toLowerCase(),
      language: (language || LANGUAGE[code] || "en").toLowerCase(),
    });
  });
  const errors: string[] = [];
  if (badCountry.length) {
    const what = unknown.size ? ` (not recognised: ${[...unknown].slice(0, 3).join(", ")})` : "";
    errors.push(
      `${lines(badCountry)} need a country${what}. Use a name or code from: ${Object.keys(COUNTRIES).join(", ")}.`,
    );
  }
  if (badDevice.length) errors.push(`${lines(badDevice)}: device must be desktop or mobile.`);
  return { keywords, errors };
}

function lines(nums: number[]): string {
  const shown = nums.slice(0, 5).join(", ");
  return nums.length === 1 ? `Line ${shown}` : `${nums.length} lines (${shown}${nums.length > 5 ? ", …" : ""})`;
}

export function formatKeywords(keywords: Keyword[] | null | undefined): string {
  return (keywords ?? [])
    .map((k) => `${k.keyword} | ${k.country} | ${k.device ?? "desktop"}${k.language ? ` | ${k.language}` : ""}`)
    .join("\n");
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
  progress_done?: number | null;
  progress_total?: number | null;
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
  running: "bg-blue-100 text-blue-800",
  error: "bg-red-100 text-red-800",
  disconnected: "bg-slate-100 text-slate-600",
  live: "bg-green-100 text-green-800",
  cached: "bg-amber-100 text-amber-800",
  unavailable: "bg-slate-100 text-slate-600",
};
