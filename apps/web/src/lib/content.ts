import { escapeHtml, markdownToHtml } from "./markdown";

export type Check = { id: string; level: "error" | "warning" | "ok"; message: string; items: string[] };
export type OutlineSection = { heading: string; points: string[] };
export type Brief = {
  title: string;
  search_intent: string;
  audience: string;
  angle: string;
  outline: OutlineSection[];
  faq_questions: string[];
  products_to_feature: string[];
  facts_to_use: string[];
  gaps: string[];
};
export type Draft = {
  meta_title: string;
  meta_description: string;
  slug: string;
  h1: string;
  body_markdown: string;
  faq: { question: string; answer: string }[];
};
export type PieceStatus = "new" | "brief_ready" | "draft_ready" | "approved" | "rejected";
export type PieceSummary = {
  id: string;
  brand_id: string;
  title: string;
  target_keyword: string;
  language: string;
  status: PieceStatus;
  job: "brief" | "draft" | null;
  last_error: string | null;
  revision: number;
  errors: number;
  warnings: number;
  ai_cost_usd: string;
  created_by_email: string | null;
  approved_by_email: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
};
export type SourceFact = {
  product_title: string; variant_title: string; handle: string | null; destination: string | null;
  data: string | null; validity: string | null; calls: string | null; price: string | null;
};
export type Sources = {
  facts: SourceFact[];
  kb: { id: string; type: string; title: string; version: number; body: string }[];
  queries: { query: string; clicks: number; impressions: number; position: number | null }[];
};
export type Piece = PieceSummary & {
  notes: string | null;
  brief: Brief | null;
  draft: Draft | null;
  checks: Check[];
  sources: Sources | null;
  can_edit: boolean;
  can_approve: boolean;
};
export type PieceList = { pieces: PieceSummary[]; ai_configured: boolean };
export type Version = {
  revision: number; event: string; status: string; changed_by_email: string | null; note: string | null;
  created_at: string; has_draft: boolean;
};
export type Suggestion = {
  query: string; clicks: number; impressions: number; position: number | null; top_page: string | null; has_article: boolean;
};

export const STATUS_TEXT: Record<PieceStatus, string> = {
  new: "New",
  brief_ready: "Brief ready",
  draft_ready: "Draft ready for review",
  approved: "Approved",
  rejected: "Rejected",
};
export const STATUS_STYLE: Record<PieceStatus, string> = {
  new: "bg-slate-100 text-slate-700",
  brief_ready: "bg-blue-50 text-blue-800",
  draft_ready: "bg-amber-50 text-amber-800",
  approved: "bg-green-50 text-green-800",
  rejected: "bg-red-50 text-red-800",
};
export const EVENT_TEXT: Record<string, string> = {
  created: "Article created",
  brief_generated: "AI wrote the brief",
  brief_failed: "Brief failed",
  brief_edited: "Brief edited",
  draft_generated: "AI wrote the draft",
  draft_failed: "Draft failed",
  draft_edited: "Draft edited",
  approve: "Approved",
  reject: "Rejected",
  reopen: "Reopened",
};

export function statusLabel(p: Pick<PieceSummary, "status" | "job">): string {
  if (p.job === "brief") return "Writing brief…";
  if (p.job === "draft") return "Writing draft…";
  return STATUS_TEXT[p.status];
}

/** The outline as editable text: "## Heading" lines, each followed by "- point" lines. */
export function outlineToText(outline: OutlineSection[]): string {
  return outline.map((s) => [`## ${s.heading}`, ...s.points.map((p) => `- ${p}`)].join("\n")).join("\n\n");
}

export function textToOutline(text: string): OutlineSection[] {
  const out: OutlineSection[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const h = /^#{1,3}\s*(.+)$/.exec(line);
    if (h) out.push({ heading: h[1].trim(), points: [] });
    else {
      const point = line.replace(/^[-*]\s*/, "");
      if (out.length === 0) out.push({ heading: point, points: [] });
      else out[out.length - 1].points.push(point);
    }
  }
  return out;
}

export const lines = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);

/** FAQ as editable text: "Q: …" then "A: …" (answers may span lines). */
export function faqToText(faq: Draft["faq"]): string {
  return faq.map((f) => `Q: ${f.question}\nA: ${f.answer}`).join("\n\n");
}

export function textToFaq(text: string): Draft["faq"] {
  const out: Draft["faq"] = [];
  let cur: { question: string; answer: string } | null = null;
  let inAnswer = false;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const q = /^Q:\s*(.*)$/i.exec(line);
    const a = /^A:\s*(.*)$/i.exec(line);
    if (q) {
      if (cur) out.push(cur);
      cur = { question: q[1], answer: "" };
      inAnswer = false;
    } else if (a && cur) {
      cur.answer = a[1];
      inAnswer = true;
    } else if (line && cur) {
      if (inAnswer) cur.answer = `${cur.answer} ${line}`.trim();
      else cur.question = `${cur.question} ${line}`.trim();
    }
  }
  if (cur) out.push(cur);
  return out.filter((f) => f.question);
}

/** The article as one Markdown file, with its SEO fields as front matter. */
export function draftToMarkdown(d: Draft): string {
  const fm = [
    "---",
    `title: ${JSON.stringify(d.meta_title)}`,
    `description: ${JSON.stringify(d.meta_description)}`,
    `slug: ${d.slug}`,
    "---",
  ].join("\n");
  const faq = d.faq.length ? `\n\n## FAQ\n\n${d.faq.map((f) => `### ${f.question}\n\n${f.answer}`).join("\n\n")}` : "";
  return `${fm}\n\n# ${d.h1}\n\n${d.body_markdown.trim()}${faq}\n`;
}

/** The article body as HTML for pasting into the Shopify blog editor (HTML view). */
export function draftToHtml(d: Draft): string {
  const faq = d.faq.length
    ? `\n<h2>FAQ</h2>\n${d.faq.map((f) => `<h3>${escapeHtml(f.question)}</h3>\n<p>${escapeHtml(f.answer)}</p>`).join("\n")}`
    : "";
  return `${markdownToHtml(d.body_markdown)}${faq}`;
}

export function wordCount(s: string): number {
  return (s.match(/\w+/g) ?? []).length;
}

export function lengthHint(n: number, lo: number, hi: number): string {
  return n < lo ? `${n} characters (aim for ${lo}-${hi})` : n > hi ? `${n} characters (over ${hi})` : `${n} characters`;
}
