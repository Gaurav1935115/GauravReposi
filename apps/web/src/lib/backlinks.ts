/** Backlink Intelligence: API types and small helpers. All numbers come from the API. */

export type Competitor = { name: string; domain: string };
export type BacklinkSettings = { competitors: Competitor[]; monthly_budget_usd: string; weekly: boolean };
export type Profile = {
  name: string;
  target: string;
  is_brand: boolean;
  rank: number | null;
  backlinks: number | null;
  referring_domains: number | null;
  referring_domains_nofollow: number | null;
  referring_main_domains: number | null;
  broken_backlinks: number | null;
  spam_score: number | null;
  error: string | null;
  prev_rank: number | null;
  prev_referring_domains: number | null;
};
export type LinkingSite = {
  domain: string;
  status: "live" | "lost";
  rank: number | null;
  backlinks: number | null;
  nofollow: number | null;
  sponsored: number | null;
  spam_score: number | null;
  likely_spam: boolean;
  first_seen: string | null;
  lost_date: string | null;
};
export type Anchor = { anchor: string; backlinks: number | null; referring_domains: number | null; nofollow: number | null; first_seen: string | null };
export type Gap = {
  domain: string;
  competitors: string[];
  competitor_count: number;
  domain_rank: number | null;
  spam_score: number | null;
  likely_spam: boolean;
  backlinks: number;
  nofollow: number;
  sponsored: number;
  first_seen: string | null;
};
export type BacklinkRun = {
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
};
export type Backlinks = {
  brand_id: string;
  name: string;
  domain: string;
  settings: BacklinkSettings;
  checked_at: string | null;
  profiles: Profile[];
  history: { checked_at: string; values: Record<string, number | null> }[];
  domains: LinkingSite[];
  new_domains: LinkingSite[];
  lost_domains: LinkingSite[];
  anchors: Anchor[];
  gaps: Gap[];
  gaps_total: number;
  runs: BacklinkRun[];
  running: boolean;
  month_spend_usd: string;
  can_manage: boolean;
  recent_days: number;
  spam_flag: number;
  source: string;
  data_status: "cached" | "unavailable";
  note: string;
};

export const n = (v: number | null | undefined) => (v === null || v === undefined ? "–" : v.toLocaleString("en-IN"));

/** "+12" / "-3" / null when there is no earlier check. */
export function delta(cur: number | null, prev: number | null): { text: string; tone: "good" | "bad" | "neutral" } | null {
  if (cur === null || prev === null) return null;
  const d = cur - prev;
  return { text: d === 0 ? "no change" : `${d > 0 ? "+" : ""}${d.toLocaleString("en-IN")}`, tone: d > 0 ? "good" : d < 0 ? "bad" : "neutral" };
}

/** What kind of links a site gives: mostly nofollow / sponsored (often paid or affiliate) or followed. */
export function linkKind(backlinks: number | null, nofollow: number | null, sponsored: number | null): string {
  const total = backlinks ?? 0;
  if (!total) return "–";
  if ((sponsored ?? 0) / total >= 0.5) return "Mostly sponsored";
  if ((nofollow ?? 0) / total >= 0.5) return "Mostly nofollow";
  return "Followed";
}

/** One competitor per line: "Name | domain". */
export function parseCompetitors(text: string): { competitors: Competitor[]; errors: string[] } {
  const competitors: Competitor[] = [];
  const errors: string[] = [];
  text.split("\n").forEach((line, i) => {
    if (!line.trim()) return;
    const [name = "", raw = ""] = line.split("|").map((x) => x.trim());
    const domain = raw.toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/\/.*$/, "");
    if (!name || !/^[a-z0-9.-]+\.[a-z]{2,}$/.test(domain)) errors.push(`Line ${i + 1}: write it as "Name | domain.com".`);
    else competitors.push({ name, domain });
  });
  if (competitors.length > 8) errors.push("At most 8 competitors.");
  return { competitors, errors };
}

export const formatCompetitors = (cs: Competitor[]) => cs.map((c) => `${c.name} | ${c.domain}`).join("\n");
