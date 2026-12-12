import { describe, expect, it } from "vitest";
import { filterIssueProducts, issueLabel, type IssueProduct } from "./merchantCenter";

const p = (id: string, status: IssueProduct["status"], codes: string[], title = id): IssueProduct => ({
  product_id: `online:en:US:${id}`, offer_id: id, title, link: null, status, codes, disapproving: status === "disapproved",
});
const rows = [p("usa-esim", "disapproved", ["image_unwanted_overlays"], "USA eSIM"), p("uk", "approved", ["language_mismatch"]), p("fr", "limited", ["image_unwanted_overlays", "price_mismatch"])];

describe("merchant center helpers", () => {
  it("labels issues", () => {
    expect(issueLabel({ code: "image_unwanted_overlays", description: "Promotional overlay on image" })).toBe("Promotional overlay on image");
    expect(issueLabel({ code: "price_mismatch", description: null })).toBe("price mismatch");
  });
  it("filters products by issue, status and text", () => {
    expect(filterIssueProducts(rows, "image_unwanted_overlays", "all", "").map((r) => r.offer_id)).toEqual(["usa-esim", "fr"]);
    expect(filterIssueProducts(rows, "all", "approved", "").map((r) => r.offer_id)).toEqual(["uk"]);
    expect(filterIssueProducts(rows, "all", "all", "usa").map((r) => r.offer_id)).toEqual(["usa-esim"]);
  });
});
