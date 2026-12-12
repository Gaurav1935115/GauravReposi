import { describe, expect, it } from "vitest";
import { factSummary, filterFacts, priceText, type ProductFact } from "./knowledge";

const f = (over: Partial<ProductFact>): ProductFact => ({
  product_id: "p1", variant_id: "v1", product_title: "Japan eSIM", variant_title: "5 GB - 30 Days", handle: null,
  status: "active", destination: "Japan", sim_type: "esim", recharge: false, data: "5 GB", data_mb: "5120",
  data_unlimited: false, validity: "30 days", validity_days: 30, calls: null, price: "7.99", sku: "T2",
  readable: "complete", updated_at: null, ...over,
});

describe("knowledge", () => {
  const facts = [
    f({}),
    f({ variant_id: "v2", product_id: "p2", destination: "UK", product_title: "UK Sim Card", sim_type: "physical", readable: "partial" }),
    f({ variant_id: "v3", status: "draft", readable: "unreadable" }),
  ];
  it("filters by text, status, SIM type and readability", () => {
    const all = { q: "", status: "active", sim: "all", readable: "all" } as const;
    expect(filterFacts(facts, all).map((x) => x.variant_id)).toEqual(["v1", "v2"]);
    expect(filterFacts(facts, { ...all, q: "uk" }).map((x) => x.variant_id)).toEqual(["v2"]);
    expect(filterFacts(facts, { ...all, sim: "esim" }).map((x) => x.variant_id)).toEqual(["v1"]);
    expect(filterFacts(facts, { ...all, status: "all", readable: "unreadable" }).map((x) => x.variant_id)).toEqual(["v3"]);
  });
  it("summarises active plans only", () => {
    expect(factSummary(facts)).toEqual({ products: 2, plans: 2, complete: 1, partial: 1, unreadable: 0 });
  });
  it("shows the stored price with its currency", () => {
    expect(priceText("7.99", "USD")).toBe("$7.99");
    expect(priceText("499", "INR")).toBe("₹499.00");
    expect(priceText(null, "USD")).toBe("—");
  });
});
