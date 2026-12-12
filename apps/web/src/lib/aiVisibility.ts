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

// ---- AI answers (prompt tracking) ----

export type EngineKey = "chatgpt" | "gemini" | "perplexity" | "claude";
export const ENGINE_KEYS: EngineKey[] = ["chatgpt", "gemini", "perplexity", "claude"];

export type Competitor = { name: string; terms: string[]; domain: string };
export type AnswerSettings = {
  engines: EngineKey[];
  models: Record<string, string>;
  country: string;
  brand_terms: string[];
  competitors: Competitor[];
  monthly_budget_usd: string;
  weekly: boolean;
};
export type Prompt = { id: string; text: string; active: boolean; created_at: string };
export type Cell = {
  answer_id: string;
  checked_at: string;
  mentioned: boolean;
  position: number | null;
  cited: boolean;
  brands_in_order: string[];
  error: string | null;
};
export type PromptResult = { prompt_id: string | null; text: string; active: boolean; engines: Partial<Record<EngineKey, Cell>> };
export type EngineSummary = {
  engine: EngineKey;
  label: string;
  answers: number;
  mentioned: number;
  cited: number;
  mention_rate: number | null;
  citation_rate: number | null;
  avg_position: number | null;
};
export type Voice = { name: string; is_brand: boolean; answers: number; first: number; share: number | null };
export type AnswerRun = {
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
  mention_rate: number | null;
};
export type CitedDomain = { domain: string; answers: number; is_brand: boolean; competitor: string | null };
export type AnswersData = {
  brand_id: string;
  name: string;
  domain: string;
  settings: AnswerSettings;
  engine_labels: Record<string, string>;
  prompts: Prompt[];
  results: PromptResult[];
  summary: EngineSummary[];
  share_of_voice: Voice[];
  cited_domains: CitedDomain[];
  runs: AnswerRun[];
  running: boolean;
  month_spend_usd: string;
  can_edit: boolean;
  can_manage: boolean;
  source: string;
  note: string;
};
export type AnswerDetail = {
  id: string;
  prompt_text: string;
  engine: EngineKey;
  model: string | null;
  country: string | null;
  checked_at: string;
  answer_text: string | null;
  citations: { url: string; title: string; domain: string }[];
  mentioned: boolean;
  position: number | null;
  cited: boolean;
  brands_in_order: string[];
  competitors_cited: string[];
  cost_usd: string;
  error: string | null;
};
export type PromptIdea = { text: string; impressions: number; clicks: number };

export function pct(rate: number | null | undefined): string {
  return rate === null || rate === undefined ? "–" : `${Math.round(rate * 100)}%`;
}

/** What one answer says about the brand, for a grid cell. */
export function cellView(c: Cell | undefined): { text: string; tone: "good" | "warn" | "bad" | "muted"; title: string } {
  if (!c) return { text: "–", tone: "muted", title: "Not checked yet" };
  if (c.error) return { text: "Error", tone: "bad", title: c.error };
  const others = c.brands_in_order.length ? `Named in order: ${c.brands_in_order.join(", ")}.` : "No tracked brand named.";
  if (c.mentioned) {
    return { text: `#${c.position}${c.cited ? " · cited" : ""}`, tone: "good", title: `Mentioned ${ordinal(c.position ?? 0)}${c.cited ? " and your site is cited" : ""}. ${others}` };
  }
  if (c.cited) return { text: "Cited only", tone: "warn", title: `Your site is a source but the answer doesn't name you. ${others}` };
  return { text: "Not named", tone: "bad", title: others };
}

/** Sort value for a cell: named first (higher is better), then cited, then not named, then unchecked. */
export function cellScore(c: Cell | undefined): number {
  if (!c || c.error) return -2;
  if (c.mentioned) return 100 - (c.position ?? 50) + (c.cited ? 0.5 : 0);
  return c.cited ? 0 : -1;
}

export function ordinal(n: number): string {
  const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return `${n}${s}`;
}

/** One competitor per line: "Name | other names, comma separated | domain". */
export function parseCompetitors(text: string): { competitors: Competitor[]; errors: string[] } {
  const competitors: Competitor[] = [];
  const errors: string[] = [];
  text.split("\n").forEach((line, i) => {
    const raw = line.trim();
    if (!raw) return;
    const [name = "", terms = "", domain = ""] = raw.split("|").map((x) => x.trim());
    if (!name) return errors.push(`Line ${i + 1}: a name is needed.`);
    if (domain && !/^[a-z0-9.-]+\.[a-z]{2,}$/i.test(domain.replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/\/.*$/, ""))) {
      return errors.push(`Line ${i + 1}: "${domain}" doesn't look like a domain.`);
    }
    competitors.push({
      name,
      terms: terms.split(",").map((t) => t.trim()).filter(Boolean),
      domain: domain.replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/\/.*$/, "").toLowerCase(),
    });
  });
  return { competitors, errors };
}

export function formatCompetitors(cs: Competitor[]): string {
  return cs.map((c) => [c.name, c.terms.join(", "), c.domain].join(" | ")).join("\n");
}

/** Prompts typed one per line: trimmed, inner spaces collapsed, blanks and repeats dropped. */
export function parsePrompts(text: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const line of text.split("\n")) {
    const t = line.split(/\s+/).filter(Boolean).join(" ").slice(0, 500);
    if (t.length < 3 || seen.has(t.toLowerCase())) continue;
    seen.add(t.toLowerCase());
    out.push(t);
  }
  return out;
}
