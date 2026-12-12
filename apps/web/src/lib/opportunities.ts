/** Opportunity queue: API types and small helpers. All numbers come from the API. */

export type Kind = "search_near_miss" | "competitor_gap" | "ai_answer_gap" | "link_gap";
export type Status = "open" | "snoozed" | "dismissed" | "done" | "resolved";
export type Opportunity = {
  id: string;
  kind: Kind;
  kind_label: string;
  market: string;
  title: string;
  action: string;
  est_visits: number | null; // ESTIMATE
  demand: number | null;
  position: number | null;
  ranking_page: string | null;
  effort: "low" | "medium" | "high";
  priority: "high" | "medium" | "low";
  evidence: Record<string, unknown>;
  source: string;
  status: Status;
  snoozed_until: string | null;
  content_piece_id: string | null;
  content_status: string | null;
  first_seen_at: string;
  last_seen_at: string;
  is_new: boolean;
};
export type Source = { kind: Kind; label: string; count: number; as_of: string | null; note: string | null };
export type Opportunities = {
  brand_id: string;
  name: string;
  opportunities: Opportunity[];
  sources: Source[];
  refreshed_at: string | null;
  can_triage: boolean;
  can_brief: boolean;
  assumptions: { ctr_by_position: Record<string, number>; ctr_page_two: number; near_miss_target_position: number; gap_target_position: number };
  data_status: "cached" | "unavailable";
  note: string;
};

export type Filters = { status: string; kind: string; priority: string; market: string; q: string; onlyNew: boolean };
export const DEFAULT_FILTERS: Filters = { status: "open", kind: "all", priority: "all", market: "all", q: "", onlyNew: false };

/** "open" also shows ones with a brief in progress; "briefed" shows only those. */
export function matches(o: Opportunity, f: Filters): boolean {
  if (f.status === "briefed") {
    if (!o.content_piece_id) return false;
  } else if (f.status !== "all" && o.status !== f.status) return false;
  if (f.kind !== "all" && o.kind !== f.kind) return false;
  if (f.priority !== "all" && o.priority !== f.priority) return false;
  if (f.market !== "all" && (o.market || "All markets") !== f.market) return false;
  if (f.onlyNew && !o.is_new) return false;
  const q = f.q.trim().toLowerCase();
  return !q || o.title.toLowerCase().includes(q) || o.action.toLowerCase().includes(q);
}

/** Headline numbers for the open queue. The visits total is a sum of estimates and says so. */
export function summary(rows: Opportunity[]): { open: number; high: number; estVisits: number; isNew: number } {
  const open = rows.filter((o) => o.status === "open");
  return {
    open: open.length,
    high: open.filter((o) => o.priority === "high").length,
    estVisits: open.reduce((s, o) => s + (o.est_visits ?? 0), 0),
    isNew: open.filter((o) => o.is_new).length,
  };
}

export const whole = (v: number | null | undefined) => (v === null || v === undefined ? "–" : Math.round(v).toLocaleString("en-IN"));
