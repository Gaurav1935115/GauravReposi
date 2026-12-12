import { describe, expect, it } from "vitest";
import { DEFAULT_FILTERS, matches, summary, type Opportunity } from "./opportunities";

const o = (p: Partial<Opportunity>): Opportunity => ({
  id: "1", kind: "search_near_miss", kind_label: "", market: "", title: "japan esim", action: "Improve /p", est_visits: 100,
  demand: 1000, position: 6, ranking_page: null, effort: "low", priority: "high", evidence: {}, source: "", status: "open", snoozed_until: null,
  content_piece_id: null, content_status: null, first_seen_at: "", last_seen_at: "", is_new: false, ...p,
});

describe("opportunity filters", () => {
  it("filters by status, kind, market, search and new", () => {
    expect(matches(o({}), DEFAULT_FILTERS)).toBe(true);
    expect(matches(o({ status: "dismissed" }), DEFAULT_FILTERS)).toBe(false);
    expect(matches(o({ status: "dismissed" }), { ...DEFAULT_FILTERS, status: "all" })).toBe(true);
    expect(matches(o({}), { ...DEFAULT_FILTERS, status: "briefed" })).toBe(false);
    expect(matches(o({ content_piece_id: "x" }), { ...DEFAULT_FILTERS, status: "briefed" })).toBe(true);
    expect(matches(o({}), { ...DEFAULT_FILTERS, kind: "link_gap" })).toBe(false);
    expect(matches(o({}), { ...DEFAULT_FILTERS, market: "All markets" })).toBe(true);
    expect(matches(o({ market: "Canada (French)" }), { ...DEFAULT_FILTERS, market: "All markets" })).toBe(false);
    expect(matches(o({}), { ...DEFAULT_FILTERS, q: "IMPROVE" })).toBe(true);
    expect(matches(o({}), { ...DEFAULT_FILTERS, onlyNew: true })).toBe(false);
  });
  it("sums estimates over open items only", () => {
    const s = summary([o({}), o({ est_visits: null, priority: "low", is_new: true }), o({ status: "done", est_visits: 500 })]);
    expect(s).toEqual({ open: 2, high: 1, estVisits: 100, isNew: 1 });
  });
});
