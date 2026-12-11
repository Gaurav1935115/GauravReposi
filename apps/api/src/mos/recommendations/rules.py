"""Deterministic recommendation rules (PRD §9, acceptance criterion 5).

Each rule is a pure function from warehouse rows to candidates. Thresholds are constants here, so a
recommendation can always be traced to the exact numbers and limits that produced it. Rules never
fill gaps: a period with missing days is skipped, not estimated. Money stays in the brand's base
currency, exactly as `brand_daily` holds it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

Row = Mapping[str, Any]
Risk = Literal["low", "medium", "high"]

# ROAS drop: last 7 days vs the 7 before, both fully covered by Shopify and Google Ads data.
ROAS_DROP_THRESHOLD = Decimal("0.20")
ROAS_MIN_WEEKLY_SPEND = {"INR": Decimal(20000), "USD": Decimal(250)}
# Tracking: Ads-reported conversions vs Shopify orders over the last 7 complete days.
TRACKING_OVER_REPORT = Decimal("1.10")
TRACKING_ZERO_CONVERSION_DAYS = 2
# Low CTR: queries ranking on page one with many impressions and few clicks (last 28 days).
LOW_CTR_MIN_IMPRESSIONS = 1000
LOW_CTR_MAX_POSITION = 10.0
LOW_CTR_MAX_CTR = 0.01
LOW_CTR_TOP_N = 15


@dataclass(frozen=True)
class Candidate:
    rule_key: str
    dedupe_key: str
    title: str
    summary: str
    evidence: dict[str, Any]
    risk: Risk
    priority: int
    period_start: date
    period_end: date
    sources: list[str] = field(default_factory=list)


def _d(v: Any) -> Decimal | None:
    if v is None:
        return None
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _window(rows: Iterable[Row], start: date, end: date) -> list[Row]:
    return [r for r in rows if start <= r["date"] <= end]


def _complete(rows: list[Row], cols: Sequence[str], days: int) -> bool:
    """Every day of the window is present with a value in every column."""
    return len(rows) == days and all(r.get(c) is not None for r in rows for c in cols)


def _latest(rows: list[Row], col: str) -> str | None:
    ts = [r[col] for r in rows if r.get(col) is not None]
    if not ts:
        return None
    newest = max(ts)
    return newest.isoformat() if isinstance(newest, datetime) else str(newest)


def _money(v: Decimal, currency: str) -> str:
    symbol = {"INR": "₹", "USD": "$"}.get(currency, f"{currency} ")
    whole = int(v.quantize(Decimal(1)))
    if currency != "INR":
        return f"{symbol}{whole:,}"
    # Indian grouping (12,34,567), as the team reads rupee amounts.
    sign, digits = ("-" if whole < 0 else ""), str(abs(whole))
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return f"{sign}{symbol}{','.join([*groups, tail])}"


def roas_drop(brand: str, rows: Sequence[Row], today: date) -> list[Candidate]:
    end = today - timedelta(days=1)
    cur_start, prev_end = end - timedelta(days=6), end - timedelta(days=7)
    prev_start = prev_end - timedelta(days=6)
    cols = ("net_revenue", "ad_cost")
    cur, prev = _window(rows, cur_start, end), _window(rows, prev_start, prev_end)
    if not (_complete(cur, cols, 7) and _complete(prev, cols, 7)):
        return []
    currency = str(cur[0].get("currency") or "")
    if any(r.get("currency") != currency or r.get("ad_currency") != currency for r in cur + prev):
        return []
    rev_c = sum((_d(r["net_revenue"]) or Decimal(0) for r in cur), Decimal(0))
    spend_c = sum((_d(r["ad_cost"]) or Decimal(0) for r in cur), Decimal(0))
    rev_p = sum((_d(r["net_revenue"]) or Decimal(0) for r in prev), Decimal(0))
    spend_p = sum((_d(r["ad_cost"]) or Decimal(0) for r in prev), Decimal(0))
    min_spend = ROAS_MIN_WEEKLY_SPEND.get(currency)
    if min_spend is None or spend_c < min_spend or spend_p <= 0 or spend_c <= 0:
        return []
    roas_c, roas_p = rev_c / spend_c, rev_p / spend_p
    if roas_p <= 0:
        return []
    drop = (roas_p - roas_c) / roas_p
    if drop < ROAS_DROP_THRESHOLD:
        return []
    summary = (
        f"Blended ROAS fell {drop:.0%} week on week, from {roas_p:.2f}× to {roas_c:.2f}×. "
        f"Ad spend went from {_money(spend_p, currency)} to {_money(spend_c, currency)}; Shopify net revenue "
        f"from {_money(rev_p, currency)} to {_money(rev_c, currency)}. Review campaigns whose spend rose "
        "without matching orders, and check for tracking or pricing changes."
    )
    return [
        Candidate(
            rule_key="roas_drop",
            dedupe_key=f"roas_drop:{cur_start.isoformat()}",
            title=f"ROAS down {drop:.0%} week on week",
            summary=summary,
            evidence={
                "currency": currency,
                "current": {
                    "start": cur_start.isoformat(),
                    "end": end.isoformat(),
                    "net_revenue": str(rev_c),
                    "ad_cost": str(spend_c),
                    "roas": str(round(roas_c, 4)),
                },
                "previous": {
                    "start": prev_start.isoformat(),
                    "end": prev_end.isoformat(),
                    "net_revenue": str(rev_p),
                    "ad_cost": str(spend_p),
                    "roas": str(round(roas_p, 4)),
                },
                "drop": str(round(drop, 4)),
                "threshold": str(ROAS_DROP_THRESHOLD),
                "min_weekly_spend": str(min_spend),
                "sources": [
                    {
                        "source": "Shopify",
                        "table": "brand_daily",
                        "fetched_at": _latest(cur, "shopify_fetched_at"),
                    },
                    {
                        "source": "Google Ads",
                        "table": "brand_daily",
                        "fetched_at": _latest(cur, "ads_fetched_at"),
                    },
                ],
                "data_status": "live",
            },
            risk="medium",
            priority=10 if drop >= Decimal("0.35") else 20,
            period_start=cur_start,
            period_end=end,
        )
    ]


def tracking_discrepancy(brand: str, rows: Sequence[Row], today: date) -> list[Candidate]:
    # Google Ads data lands a day late: use the 7 days ending the day before yesterday.
    end = today - timedelta(days=2)
    start = end - timedelta(days=6)
    week = _window(rows, start, end)
    if not _complete(week, ("orders", "ad_cost", "ad_conversions"), 7):
        return []
    orders = sum(int(r["orders"]) for r in week)
    conversions = sum((_d(r["ad_conversions"]) or Decimal(0) for r in week), Decimal(0))
    zero_days = [
        r["date"].isoformat()
        for r in week
        if (_d(r["ad_cost"]) or 0) > 0 and (_d(r["ad_conversions"]) or 0) == 0 and int(r["orders"]) > 0
    ]
    sources = [
        {"source": "Shopify", "table": "brand_daily", "fetched_at": _latest(week, "shopify_fetched_at")},
        {"source": "Google Ads", "table": "brand_daily", "fetched_at": _latest(week, "ads_fetched_at")},
    ]
    base = {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "shopify_orders": orders,
        "ads_conversions": str(round(conversions, 2)),
        "sources": sources,
        "data_status": "live",
    }
    out: list[Candidate] = []
    if len(zero_days) >= TRACKING_ZERO_CONVERSION_DAYS:
        out.append(
            Candidate(
                rule_key="tracking_discrepancy",
                dedupe_key=f"tracking_zero:{start.isoformat()}",
                title=f"Google Ads recorded no conversions on {len(zero_days)} days with spend and orders",
                summary=(
                    f"On {', '.join(zero_days)} Google Ads spent money and Shopify took orders, "
                    "but Ads recorded zero conversions. Conversion tracking may be broken "
                    "(tag, consent mode or checkout change). Smart bidding learns from these "
                    "conversions, so fix tracking before changing budgets."
                ),
                evidence={
                    **base,
                    "zero_conversion_days": zero_days,
                    "min_days": TRACKING_ZERO_CONVERSION_DAYS,
                },
                risk="high",
                priority=5,
                period_start=start,
                period_end=end,
            )
        )
    if orders > 0 and conversions > Decimal(orders) * TRACKING_OVER_REPORT:
        ratio = conversions / Decimal(orders)
        out.append(
            Candidate(
                rule_key="tracking_discrepancy",
                dedupe_key=f"tracking_over:{start.isoformat()}",
                title=f"Google Ads reports {ratio:.1f}× as many conversions as Shopify has orders",
                summary=(
                    f"From {start.isoformat()} to {end.isoformat()} Google Ads counted "
                    f"{conversions:.0f} conversions against {orders} Shopify orders in total. "
                    "Ads cannot drive more orders than the store took, so conversions are being "
                    "double-counted or include non-purchase actions. Check which conversion "
                    "actions are set as primary."
                ),
                evidence={**base, "ratio": str(round(ratio, 4)), "threshold": str(TRACKING_OVER_REPORT)},
                risk="medium",
                priority=15,
                period_start=start,
                period_end=end,
            )
        )
    return out


def low_ctr_queries(brand: str, queries: Sequence[Row], today: date, *, days: int = 28) -> list[Candidate]:
    """`queries`: one row per query over the window with clicks, impressions and weighted position."""
    end = today - timedelta(days=3)  # Search Console data settles after ~2-3 days
    start = end - timedelta(days=days - 1)
    picks: list[dict[str, Any]] = []
    for q in queries:
        imp = int(q.get("impressions") or 0)
        clicks = int(q.get("clicks") or 0)
        pos = q.get("position")
        if imp < LOW_CTR_MIN_IMPRESSIONS or pos is None or float(pos) > LOW_CTR_MAX_POSITION:
            continue
        ctr = clicks / imp
        if ctr < LOW_CTR_MAX_CTR:
            picks.append(
                {
                    "query": str(q["query"]),
                    "top_page": q.get("top_page"),
                    "impressions": imp,
                    "clicks": clicks,
                    "ctr": round(ctr, 4),
                    "position": round(float(pos), 1),
                }
            )
    if not picks:
        return []
    picks.sort(key=lambda p: -int(p["impressions"]))
    top = picks[:LOW_CTR_TOP_N]
    lost = sum(int(p["impressions"]) for p in top)
    lines = "; ".join(
        f"“{p['query']}” ({p['impressions']:,} impressions, {p['ctr']:.1%} CTR)" for p in top[:5]
    )
    return [
        Candidate(
            rule_key="low_ctr_queries",
            dedupe_key=f"low_ctr:{start.isoformat()}",
            title=f"{len(picks)} search queries rank on page one but rarely get clicked",
            summary=(
                f"Between {start.isoformat()} and {end.isoformat()}, {len(picks)} queries "
                f"averaged position {LOW_CTR_MAX_POSITION:.0f} or better with at least "
                f"{LOW_CTR_MIN_IMPRESSIONS:,} impressions but a click-through rate under "
                f"{LOW_CTR_MAX_CTR:.0%}. Top ones: {lines}. Rewrite the title and meta "
                "description of the ranking page to match the searcher's intent."
            ),
            evidence={
                "start": start.isoformat(),
                "end": end.isoformat(),
                "queries": top,
                "total_matching": len(picks),
                "impressions_in_top": lost,
                "thresholds": {
                    "min_impressions": LOW_CTR_MIN_IMPRESSIONS,
                    "max_position": LOW_CTR_MAX_POSITION,
                    "max_ctr": LOW_CTR_MAX_CTR,
                },
                "sources": [{"source": "Search Console", "table": "stg_search_console__page_query_daily"}],
                "data_status": "live",
            },
            risk="low",
            priority=40,
            period_start=start,
            period_end=end,
        )
    ]


# Wasted search terms: 30 days of a search term costing money with clicks and no conversions.
WASTED_MIN_CLICKS = 10
WASTED_MIN_COST = {"INR": Decimal(3000), "USD": Decimal(40)}
WASTED_TOP_N = 20
# Products with traffic but no sales: 14 days of GA4 product views and no Shopify orders.
NO_SALES_MIN_VIEWS = 300
NO_SALES_TOP_N = 15


def wasted_search_terms(brand: str, terms: Sequence[Row], today: date, *, days: int = 30) -> list[Candidate]:
    """`terms`: one row per search term x campaign over the window, in the ad account's currency."""
    end = today - timedelta(days=2)  # Google Ads data lands a day late
    start = end - timedelta(days=days - 1)
    picks: list[dict[str, Any]] = []
    currencies: set[str] = set()
    for t in terms:
        currency = str(t.get("currency") or "")
        cost = _d(t.get("cost")) or Decimal(0)
        floor = WASTED_MIN_COST.get(currency)
        if t.get("excluded") or floor is None or cost < floor:
            continue
        if int(t.get("clicks") or 0) < WASTED_MIN_CLICKS or float(t.get("conversions") or 0) > 0:
            continue
        currencies.add(currency)
        picks.append(
            {
                "search_term": str(t["search_term"]),
                "campaign": t.get("campaign_name"),
                "clicks": int(t.get("clicks") or 0),
                "impressions": int(t.get("impressions") or 0),
                "cost": str(round(cost, 2)),
                "currency": currency,
            }
        )
    if not picks or len(currencies) != 1:
        # Mixed account currencies can't be summed honestly; leave it for a person to look at.
        return []
    currency = currencies.pop()
    picks.sort(key=lambda p: -Decimal(p["cost"]))
    total = sum((Decimal(p["cost"]) for p in picks), Decimal(0))
    top = picks[:WASTED_TOP_N]
    names = "; ".join(f"“{p['search_term']}” ({_money(Decimal(p['cost']), currency)})" for p in top[:5])
    fetched: list[Any] = [t["fetched_at"] for t in terms if t.get("fetched_at") is not None]
    newest = max(fetched) if fetched else None
    return [
        Candidate(
            rule_key="wasted_search_terms",
            dedupe_key=f"wasted_terms:{start.isoformat()}",
            title=f"{len(picks)} search terms cost {_money(total, currency)} with no conversions",
            summary=(
                f"Between {start.isoformat()} and {end.isoformat()}, {len(picks)} search terms each cost at "
                f"least {_money(WASTED_MIN_COST[currency], currency)} and got {WASTED_MIN_CLICKS}+ clicks "
                f"but no conversions, {_money(total, currency)} in total. Largest: {names}. "
                "Review them and add the irrelevant ones as negative keywords in Google Ads "
                "(nothing is changed from here)."
            ),
            evidence={
                "start": start.isoformat(),
                "end": end.isoformat(),
                "currency": currency,
                "total_cost": str(round(total, 2)),
                "terms_matching": len(picks),
                "search_terms": top,
                "thresholds": {"min_clicks": WASTED_MIN_CLICKS, "min_cost": str(WASTED_MIN_COST[currency])},
                "sources": [
                    {
                        "source": "Google Ads",
                        "table": "stg_google_ads__search_term_daily",
                        "fetched_at": newest.isoformat() if isinstance(newest, datetime) else newest,
                    }
                ],
                "data_status": "live",
            },
            risk="medium",
            priority=25,
            period_start=start,
            period_end=end,
        )
    ]


def products_without_sales(
    brand: str, products: Sequence[Row], today: date, *, days: int = 14
) -> list[Candidate]:
    """`products`: one row per product over the window with GA4 views and Shopify orders."""
    end = today - timedelta(days=2)  # GA4 daily export tables arrive a day or two late
    start = end - timedelta(days=days - 1)
    picks: list[dict[str, Any]] = [
        {
            "product_id": str(p["product_id"]),
            "product": p.get("product_name"),
            "views": int(p.get("item_views") or 0),
            "orders": 0,
        }
        for p in products
        if p.get("item_views") is not None
        and int(p["item_views"]) >= NO_SALES_MIN_VIEWS
        and int(p.get("orders") or 0) == 0
    ]
    if not picks:
        return []
    picks.sort(key=lambda p: -int(p["views"]))
    top = picks[:NO_SALES_TOP_N]
    names = "; ".join(f"{p['product']} ({int(p['views']):,} views)" for p in top[:5])
    return [
        Candidate(
            rule_key="products_without_sales",
            dedupe_key=f"no_sales:{start.isoformat()}",
            title=f"{len(picks)} products were viewed {NO_SALES_MIN_VIEWS}+ times without a single order",
            summary=(
                f"Between {start.isoformat()} and {end.isoformat()}, {len(picks)} products had at least "
                f"{NO_SALES_MIN_VIEWS} product-page views in GA4 but no Shopify orders: {names}. Check price "
                "against competitors, plan options, availability and the product page itself."
            ),
            evidence={
                "start": start.isoformat(),
                "end": end.isoformat(),
                "products": top,
                "products_matching": len(picks),
                "thresholds": {"min_views": NO_SALES_MIN_VIEWS},
                "sources": [
                    {"source": "GA4", "table": "product_daily (view_item)"},
                    {"source": "Shopify", "table": "product_daily (orders)"},
                ],
                "data_status": "live",
            },
            risk="low",
            priority=35,
            period_start=start,
            period_end=end,
        )
    ]
