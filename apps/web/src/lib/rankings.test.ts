import { describe, expect, it } from "vitest";
import { filterAndSort, movementLabel, rankLabel, sparkPoints, type KeywordRank } from "./rankings";

const k = (keyword: string, rank: number | null, extra: Partial<KeywordRank> = {}): KeywordRank => ({
  keyword, country: "US", device: "desktop", date: "2026-12-12", rank, depth: 20, url: null,
  previous_date: null, previous_rank: null, change: null, movement: "first", best_rank: rank,
  competitors: [], history: [], ...extra,
});

describe("rankings", () => {
  it("labels ranks and movement", () => {
    expect(rankLabel(k("a", 3))).toBe("#3");
    expect(rankLabel(k("a", null))).toBe("Not in top 20");
    expect(movementLabel({ movement: "up", change: 2, previous_rank: 5 })).toEqual({ text: "▲ 2", tone: "good" });
    expect(movementLabel({ movement: "down", change: -4, previous_rank: 2 })).toEqual({ text: "▼ 4", tone: "bad" });
    expect(movementLabel({ movement: "lost", change: null, previous_rank: 12 }).text).toBe("dropped out (was #12)");
  });

  it("filters and sorts", () => {
    const ks = [
      k("c", null), k("b", 12, { movement: "down", change: -3 }), k("a", 4, { movement: "up", change: 1 }),
      k("d", null, { country: "GB", movement: "lost", previous_rank: 15 }),
    ];
    expect(filterAndSort(ks, "all", "rank", "all", "").map((x) => x.keyword)).toEqual(["a", "b", "c", "d"]);
    expect(filterAndSort(ks, "top_10", "rank", "all", "").map((x) => x.keyword)).toEqual(["a"]);
    expect(filterAndSort(ks, "not_ranking", "rank", "all", "").map((x) => x.keyword)).toEqual(["c", "d"]);
    expect(filterAndSort(ks, "moved", "change", "all", "").map((x) => x.keyword)).toEqual(["d", "b", "a"]);
    expect(filterAndSort(ks, "all", "rank", "GB", "").map((x) => x.keyword)).toEqual(["d"]);
    expect(filterAndSort(ks, "all", "keyword", "all", "B").map((x) => x.keyword)).toEqual(["b"]);
  });

  it("draws rank 1 at the top and not-ranking at the bottom", () => {
    expect(sparkPoints([{ date: "x", rank: 1 }, { date: "y", rank: null }], 20, 80, 20)).toBe("0.0,0.0 80.0,20.0");
    expect(sparkPoints([{ date: "x", rank: 1 }], 20)).toBe("");
  });
});
