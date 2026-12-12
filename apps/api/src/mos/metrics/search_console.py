"""Search Console performance for the SEO page: period totals, daily trend, queries, pages, countries.

Everything here is deterministic arithmetic on warehouse rows; nothing is estimated. Property totals and
the daily trend come from `brand_daily` (all of Google's web-search data for the property). Query and page
tables come from Google's top query x page rows, which exclude anonymised queries, so they add up to less.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

# Positions 4-20: on page one below the top three, or near the top of page two. A query here with many
# impressions is where a better page most often turns impressions into clicks.
OPPORTUNITY_POSITIONS = (4.0, 20.0)


def complete_through(rows: list[dict[str, Any]]) -> dt.date | None:
    """Newest day whose Search Console data was fetched after that day ended in Pacific time (Search
    Console's clock; 08:00 UTC the next day covers both PST and PDT). A day fetched while still running
    is partial and would make the period look like a drop, so it is left out of the window."""
    complete = [
        r["date"]
        for r in rows
        if r.get("search_impressions") is not None
        and r.get("search_fetched_at") is not None
        and r["search_fetched_at"]
        >= dt.datetime.combine(r["date"] + dt.timedelta(days=1), dt.time(8), dt.UTC)
    ]
    return max(complete, default=None)


def _ratio(n: float | None, d: float | None) -> float | None:
    return n / d if n is not None and d else None


def _sum(rows: list[dict[str, Any]], key: str) -> float | None:
    vals = [r[key] for r in rows if r.get(key) is not None]
    return float(sum(vals)) if vals else None


@dataclass(frozen=True)
class Total:
    key: str
    label: str
    unit: str  # count | percent | position
    current: float | None
    previous: float | None
    change: float | None  # relative change for counts and rates; positions moved (+ = better) for position
    better: bool | None


def _total(key: str, label: str, unit: str, cur: float | None, prev: float | None) -> Total:
    if cur is None or prev is None:
        return Total(key, label, unit, cur, prev, None, None)
    if unit == "position":
        change = prev - cur  # lower position is better
        return Total(key, label, unit, cur, prev, change, change > 0 if change else None)
    rel = (cur - prev) / prev if prev else None
    return Total(key, label, unit, cur, prev, rel, (rel > 0 if rel else None))


def _window(rows: list[dict[str, Any]], start: dt.date, end: dt.date) -> list[dict[str, Any]]:
    return [r for r in rows if start <= r["date"] <= end and r.get("search_impressions") is not None]


def totals(
    rows: list[dict[str, Any]], start: dt.date, end: dt.date, prev_start: dt.date, prev_end: dt.date
) -> list[Total]:
    """Clicks, impressions, CTR and impression-weighted average position, against the previous period.
    A period with no Search Console rows is unknown (None), never zero."""
    cur, prev = _window(rows, start, end), _window(rows, prev_start, prev_end)

    def block(w: list[dict[str, Any]]) -> tuple[float | None, float | None, float | None, float | None]:
        clicks, impressions = _sum(w, "search_clicks"), _sum(w, "search_impressions")
        return (
            clicks,
            impressions,
            _ratio(clicks, impressions),
            _ratio(_sum(w, "search_position_weighted"), impressions),
        )

    c, p = block(cur), block(prev)
    return [
        _total("clicks", "Clicks", "count", c[0], p[0]),
        _total("impressions", "Impressions", "count", c[1], p[1]),
        _total("ctr", "Click-through rate", "percent", c[2], p[2]),
        _total("position", "Average position", "position", c[3], p[3]),
    ]


@dataclass(frozen=True)
class Day:
    date: dt.date
    clicks: int | None
    impressions: int | None
    ctr: float | None
    position: float | None


def daily(rows: list[dict[str, Any]], start: dt.date, end: dt.date) -> list[Day]:
    """One point per day in the window; a day without Search Console data has None values."""
    by = {r["date"]: r for r in rows if start <= r["date"] <= end}
    out: list[Day] = []
    d = start
    while d <= end:
        r = by.get(d) or {}
        clicks, impressions = r.get("search_clicks"), r.get("search_impressions")
        out.append(
            Day(
                d,
                clicks,
                impressions,
                _ratio(clicks, impressions),
                _ratio(r.get("search_position_weighted"), impressions),
            )
        )
        d += dt.timedelta(days=1)
    return out


@dataclass(frozen=True)
class Stat:
    key: str
    clicks: int
    impressions: int
    ctr: float | None
    position: float | None
    prev_clicks: int
    prev_impressions: int
    prev_position: float | None
    click_change: int
    position_change: float | None  # + = moved up
    top_page: str | None = None
    queries: int | None = None


def stats(rows: list[dict[str, Any]]) -> list[Stat]:
    """Breakdown rows from the warehouse, most clicks first (then impressions, then key)."""
    out: list[Stat] = []
    for r in rows:
        clicks, impressions = int(r.get("clicks") or 0), int(r.get("impressions") or 0)
        prev_clicks = int(r.get("prev_clicks") or 0)
        pos, prev_pos = r.get("position"), r.get("prev_position")
        out.append(
            Stat(
                key=str(r["key"]),
                clicks=clicks,
                impressions=impressions,
                ctr=_ratio(clicks, impressions),
                position=None if pos is None else round(float(pos), 1),
                prev_clicks=prev_clicks,
                prev_impressions=int(r.get("prev_impressions") or 0),
                prev_position=None if prev_pos is None else round(float(prev_pos), 1),
                click_change=clicks - prev_clicks,
                position_change=None
                if pos is None or prev_pos is None
                else round(float(prev_pos) - float(pos), 1),
                top_page=r.get("top_page"),
                queries=None if r.get("queries") is None else int(r["queries"]),
            )
        )
    out.sort(key=lambda s: (-s.clicks, -s.impressions, s.key))
    return out


def top(items: list[Stat], n: int) -> list[Stat]:
    return items[:n]


def opportunities(items: list[Stat], min_impressions: int, n: int) -> list[Stat]:
    """Queries at average positions 4-20 with at least `min_impressions`, most impressions first."""
    lo, hi = OPPORTUNITY_POSITIONS
    hits = [
        s
        for s in items
        if s.position is not None and lo <= s.position <= hi and s.impressions >= min_impressions
    ]
    hits.sort(key=lambda s: (-s.impressions, s.key))
    return hits[:n]


def min_impressions(days: int) -> int:
    """Opportunity threshold: about 10 impressions a day over the window, at least 100."""
    return max(100, 10 * days)
