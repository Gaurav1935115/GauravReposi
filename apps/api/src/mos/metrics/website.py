"""Website analytics: deterministic arithmetic on GA4 session rows (mos_stg.stg_ga4__sessions).

Everything here is GA4-reported: sessions, users and engagement as GA4 measures them, and purchase
revenue as GA4 received it from the store's tag, in the brand's base currency. It is not Shopify revenue,
and purchases that GA4 did not see (blocked tags, consent) are missing. A comparison with the previous
period is only made when every day of it is loaded, so a new export never looks like growth.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from mos.metrics.google_ads import loaded_days
from mos.metrics.search_console import Total

__all__ = ["FUNNEL_STEPS", "Day", "Row", "Step", "breakdown", "daily", "funnel", "loaded_days", "totals"]

FUNNEL_STEPS = (
    ("sessions", "Sessions"),
    ("viewed_item", "Viewed a product"),
    ("added_to_cart", "Added to cart"),
    ("began_checkout", "Began checkout"),
    ("purchased", "Purchased"),
)


def _f(v: Any) -> float:
    return float(v or 0)


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b else None


def _total(key: str, label: str, unit: str, cur: float | None, prev: float | None) -> Total:
    if cur is None or prev is None or not prev:
        return Total(key, label, unit, cur, prev, None, None)
    rel = (cur - prev) / prev
    return Total(key, label, unit, cur, prev, rel, None if not rel else rel > 0)


def totals(row: dict[str, Any] | None, compare: bool) -> list[Total]:
    """Headline numbers for the period from the `totals` view (one row; users are distinct over the
    whole period, so they cannot be summed from daily rows). Without a row every value is unknown."""
    if row is None:
        c: dict[str, float | None] = dict.fromkeys(("s", "u", "n", "e", "t", "r", "sec"))
        p: dict[str, float | None] = dict.fromkeys(("s", "u", "e", "t", "r"))
    else:
        c = {
            "s": _f(row["sessions"]),
            "u": _f(row["users"]),
            "n": _f(row["new_users"]),
            "e": _f(row["engaged_sessions"]),
            "t": _f(row["transactions"]),
            "r": _f(row["revenue"]),
            "sec": _f(row["engagement_seconds"]),
        }
        p = (
            {
                "s": _f(row["prev_sessions"]),
                "u": _f(row["prev_users"]),
                "e": _f(row["prev_engaged_sessions"]),
                "t": _f(row["prev_transactions"]),
                "r": _f(row["prev_revenue"]),
            }
            if compare
            else dict.fromkeys(("s", "u", "e", "t", "r"))
        )
    return [
        _total("sessions", "Sessions", "count", c["s"], p["s"]),
        _total("users", "Users", "count", c["u"], p["u"]),
        Total("new_users", "New users", "count", c["n"], None, None, None),
        _total(
            "engagement_rate", "Engagement rate", "percent", _ratio(c["e"], c["s"]), _ratio(p["e"], p["s"])
        ),
        Total(
            "avg_engagement", "Avg. engagement time", "seconds", _ratio(c["sec"], c["s"]), None, None, None
        ),
        _total("transactions", "Purchases", "count", c["t"], p["t"]),
        _total(
            "conversion_rate", "Conversion rate", "percent", _ratio(c["t"], c["s"]), _ratio(p["t"], p["s"])
        ),
        _total("revenue", "Revenue (GA4)", "money", c["r"], p["r"]),
        _total(
            "revenue_per_session",
            "Revenue per session",
            "money",
            _ratio(c["r"], c["s"]),
            _ratio(p["r"], p["s"]),
        ),
    ]


@dataclass(frozen=True)
class Day:
    date: dt.date
    sessions: int | None
    users: int | None
    transactions: int | None
    revenue: float | None


def daily(rows: list[dict[str, Any]], start: dt.date, end: dt.date) -> list[Day]:
    """One entry per day of [start, end]; a day that is not loaded has no values (a gap, not zero)."""
    by = {r["date"]: r for r in rows}
    out: list[Day] = []
    d = start
    while d <= end:
        r = by.get(d)
        out.append(
            Day(d, None, None, None, None)
            if r is None
            else Day(
                d,
                int(r["sessions"] or 0),
                int(r["users"] or 0),
                int(r["transactions"] or 0),
                _f(r["revenue"]),
            )
        )
        d += dt.timedelta(days=1)
    return out


@dataclass(frozen=True)
class Row:
    """One channel, source / medium, campaign, landing page, device or country over the period."""

    key: str
    sessions: int
    share: float | None  # of all sessions in the period
    users: int
    new_users: int
    engagement_rate: float | None
    avg_engagement_seconds: float | None
    pages_per_session: float | None
    transactions: int
    conversion_rate: float | None
    revenue: float
    revenue_per_session: float | None
    prev_sessions: int | None
    sessions_change: float | None
    prev_conversion_rate: float | None


def breakdown(rows: list[dict[str, Any]], total_sessions: float | None, compare: bool) -> list[Row]:
    out = []
    for r in rows:
        s, t, rev = int(r["sessions"] or 0), int(r["transactions"] or 0), _f(r["revenue"])
        prev_s = int(r.get("prev_sessions") or 0) if compare else None
        out.append(
            Row(
                key=str(r["key"]),
                sessions=s,
                share=_ratio(s, total_sessions),
                users=int(r["users"] or 0),
                new_users=int(r["new_users"] or 0),
                engagement_rate=_ratio(_f(r["engaged_sessions"]), s),
                avg_engagement_seconds=_ratio(_f(r["engagement_seconds"]), s),
                pages_per_session=_ratio(_f(r["page_views"]), s),
                transactions=t,
                conversion_rate=_ratio(t, s),
                revenue=rev,
                revenue_per_session=_ratio(rev, s),
                prev_sessions=prev_s,
                sessions_change=(s - prev_s) / prev_s if prev_s else None,
                prev_conversion_rate=(
                    _ratio(_f(r.get("prev_transactions")), prev_s) if prev_s is not None else None
                ),
            )
        )
    out.sort(key=lambda x: (-x.sessions, -(x.prev_sessions or 0), x.key))
    return out


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    sessions: int
    of_start: float | None  # share of all sessions
    of_previous: float | None  # share of the step before (can exceed 1: steps are not nested)
    prev_sessions: int | None
    prev_of_start: float | None


def funnel(row: dict[str, Any] | None, compare: bool) -> list[Step]:
    """Sessions that reached each shopping step. GA4 steps are not strictly nested (a "Buy now" skips
    the cart), so each count is sessions with that event, not sessions that passed the step before."""
    if row is None:
        return []
    first = _f(row["sessions"])
    prev_first = _f(row["prev_sessions"]) if compare else None
    out: list[Step] = []
    before: float | None = None
    for key, label in FUNNEL_STEPS:
        n = int(row[key] or 0)
        prev = int(row[f"prev_{key}"] or 0) if compare else None
        out.append(
            Step(
                key=key,
                label=label,
                sessions=n,
                of_start=_ratio(n, first),
                of_previous=_ratio(n, before) if before is not None else None,
                prev_sessions=prev,
                prev_of_start=_ratio(prev, prev_first) if prev is not None else None,
            )
        )
        before = n
    return out
