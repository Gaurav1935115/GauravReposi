export type Point = { date: string; rank: number | null };

export type KeywordRank = {
  keyword: string;
  country: string;
  device: string;
  date: string;
  rank: number | null;
  depth: number;
  url: string | null;
  previous_date: string | null;
  previous_rank: number | null;
  change: number | null;
  movement: "up" | "down" | "same" | "new" | "lost" | "none" | "first";
  best_rank: number | null;
  competitors: string[];
  history: Point[];
};

export type BrandRanks = {
  brand_id: string;
  brand: string;
  name: string;
  domain: string | null;
  tracking: boolean;
  summary: Record<string, number>;
  keywords: KeywordRank[];
  source: string;
  fetched_at: string | null;
  data_status: "live" | "cached" | "unavailable";
};

export type Rankings = { start: string; end: string; brands: BrandRanks[]; note: string };

export function rankLabel(k: Pick<KeywordRank, "rank" | "depth">): string {
  return k.rank === null ? `Not in top ${k.depth}` : `#${k.rank}`;
}

/** Movement since the previous check, with a colour hint (gain = good, loss = bad). */
export function movementLabel(k: Pick<KeywordRank, "movement" | "change" | "previous_rank">): {
  text: string;
  tone: "good" | "bad" | "neutral";
} {
  switch (k.movement) {
    case "up":
      return { text: `▲ ${k.change}`, tone: "good" };
    case "down":
      return { text: `▼ ${Math.abs(k.change ?? 0)}`, tone: "bad" };
    case "same":
      return { text: "no change", tone: "neutral" };
    case "new":
      return { text: "new in results", tone: "good" };
    case "lost":
      return { text: `dropped out (was #${k.previous_rank})`, tone: "bad" };
    case "none":
      return { text: "still not ranking", tone: "neutral" };
    default:
      return { text: "first check", tone: "neutral" };
  }
}

export type SortKey = "rank" | "change" | "keyword";
export type Filter = "all" | "top_10" | "not_ranking" | "moved";

export function filterAndSort(ks: KeywordRank[], filter: Filter, sort: SortKey, country: string, query: string): KeywordRank[] {
  const q = query.trim().toLowerCase();
  const out = ks.filter(
    (k) =>
      (country === "all" || k.country === country) &&
      (!q || k.keyword.toLowerCase().includes(q)) &&
      (filter === "all" ||
        (filter === "top_10" && k.rank !== null && k.rank <= 10) ||
        (filter === "not_ranking" && k.rank === null) ||
        (filter === "moved" && ["up", "down", "new", "lost"].includes(k.movement))),
  );
  const byRank = (a: KeywordRank, b: KeywordRank) =>
    (a.rank === null ? 1 : 0) - (b.rank === null ? 1 : 0) || (a.rank ?? 0) - (b.rank ?? 0) || a.keyword.localeCompare(b.keyword);
  const score = (k: KeywordRank) =>
    k.movement === "lost" ? -1000 : k.movement === "new" ? 1000 : (k.change ?? 0);
  return [...out].sort(
    sort === "keyword"
      ? (a, b) => a.keyword.localeCompare(b.keyword) || a.country.localeCompare(b.country)
      : sort === "change"
        ? (a, b) => Math.abs(score(b)) - Math.abs(score(a)) || byRank(a, b)
        : byRank,
  );
}

/** SVG polyline points for a rank history: rank 1 at the top, "not ranking" drawn at the bottom. */
export function sparkPoints(history: Point[], depth: number, width = 80, height = 20): string {
  if (history.length < 2) return "";
  const step = width / (history.length - 1);
  return history
    .map((p, i) => {
      const r = p.rank ?? depth + 1;
      const y = ((Math.min(r, depth + 1) - 1) / depth) * height;
      return `${(i * step).toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}
