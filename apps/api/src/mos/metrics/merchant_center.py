"""Merchant Center feed health and Shopping performance: deterministic arithmetic on warehouse rows.

Product status comes from Google's per-destination country lists (see stg_merchant_center__products).
Shopping clicks and impressions come from the ProductPerformance export (free listings and ads).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from mos.metrics.search_console import Total, _total

STATUSES = ("approved", "limited", "disapproved", "pending", "not_listed")


@dataclass(frozen=True)
class FeedSummary:
    products: int
    offers: int
    in_stock: int
    by_status: dict[str, int]
    approval_rate: float | None  # approved / products in a destination; None if none are listed
    snapshot_date: dt.date | None
    fetched_at: dt.datetime | None


def feed_summary(rows: list[dict[str, Any]]) -> FeedSummary:
    by = {s: 0 for s in STATUSES}
    for r in rows:
        by[str(r["status"])] = by.get(str(r["status"]), 0) + int(r["products"] or 0)
    products = sum(by.values())
    listed = products - by["not_listed"]
    return FeedSummary(
        products=products,
        # Distinct offer ids (one Shopify variant can be several products: one per language / feed label).
        offers=max((int(r.get("all_offers") or 0) for r in rows), default=0),
        in_stock=sum(int(r["in_stock"] or 0) for r in rows),
        by_status=by,
        approval_rate=by["approved"] / listed if listed else None,
        snapshot_date=max((r["snapshot_date"] for r in rows if r.get("snapshot_date")), default=None),
        fetched_at=max((r["fetched_at"] for r in rows if r.get("fetched_at")), default=None),
    )


@dataclass(frozen=True)
class Issue:
    code: str
    servability: str
    description: str | None
    attribute: str | None
    documentation: str | None
    resolution: str | None
    products: int
    offers: int


def issues(rows: list[dict[str, Any]]) -> list[Issue]:
    """Issues that stop products showing first, then by products affected."""
    out = [
        Issue(
            code=str(r["code"]),
            servability=str(r.get("servability") or "unaffected"),
            description=r.get("description"),
            attribute=r.get("attribute"),
            documentation=r.get("documentation"),
            resolution=r.get("resolution"),
            products=int(r.get("products") or 0),
            offers=int(r.get("offers") or 0),
        )
        for r in rows
    ]
    out.sort(key=lambda i: (i.servability != "disapproved", -i.products, i.code))
    return out


def shopping_totals(
    rows: list[dict[str, Any]], start: dt.date, end: dt.date, prev_start: dt.date, prev_end: dt.date
) -> list[Total]:
    """Clicks, impressions and CTR against the previous period. A period with no days loaded is unknown."""

    def block(a: dt.date, b: dt.date) -> tuple[float | None, float | None, float | None]:
        w = [r for r in rows if a <= r["date"] <= b]
        if not w:
            return None, None, None
        clicks = float(sum(int(r["clicks"] or 0) for r in w))
        impressions = float(sum(int(r["impressions"] or 0) for r in w))
        return clicks, impressions, clicks / impressions if impressions else None

    c, p = block(start, end), block(prev_start, prev_end)
    return [
        _total("clicks", "Shopping clicks", "count", c[0], p[0]),
        _total("impressions", "Shopping impressions", "count", c[1], p[1]),
        _total("ctr", "Click-through rate", "percent", c[2], p[2]),
    ]


@dataclass(frozen=True)
class Day:
    date: dt.date
    clicks: int | None
    impressions: int | None


def daily(rows: list[dict[str, Any]], start: dt.date, end: dt.date) -> list[Day]:
    by = {r["date"]: r for r in rows}
    out: list[Day] = []
    d = start
    while d <= end:
        r = by.get(d)
        out.append(
            Day(
                d,
                None if r is None else int(r["clicks"] or 0),
                None if r is None else int(r["impressions"] or 0),
            )
        )
        d += dt.timedelta(days=1)
    return out


@dataclass(frozen=True)
class Offer:
    offer_id: str
    title: str | None
    clicks: int
    impressions: int
    ctr: float | None
    prev_clicks: int
    prev_impressions: int
    click_change: int


def offers(rows: list[dict[str, Any]], n: int) -> list[Offer]:
    out = []
    for r in rows:
        clicks, impressions = int(r.get("clicks") or 0), int(r.get("impressions") or 0)
        prev = int(r.get("prev_clicks") or 0)
        out.append(
            Offer(
                offer_id=str(r["offer_id"]),
                title=r.get("title"),
                clicks=clicks,
                impressions=impressions,
                ctr=clicks / impressions if impressions else None,
                prev_clicks=prev,
                prev_impressions=int(r.get("prev_impressions") or 0),
                click_change=clicks - prev,
            )
        )
    out.sort(key=lambda o: (-o.clicks, -o.impressions, o.offer_id))
    return out[:n]
