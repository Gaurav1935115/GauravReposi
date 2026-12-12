import { describe, expect, it } from "vitest";
import { changes, parseWords, pct, whole, whoRanks, type Snapshot } from "./competitors";

const snap = (o: Partial<Snapshot>): Snapshot => ({
  name: "X", domain: "x.com", is_brand: false, keywords: 100, etv: 100, top3: 1, top10: 50, pos_11_20: 0, traffic_value: 0,
  is_new: 0, is_lost: 0, error: null, prev_keywords: 100, prev_etv: 100, prev_top10: 50, ...o,
});

describe("competitors helpers", () => {
  it("formats numbers and percentages", () => {
    expect(whole(1374.4)).toBe("1,374");
    expect(whole(null)).toBe("–");
    expect(pct(110, 100)).toEqual({ text: "+10%", tone: "good" });
    expect(pct(90, 100)?.tone).toBe("bad");
    expect(pct(5, 0)).toBeNull();
  });

  it("lists changes since the previous check, biggest first", () => {
    const d = {
      previous_checked_at: "2026-12-05T00:00:00Z", gap_new: 3, behind_new: 0,
      snapshots: [
        snap({ name: "Us", is_brand: true, etv: 120, prev_etv: 100 }),
        snap({ name: "Airalo", etv: 103, prev_etv: 100, top10: 80, prev_top10: 50 }),
        snap({ name: "Gone", error: "x", etv: 1, prev_etv: 100 }),
      ],
    };
    const c = changes(d);
    expect(c.map((x) => x.name)).toEqual(["Airalo", "Us (you)", "Keyword gap"]);
    expect(c[0].text).toBe("gained 30 page-one keywords (now 80)");
    expect(c[0].tone).toBe("bad"); // a competitor gaining is bad for you
    expect(c[1]).toMatchObject({ text: "estimated visits up 20% to 120 a month", tone: "good" });
    expect(changes({ ...d, previous_checked_at: null })).toEqual([]);
  });

  it("parses topic words and shows who ranks", () => {
    expect(parseWords(" eSIM, sim  card\nesim,,")).toEqual(["esim", "sim card"]);
    expect(whoRanks({ competitors: [{ name: "A", position: 2, url: null }, { name: "B", position: null, url: null }] } as never)).toBe("A #2, B #?");
  });
});
