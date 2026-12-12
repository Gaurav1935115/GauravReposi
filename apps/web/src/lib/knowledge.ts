/** Knowledge Base: API types, labels and filters. All facts come from the API; nothing is derived here. */

export type Readable = "complete" | "partial" | "unreadable";

export type ProductFact = {
  product_id: string;
  variant_id: string;
  product_title: string;
  variant_title: string;
  handle: string | null;
  status: string | null;
  destination: string | null;
  sim_type: "esim" | "physical" | "other";
  recharge: boolean;
  data: string | null;
  data_mb: string | null; // decimal as text
  data_unlimited: boolean;
  validity: string | null;
  validity_days: number | null;
  calls: string | null;
  price: string | null; // decimal as text, store currency
  sku: string | null;
  readable: Readable;
  updated_at: string | null;
};

export type BrandFacts = {
  brand_id: string;
  brand: string;
  name: string;
  currency: string;
  facts: ProductFact[];
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
};

export type ProductFacts = { brands: BrandFacts[]; note: string };

export type EntryType = "brand_guideline" | "policy" | "claim" | "glossary" | "competitor" | "learning";
export type EntryStatus = "draft" | "approved" | "archived";

export type Entry = {
  id: string;
  brand_id: string;
  type: EntryType;
  title: string;
  body: string;
  source_url: string | null;
  status: EntryStatus;
  version: number;
  created_by_email: string | null;
  updated_by_email: string | null;
  approved_by_email: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
  can_edit: boolean;
  can_approve: boolean;
};

export type Version = {
  version: number;
  status: EntryStatus;
  title: string;
  body: string;
  source_url: string | null;
  changed_by_email: string | null;
  note: string | null;
  created_at: string;
};

export const ENTRY_TYPES: { key: EntryType; label: string; one: string; hint: string }[] = [
  { key: "brand_guideline", one: "guideline", label: "Brand guidelines", hint: "Voice, tone, words to use and avoid, visual rules." },
  { key: "policy", one: "policy", label: "Policies", hint: "Refunds, activation, fair use, delivery: what customers are promised." },
  { key: "claim", one: "claim", label: "Approved claims", hint: "Marketing statements content may use, each with its proof." },
  { key: "glossary", one: "term", label: "Glossary", hint: "Terms and how the brand writes them (eSIM, top-up, hotspot...)." },
  { key: "competitor", one: "competitor note", label: "Competitors", hint: "Facts about competitors, with a source link." },
  { key: "learning", one: "learning", label: "Learnings", hint: "What worked or didn't, so it isn't repeated." },
];

export const STATUS_STYLE: Record<EntryStatus, string> = {
  draft: "bg-amber-100 text-amber-800",
  approved: "bg-green-100 text-green-800",
  archived: "bg-slate-100 text-slate-500",
};

export const READABLE_TEXT: Record<Readable, string> = {
  complete: "Data and validity read",
  partial: "Partly read",
  unreadable: "Not stated in title",
};

export const SIM_TEXT: Record<ProductFact["sim_type"], string> = { esim: "eSIM", physical: "Physical SIM", other: "Not stated" };

export type FactFilter = { q: string; status: "active" | "all"; sim: "all" | ProductFact["sim_type"]; readable: "all" | Readable };

export function filterFacts(facts: ProductFact[], f: FactFilter): ProductFact[] {
  const q = f.q.trim().toLowerCase();
  return facts.filter((x) =>
    (f.status === "all" || x.status === "active")
    && (f.sim === "all" || x.sim_type === f.sim)
    && (f.readable === "all" || x.readable === f.readable)
    && (!q || [x.destination, x.product_title, x.variant_title, x.sku].some((v) => v?.toLowerCase().includes(q))));
}

export function factSummary(facts: ProductFact[]) {
  const active = facts.filter((f) => f.status === "active");
  return {
    products: new Set(active.map((f) => f.product_id)).size,
    plans: active.length,
    complete: active.filter((f) => f.readable === "complete").length,
    partial: active.filter((f) => f.readable === "partial").length,
    unreadable: active.filter((f) => f.readable === "unreadable").length,
  };
}

const SYMBOL: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };

/** Shop price exactly as stored (two decimals), with the store currency. */
export function priceText(price: string | null, currency: string): string {
  if (price === null) return "—";
  const n = Number(price);
  if (!Number.isFinite(n)) return "—";
  return `${SYMBOL[currency] ?? `${currency} `}${n.toFixed(2)}`;
}

export function entryTypeLabel(t: EntryType): string {
  return ENTRY_TYPES.find((x) => x.key === t)?.label ?? t;
}
