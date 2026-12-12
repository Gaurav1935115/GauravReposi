import { describe, expect, it } from "vitest";
import {
  adGroups, cleanUrl, displayLength, editorCsv, lines, matchesAd, DEFAULT_AD_FILTERS, setStatusLabel,
  type Ad, type CopySet,
} from "./creative";

const ad = (over: Partial<Ad>): Ad => ({
  ad_id: "1", ad_group_id: "10", ad_group: "Japan", campaign: "Asia", status: "ENABLED", ad_strength: "GOOD",
  approval_status: "APPROVED", final_url: "https://etravelsim.com/products/japan-esim?utm_source=g",
  domain: "etravelsim.com", path1: null, path2: null,
  headlines: [{ text: "Japan eSIM", label: "BEST", pinned: null }], descriptions: [],
  cost: 10, clicks: 1, impressions: 10, ctr: 0.1, conversions: 0, conversions_value: 0, cpa: null, roas: null,
  ...over,
});

describe("creative helpers", () => {
  it("counts keyword insertion by its default text", () => {
    expect(displayLength("{KeyWord:Japan eSIM} today")).toBe(16);
    expect(displayLength("Plain")).toBe(5);
  });
  it("filters ads by status, domain, strength and text", () => {
    expect(matchesAd(ad({}), DEFAULT_AD_FILTERS)).toBe(true);
    expect(matchesAd(ad({ status: "PAUSED" }), DEFAULT_AD_FILTERS)).toBe(false);
    expect(matchesAd(ad({}), { ...DEFAULT_AD_FILTERS, domain: "matrix.in" })).toBe(false);
    expect(matchesAd(ad({}), { ...DEFAULT_AD_FILTERS, q: "JAPAN esim" })).toBe(true);
    expect(matchesAd(ad({}), { ...DEFAULT_AD_FILTERS, strength: "POOR" })).toBe(false);
  });
  it("lists ad groups busiest first and strips tracking", () => {
    const g = adGroups([ad({}), ad({ ad_id: "2", cost: 5 }), ad({ ad_id: "3", ad_group_id: "20", ad_group: "UK", cost: 30 })]);
    expect(g.map((x) => [x.name, x.cost])).toEqual([["UK", 30], ["Japan", 15]]);
    expect(cleanUrl("https://etravelsim.com/products/japan-esim?utm_source=g")).toBe("https://etravelsim.com/products/japan-esim");
  });
  it("exports approved copy as a paused responsive search ad row", () => {
    const set = {
      campaign_name: "Asia", ad_group_name: "Japan", final_url: "https://etravelsim.com/x",
      ad: { headlines: ["A", "B", "=C"], descriptions: ["D1", "D2"], path1: "japan", path2: "" },
    } as unknown as CopySet;
    const [head, row] = editorCsv([set]).trim().split("\r\n");
    expect(head.startsWith("Campaign,Ad group,Ad type,Status,Headline 1")).toBe(true);
    expect(head.endsWith("Description 4,Path 1,Path 2,Final URL")).toBe(true);
    expect(row.startsWith("Asia,Japan,Responsive search ad,Paused,A,B,'=C,")).toBe(true);
    expect(row.endsWith("D1,D2,,,japan,,https://etravelsim.com/x")).toBe(true);
  });
  it("labels status and splits lines", () => {
    expect(setStatusLabel({ status: "draft_ready", job: null })).toBe("Ready for review");
    expect(setStatusLabel({ status: "new", job: "copy" })).toBe("Writing…");
    expect(lines(" a \n\n b ")).toEqual(["a", "b"]);
  });
});
