"""Order reconciliation: Shopify orders vs GA4 purchases vs Google Ads conversions.

Shopify is the record of what was sold. GA4 purchases are matched to Shopify orders by order id (the
Shopify GA4 integration sends it as transaction_id), so "tracked" means GA4 recorded that exact order.
Google Ads conversions are what Ads attributes to its own clicks under its own model and conversion
actions; they cannot be matched to orders, so they are compared in total and against GA4's paid
channels, never treated as orders. Nothing here is estimated: missing days are gaps, not zeros.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from mos.metrics.search_console import Total

__all__ = [
    "PAID_GA4_CHANNELS",
    "Day",
    "Ga4Channel",
    "SalesChannel",
    "ga4_channels",
    "sales_channel_label",
    "sales_channels",
    "series",
    "totals",
]

# GA4 default channel groups that Google Ads traffic lands in (Cross-network = Performance Max).
PAID_GA4_CHANNELS = frozenset({"Paid Search", "Cross-network", "Paid Shopping", "Paid Video", "Display"})

_SALES_CHANNELS = {
    "web": "Online store",
    "pos": "Point of sale",
    "shopify_draft_order": "Draft orders",
    "ResellerAPIs": "Reseller API",
    "iphone": "Shop app (iPhone)",
    "android": "Shop app (Android)",
    "(not in Shopify)": "Not in Shopify (GA4 only)",
    # Each brand's own mobile app (Gaurav, 12 Dec 2026): 1529… = ETravelSim, 2152… = Matrix.
    "152930385921": "Mobile app",
    "215236706305": "Mobile app",
}


def sales_channel_label(source_name: str) -> str:
    """Shopify `source_name`: a few fixed names, otherwise the numeric id of the app that created it."""
    if source_name in _SALES_CHANNELS:
        return _SALES_CHANNELS[source_name]
    return f"App {source_name}" if source_name.isdigit() else source_name


def _f(v: Any) -> float:
    return float(v or 0)


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b else None


def _in(rows: list[dict[str, Any]], a: dt.date, b: dt.date) -> list[dict[str, Any]]:
    return [r for r in rows if a <= r["date"] <= b]


def _total(
    key: str, label: str, unit: str, cur: float | None, prev: float | None, higher_better: bool | None
) -> Total:
    if cur is None or prev is None or not prev:
        return Total(key, label, unit, cur, prev, None, None)
    rel = (cur - prev) / prev
    better = None if higher_better is None or not rel else (rel > 0) == higher_better
    return Total(key, label, unit, cur, prev, rel, better)


def totals(
    daily: list[dict[str, Any]],
    ads: list[dict[str, Any]],
    ga4_paid: tuple[float, float | None],
    start: dt.date,
    end: dt.date,
    prev_start: dt.date,
    prev_end: dt.date,
    compare: bool,
) -> list[Total]:
    """Headline numbers. `ga4_paid` is (GA4 purchases from paid Google channels now, previously)."""

    def block(a: dt.date, b: dt.date) -> dict[str, float | None]:
        w, ad = _in(daily, a, b), _in(ads, a, b)
        full = len({r["date"] for r in ad}) == (b - a).days + 1
        if not w:
            return dict.fromkeys(("so", "sr", "mo", "gp", "gr", "go", "ac", "av"))
        return {
            "so": sum(_f(r["shopify_orders"]) for r in w),
            "sr": sum(_f(r["shopify_revenue"]) for r in w),
            "mo": sum(_f(r["matched_orders"]) for r in w),
            "gp": sum(_f(r["ga4_purchases"]) for r in w),
            "gr": sum(_f(r["ga4_revenue"]) for r in w),
            "go": sum(_f(r["ga4_only"]) for r in w),
            # Ads totals only when every day of the period is loaded (a new transfer has a few days):
            # a partial sum next to a full GA4 period would look like a tracking gap.
            "ac": sum(_f(r["ad_conversions"]) for r in ad) if full else None,
            "av": sum(_f(r["ad_conversions_value"]) for r in ad) if full else None,
        }

    c = block(start, end)
    p = block(prev_start, prev_end) if compare else dict.fromkeys(c)
    missed = None if c["so"] is None or c["mo"] is None else c["so"] - c["mo"]
    paid_now, paid_prev = ga4_paid
    return [
        _total("shopify_orders", "Shopify orders", "count", c["so"], p["so"], True),
        _total("shopify_revenue", "Shopify revenue", "money", c["sr"], p["sr"], True),
        _total("ga4_purchases", "GA4 purchases", "count", c["gp"], p["gp"], True),
        _total("ga4_revenue", "GA4 revenue", "money", c["gr"], p["gr"], True),
        _total(
            "tracked_rate",
            "Orders tracked in GA4",
            "percent",
            _ratio(c["mo"], c["so"]),
            _ratio(p["mo"], p["so"]),
            True,
        ),
        Total("missed", "Orders GA4 missed", "count", missed, None, None, None),
        Total("ga4_only", "GA4 purchases not in Shopify", "count", c["go"], None, None, None),
        _total("ad_conversions", "Google Ads conversions", "count", c["ac"], p["ac"], True),
        _total("ad_value", "Google Ads conversion value", "money", c["av"], p["av"], True),
        _total(
            "ads_vs_ga4_paid",
            "Ads conversions per GA4 paid purchase",
            "ratio",
            _ratio(c["ac"], paid_now) if c["ac"] is not None else None,
            _ratio(p["ac"], paid_prev) if p["ac"] is not None and paid_prev is not None else None,
            None,
        ),
    ]


@dataclass(frozen=True)
class Day:
    date: dt.date
    shopify_orders: int | None
    ga4_purchases: int | None
    matched_orders: int | None
    ad_conversions: float | None
    shopify_revenue: float | None
    ga4_revenue: float | None
    ad_conversions_value: float | None


def series(daily: list[dict[str, Any]], ads: list[dict[str, Any]], start: dt.date, end: dt.date) -> list[Day]:
    by, ad = {r["date"]: r for r in daily}, {r["date"]: r for r in ads}
    out: list[Day] = []
    d = start
    while d <= end:
        r, a = by.get(d), ad.get(d)
        out.append(
            Day(
                date=d,
                shopify_orders=int(r["shopify_orders"] or 0) if r else None,
                ga4_purchases=int(r["ga4_purchases"] or 0) if r else None,
                matched_orders=int(r["matched_orders"] or 0) if r else None,
                ad_conversions=_f(a["ad_conversions"]) if a else None,
                shopify_revenue=_f(r["shopify_revenue"]) if r else None,
                ga4_revenue=_f(r["ga4_revenue"]) if r else None,
                ad_conversions_value=(
                    _f(a["ad_conversions_value"]) if a and a.get("ad_conversions_value") is not None else None
                ),
            )
        )
        d += dt.timedelta(days=1)
    return out


@dataclass(frozen=True)
class SalesChannel:
    key: str
    label: str
    orders: int
    revenue: float
    share: float | None
    matched: int
    tracked_rate: float | None
    missed: int
    ga4_only: int
    prev_orders: int | None
    prev_tracked_rate: float | None


def sales_channels(rows: list[dict[str, Any]], compare: bool) -> list[SalesChannel]:
    all_orders = sum(_f(r["orders"]) for r in rows)
    out = []
    for r in rows:
        n, m = int(r["orders"] or 0), int(r["matched"] or 0)
        po, pm = int(r.get("prev_orders") or 0), int(r.get("prev_matched") or 0)
        if n == 0 and not int(r.get("ga4_only") or 0) and not po:
            continue
        out.append(
            SalesChannel(
                key=str(r["key"]),
                label=sales_channel_label(str(r["key"])),
                orders=n,
                revenue=_f(r["revenue"]),
                share=_ratio(n, all_orders),
                matched=m,
                tracked_rate=_ratio(m, n),
                missed=n - m,
                ga4_only=int(r.get("ga4_only") or 0),
                prev_orders=po if compare else None,
                prev_tracked_rate=_ratio(pm, po) if compare else None,
            )
        )
    out.sort(key=lambda c: (-c.orders, -c.ga4_only, c.key))
    return out


@dataclass(frozen=True)
class Ga4Channel:
    key: str
    paid: bool
    purchases: int
    matched: int
    shopify_revenue: float
    ga4_revenue: float
    prev_purchases: int | None


def ga4_channels(rows: list[dict[str, Any]], compare: bool) -> list[Ga4Channel]:
    out = [
        Ga4Channel(
            key=str(r["key"]),
            paid=str(r["key"]) in PAID_GA4_CHANNELS,
            purchases=int(r["purchases"] or 0),
            matched=int(r["matched"] or 0),
            shopify_revenue=_f(r["shopify_revenue"]),
            ga4_revenue=_f(r["ga4_revenue"]),
            prev_purchases=int(r.get("prev_purchases") or 0) if compare else None,
        )
        for r in rows
    ]
    out.sort(key=lambda c: (-c.purchases, c.key))
    return out
