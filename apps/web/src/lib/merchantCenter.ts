/** Merchant Center section of Performance Marketing: API types and labels. All numbers come from the API. */
import type { Total } from "./searchConsole";

export type ProductStatus = "approved" | "limited" | "disapproved" | "pending" | "not_listed";

export const STATUS_LABEL: Record<ProductStatus, string> = {
  approved: "Approved",
  limited: "Limited",
  disapproved: "Disapproved",
  pending: "Pending review",
  not_listed: "Not in Shopping",
};

export const STATUS_HELP: Record<ProductStatus, string> = {
  approved: "Approved in every country it targets",
  limited: "Approved in some countries, disapproved in others",
  disapproved: "Can't show anywhere until the issue is fixed",
  pending: "Google is still reviewing it",
  not_listed: "Not sent to any Shopping destination (for example excluded in the feed)",
};

export type Feed = {
  products: number;
  offers: number;
  in_stock: number;
  by_status: Record<ProductStatus, number>;
  approval_rate: number | null;
  snapshot_date: string | null;
};

export type Issue = {
  code: string;
  servability: string;
  description: string | null;
  attribute: string | null;
  documentation: string | null;
  resolution: string | null;
  products: number;
  offers: number;
};

export type IssueProduct = {
  product_id: string;
  offer_id: string | null;
  title: string | null;
  link: string | null;
  status: ProductStatus | null;
  codes: string[];
  disapproving: boolean;
};

export type Offer = {
  offer_id: string;
  title: string | null;
  clicks: number;
  impressions: number;
  ctr: number | null;
  prev_clicks: number;
  prev_impressions: number;
  click_change: number;
};

export type BrandMerchant = {
  brand_id: string;
  brand: string;
  name: string;
  feed: Feed | null;
  issues: Issue[];
  issue_products: IssueProduct[];
  start: string | null;
  end: string | null;
  previous_start: string | null;
  previous_end: string | null;
  totals: Total[];
  daily: { date: string; clicks: number | null; impressions: number | null }[];
  offers: Offer[];
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
};

export type MerchantCenter = { days: number; brands: BrandMerchant[]; note: string };

/** Readable label for an issue: Google's short description, else the code with spaces. */
export function issueLabel(i: Pick<Issue, "code" | "description">): string {
  return i.description || i.code.replace(/_/g, " ");
}

/** Products with issues, narrowed by issue code and/or status, and a text filter on title or offer id. */
export function filterIssueProducts(rows: IssueProduct[], code: string, statusFilter: string, text: string): IssueProduct[] {
  const t = text.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (code === "all" || r.codes.includes(code)) &&
      (statusFilter === "all" || r.status === statusFilter) &&
      (!t || (r.title ?? "").toLowerCase().includes(t) || (r.offer_id ?? "").toLowerCase().includes(t)),
  );
}
