"""Google Ads performance: deterministic arithmetic on warehouse rows from the Ads BigQuery transfer.

Money is in the account currency. Conversion value is what Google Ads attributes to its own clicks
(its conversion actions and attribution model), not Shopify revenue; ROAS here is Ads-reported ROAS.
A comparison is only made when both periods are fully loaded, so a new transfer never looks like growth.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from mos.metrics.search_console import Total

# Lower is better for these; for every other metric higher is better.
LOWER_IS_BETTER = {"cost", "cpc", "cpa"}


def _f(v: Any) -> float:
    return float(v or 0)


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b else None


def _total(key: str, label: str, unit: str, cur: float | None, prev: float | None) -> Total:
    if cur is None or prev is None or not prev:
        return Total(key, label, unit, cur, prev, None, None)
    rel = (cur - prev) / prev
    if not rel:
        return Total(key, label, unit, cur, prev, rel, None)
    # Spend going up is neither good nor bad on its own.
    better = None if key == "cost" else (rel < 0) == (key in LOWER_IS_BETTER)
    return Total(key, label, unit, cur, prev, rel, better)


def loaded_days(rows: list[dict[str, Any]], start: dt.date, end: dt.date) -> int:
    return len({r["date"] for r in rows if start <= r["date"] <= end})


def totals(
    rows: list[dict[str, Any]], start: dt.date, end: dt.date, prev_start: dt.date, prev_end: dt.date
) -> list[Total]:
    """Spend, clicks, CPC, conversions, CPA, conversion value and ROAS against the previous period.
    A period with no days loaded is unknown; the previous period is only compared when every day of it
    is loaded."""
    full_prev = loaded_days(rows, prev_start, prev_end) == (prev_end - prev_start).days + 1

    def block(a: dt.date, b: dt.date) -> dict[str, float | None]:
        w = [r for r in rows if a <= r["date"] <= b]
        if not w:
            return dict.fromkeys(("cost", "clicks", "impressions", "conv", "value"))
        return {
            "cost": sum(_f(r["cost"]) for r in w),
            "clicks": sum(_f(r["clicks"]) for r in w),
            "impressions": sum(_f(r["impressions"]) for r in w),
            "conv": sum(_f(r["conversions"]) for r in w),
            "value": sum(_f(r["conversions_value"]) for r in w),
        }

    c = block(start, end)
    p = block(prev_start, prev_end) if full_prev else dict.fromkeys(c)
    return [
        _total("cost", "Spend", "money", c["cost"], p["cost"]),
        _total("clicks", "Clicks", "count", c["clicks"], p["clicks"]),
        _total(
            "ctr",
            "Click-through rate",
            "percent",
            _ratio(c["clicks"], c["impressions"]),
            _ratio(p["clicks"], p["impressions"]),
        ),
        _total(
            "cpc", "Cost per click", "money", _ratio(c["cost"], c["clicks"]), _ratio(p["cost"], p["clicks"])
        ),
        _total("conversions", "Conversions", "count", c["conv"], p["conv"]),
        _total(
            "cpa", "Cost per conversion", "money", _ratio(c["cost"], c["conv"]), _ratio(p["cost"], p["conv"])
        ),
        _total("value", "Conversion value", "money", c["value"], p["value"]),
        _total(
            "roas",
            "ROAS (Ads-reported)",
            "ratio",
            _ratio(c["value"], c["cost"]),
            _ratio(p["value"], p["cost"]),
        ),
    ]


@dataclass(frozen=True)
class Day:
    date: dt.date
    cost: float | None
    conversions: float | None
    conversions_value: float | None


def daily(rows: list[dict[str, Any]], start: dt.date, end: dt.date) -> list[Day]:
    by = {r["date"]: r for r in rows}
    out: list[Day] = []
    d = start
    while d <= end:
        r = by.get(d)
        out.append(
            Day(d, None, None, None)
            if r is None
            else Day(d, _f(r["cost"]), _f(r["conversions"]), _f(r["conversions_value"]))
        )
        d += dt.timedelta(days=1)
    return out


@dataclass(frozen=True)
class Campaign:
    campaign_id: str
    name: str | None
    channel: str | None
    status: str | None
    cost: float
    clicks: int
    impressions: int
    conversions: float
    conversions_value: float
    cpa: float | None
    roas: float | None
    prev_cost: float
    prev_roas: float | None


def campaigns(rows: list[dict[str, Any]], compare: bool) -> list[Campaign]:
    out = []
    for r in rows:
        cost, conv, value = _f(r["cost"]), _f(r["conversions"]), _f(r["conversions_value"])
        prev_cost = _f(r.get("prev_cost"))
        out.append(
            Campaign(
                campaign_id=str(r["campaign_id"]),
                name=r.get("name"),
                channel=r.get("channel"),
                status=r.get("status"),
                cost=cost,
                clicks=int(r.get("clicks") or 0),
                impressions=int(r.get("impressions") or 0),
                conversions=conv,
                conversions_value=value,
                cpa=cost / conv if conv else None,
                roas=value / cost if cost else None,
                prev_cost=prev_cost,
                prev_roas=_ratio(_f(r.get("prev_conversions_value")), prev_cost) if compare else None,
            )
        )
    out.sort(key=lambda c: (-c.cost, -c.impressions, c.campaign_id))
    return out


@dataclass(frozen=True)
class Term:
    search_term: str
    campaign: str | None
    status: str | None
    cost: float
    clicks: int
    conversions: float
    cpa: float | None
    wasted: bool  # spend with no conversions in the period and not already a negative


def terms(rows: list[dict[str, Any]], n: int) -> list[Term]:
    out = []
    for r in rows:
        cost, conv = _f(r["cost"]), _f(r["conversions"])
        status = r.get("status")
        out.append(
            Term(
                search_term=str(r["search_term"]),
                campaign=r.get("campaign"),
                status=status,
                cost=cost,
                clicks=int(r.get("clicks") or 0),
                conversions=conv,
                cpa=cost / conv if conv else None,
                wasted=cost > 0 and conv == 0 and status not in ("EXCLUDED", "ADDED_EXCLUDED"),
            )
        )
    out.sort(key=lambda t: (-t.cost, t.search_term))
    return out[:n]


def wasted_spend(ts: list[Term]) -> float:
    return sum(t.cost for t in ts if t.wasted)


@dataclass(frozen=True)
class Entity:
    """An ad group or keyword over the period, with the previous period's spend and ROAS."""

    id: str
    name: str | None
    campaign: str | None
    ad_group: str | None
    match_type: str | None
    status: str | None
    quality_score: int | None
    cost: float
    clicks: int
    impressions: int
    ctr: float | None
    cpc: float | None
    conversions: float
    conversions_value: float
    cpa: float | None
    roas: float | None
    prev_cost: float
    prev_roas: float | None


def entities(rows: list[dict[str, Any]], id_key: str, name_key: str, compare: bool) -> list[Entity]:
    out = []
    for r in rows:
        cost, conv, value = _f(r["cost"]), _f(r["conversions"]), _f(r["conversions_value"])
        clicks, impressions = int(r.get("clicks") or 0), int(r.get("impressions") or 0)
        prev_cost = _f(r.get("prev_cost"))
        qs = r.get("quality_score")
        out.append(
            Entity(
                id=str(r[id_key]),
                name=r.get(name_key),
                campaign=r.get("campaign"),
                ad_group=r.get("ad_group"),
                match_type=r.get("match_type"),
                status=r.get("status"),
                quality_score=int(qs) if qs is not None else None,
                cost=cost,
                clicks=clicks,
                impressions=impressions,
                ctr=clicks / impressions if impressions else None,
                cpc=cost / clicks if clicks else None,
                conversions=conv,
                conversions_value=value,
                cpa=cost / conv if conv else None,
                roas=value / cost if cost else None,
                prev_cost=prev_cost,
                prev_roas=_ratio(_f(r.get("prev_conversions_value")), prev_cost) if compare else None,
            )
        )
    out.sort(key=lambda e: (-e.cost, -e.impressions, e.id))
    return out
