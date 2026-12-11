import { describe, expect, it } from "vitest";
import { availableDecisions, evidenceRows, evidenceTables } from "./actions";

describe("action centre helpers", () => {
  it("offers only the decisions the user may take", () => {
    expect(availableDecisions({ status: "open", can_decide: true, owner_user_id: null }, "u1")).toEqual(["approve", "reject"]);
    expect(availableDecisions({ status: "open", can_decide: false, owner_user_id: "u1" }, "u1")).toEqual([]);
    expect(availableDecisions({ status: "approved", can_decide: false, owner_user_id: "u1" }, "u1")).toEqual(["done"]);
    expect(availableDecisions({ status: "rejected", can_decide: true, owner_user_id: null }, "u1")).toEqual(["reopen"]);
  });
  it("flattens nested evidence and skips lists shown elsewhere", () => {
    const rows = evidenceRows({ current: { roas: "2.0", ad_cost: "100" }, drop: "0.33", sources: [{ a: 1 }], zero_days: ["d1", "d2"] });
    expect(rows).toEqual([["current roas", "2.0"], ["current ad cost", "100"], ["drop", "0.33"], ["zero days", "d1, d2"]]);
  });
  it("turns lists of records into tables", () => {
    const t = evidenceTables({ search_terms: [{ search_term: "a", cost: "1" }, { search_term: "b", clicks: 3 }], sources: [{ s: 1 }] });
    expect(t).toEqual([{ name: "search terms", columns: ["search_term", "cost", "clicks"], rows: [{ search_term: "a", cost: "1" }, { search_term: "b", clicks: 3 }] }]);
  });
});
