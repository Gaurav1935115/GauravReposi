export type Recommendation = {
  id: string;
  brand_id: string;
  rule_key: string;
  title: string;
  summary: string;
  explanation: string | null;
  evidence: Record<string, unknown>;
  risk: "low" | "medium" | "high";
  priority: number;
  status: "open" | "approved" | "rejected" | "done" | "expired";
  period_start: string;
  period_end: string;
  owner_user_id: string | null;
  owner_email: string | null;
  decided_by_email: string | null;
  decided_at: string | null;
  decision_note: string | null;
  created_at: string;
  updated_at: string;
  can_decide: boolean;
};

export type Comment = { id: string; user_email: string; body: string; created_at: string };

export const STATUS_TABS = ["open", "approved", "done", "rejected", "expired", "all"] as const;
export type StatusTab = (typeof STATUS_TABS)[number];

export const RULE_LABELS: Record<string, string> = {
  roas_drop: "ROAS drop",
  tracking_discrepancy: "Tracking discrepancy",
  low_ctr_queries: "Low-CTR search queries",
  wasted_search_terms: "Wasted search terms",
  products_without_sales: "Products with traffic but no sales",
};

const isRecordList = (v: unknown): v is Array<Record<string, unknown>> =>
  Array.isArray(v) && v.length > 0 && v.every((x) => x !== null && typeof x === "object" && !Array.isArray(x));

/** Lists of records in the evidence (queries, search terms, products), shown as tables. */
export function evidenceTables(evidence: Record<string, unknown>): Array<{ name: string; columns: string[]; rows: Array<Record<string, unknown>> }> {
  return Object.entries(evidence)
    .filter(([k, v]) => k !== "sources" && isRecordList(v))
    .map(([k, v]) => {
      const rows = v as Array<Record<string, unknown>>;
      const columns = [...new Set(rows.flatMap((r) => Object.keys(r)))];
      return { name: k.replaceAll("_", " "), columns, rows };
    });
}

/** Which buttons a recommendation offers; the API enforces the same rules. */
export function availableDecisions(r: Pick<Recommendation, "status" | "can_decide" | "owner_user_id">, userId: string | null) {
  const out: Array<"approve" | "reject" | "done" | "reopen"> = [];
  if (r.status === "open" && r.can_decide) out.push("approve", "reject");
  if (r.status === "approved" && (r.can_decide || (userId !== null && r.owner_user_id === userId))) out.push("done");
  if (["approved", "rejected", "expired"].includes(r.status) && r.can_decide) out.push("reopen");
  return out;
}

/** Flatten evidence into label/value rows for display; nested lists stay as tables elsewhere. */
export function evidenceRows(evidence: Record<string, unknown>): Array<[string, string]> {
  const rows: Array<[string, string]> = [];
  const walk = (obj: Record<string, unknown>, prefix: string) => {
    for (const [k, v] of Object.entries(obj)) {
      if (k === "sources" || isRecordList(v)) continue;
      const key = prefix ? `${prefix} ${k}` : k;
      if (v !== null && typeof v === "object" && !Array.isArray(v)) walk(v as Record<string, unknown>, key);
      else rows.push([key.replaceAll("_", " "), Array.isArray(v) ? v.join(", ") : String(v)]);
    }
  };
  walk(evidence, "");
  return rows;
}

export type RunState = {
  status: "never" | "queued" | "running" | "done" | "failed";
  trigger: string | null;
  started_at: string | null;
  finished_at: string | null;
  result: {
    created?: number; updated?: number; expired?: number; skipped?: string;
    ai?: "on" | "off"; explained?: number; ai_errors?: number; ai_error?: string; error?: string; detail?: string | null;
  } | null;
};

export const runActive = (s: RunState | null) => s?.status === "queued" || s?.status === "running";

/** One line under the Run now button, in the viewer's local time. */
export function runText(s: RunState | null, now: Date = new Date()): string {
  if (!s || s.status === "never") return "Rules run every morning at 07:45 IST.";
  const t = (iso: string | null) =>
    iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" }) : "";
  if (runActive(s)) {
    const secs = s.started_at ? Math.max(0, Math.round((now.getTime() - new Date(s.started_at).getTime()) / 1000)) : 0;
    return `${s.status === "queued" ? "Starting" : "Running"}… (${secs}s)`;
  }
  const r = s.result ?? {};
  if (s.status === "failed") {
    const why = r.error ? ` (${r.error}${r.detail ? `: ${r.detail}` : ""})` : "";
    return `Last run failed at ${t(s.finished_at)}${why}. Try again or check the worker logs.`;
  }
  const how = s.trigger === "manual" ? "Run now" : "Morning run";
  const counts = `${r.created ?? 0} new, ${r.updated ?? 0} refreshed, ${r.expired ?? 0} expired`;
  const nothing = (r.created ?? 0) + (r.updated ?? 0) === 0 ? " No rule found anything to flag." : "";
  let ai = "";
  if (r.ai === "off") ai = " AI explanations off: no Claude key found.";
  else if (r.ai === "on") {
    ai = ` AI explanations written: ${r.explained ?? 0}.`;
    if (r.ai_errors) ai += ` ${r.ai_errors} failed (${r.ai_error ?? "error"}).`;
  }
  return `${how} finished ${t(s.finished_at)}: ${counts}.${nothing}${ai}`;
}
