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

describe("run status line", () => {
  it("describes each state", async () => {
    const { runText, runActive } = await import("./actions");
    expect(runText(null)).toContain("07:45");
    const running = { status: "running", trigger: "manual", started_at: "2026-12-12T10:00:00Z", finished_at: null, result: null } as const;
    expect(runActive(running)).toBe(true);
    expect(runText(running, new Date("2026-12-12T10:00:12Z"))).toBe("Running… (12s)");
    const done = { ...running, status: "done", finished_at: "2026-12-12T10:01:00Z", result: { created: 2, updated: 5, expired: 0 } } as const;
    expect(runActive(done)).toBe(false);
    expect(runText(done)).toMatch(/^Run now finished .*: 2 new, 5 refreshed, 0 expired\.$/);
    expect(runText({ ...done, status: "failed", result: { error: "OperationalError" } })).toContain("failed at");
    expect(runText({ ...done, status: "failed", result: { error: "OperationalError" } })).toContain("(OperationalError)");
    expect(runText({ ...done, result: { created: 0, updated: 0, expired: 0, ai: "off" } })).toMatch(/No rule found anything to flag\. AI explanations off: no Claude key found\.$/);
    expect(runText({ ...done, result: { created: 1, updated: 2, ai: "on", explained: 1, ai_errors: 2, ai_error: "AuthenticationError" } }))
      .toMatch(/AI explanations written: 1\. 2 failed \(AuthenticationError\)\.$/);
  });
});
