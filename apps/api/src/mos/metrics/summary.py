"""Executive KPIs from `mos_marts.brand_daily` rows. Pure functions: sums and ratios only.

Rules (CLAUDE.md): a KPI with no source rows is `unavailable` (None), never 0; ratios are computed
from summed numerators and denominators over the days where both exist; every KPI reports how many
days of the period it covers, so a partly loaded period is visible rather than silently low.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from mos.metrics.periods import Range

DataStatus = Literal["live", "cached", "unavailable"]
# A source whose newest load is older than this is shown as cached rather than live.
FRESH_FOR = timedelta(hours=36)

Row = Mapping[str, Any]
Unit = Literal["currency", "count", "ratio", "percent", "position"]


@dataclass(frozen=True)
class Kpi:
    key: str
    label: str
    unit: Unit
    value: Decimal | None
    previous: Decimal | None
    days_covered: int
    days_in_period: int
    previous_days_covered: int
    source: str
    fetched_at: datetime | None
    status: DataStatus
    # Search position: a smaller number is better, so the UI colours a fall as good.
    higher_is_better: bool = True

    @property
    def change(self) -> Decimal | None:
        # Like-for-like only: a previous period with fewer days of data (e.g. before history was imported)
        # would show a meaningless jump, so no change is reported until both periods are equally covered.
        if self.value is None or self.previous is None or self.previous == 0:
            return None
        if self.previous_days_covered < self.days_covered:
            return None
        return (self.value - self.previous) / abs(self.previous)


def _d(v: Any) -> Decimal | None:
    if v is None:
        return None
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _in(rows: Iterable[Row], r: Range) -> list[Row]:
    return [x for x in rows if r.start <= x["date"] <= r.end]


def _sum(rows: list[Row], col: str) -> tuple[Decimal | None, int]:
    vals = [v for v in (_d(x.get(col)) for x in rows) if v is not None]
    return (sum(vals, Decimal(0)) if vals else None), len(vals)


def _ratio(rows: list[Row], num: str, den: str) -> tuple[Decimal | None, int]:
    pairs = [(_d(x.get(num)), _d(x.get(den))) for x in rows]
    both = [(n, d) for n, d in pairs if n is not None and d is not None]
    total_d = sum((d for _, d in both), Decimal(0))
    if not both or total_d == 0:
        return None, len(both)
    return sum((n for n, _ in both), Decimal(0)) / total_d, len(both)


def _status(fetched: datetime | None, value: Decimal | None, now: datetime) -> DataStatus:
    if value is None or fetched is None:
        return "unavailable"
    return "live" if now - fetched <= FRESH_FOR else "cached"


def _latest(rows: list[Row], col: str) -> datetime | None:
    ts = [x[col] for x in rows if x.get(col) is not None]
    return max(ts) if ts else None


Measure = Callable[[list[Row]], tuple[Decimal | None, int]]


def _spec() -> list[tuple[str, str, Unit, Measure, str, str]]:
    shop, ads, ga4, gsc = "shopify_fetched_at", "ads_fetched_at", "ga4_fetched_at", "search_fetched_at"
    return [
        ("net_revenue", "Net revenue", "currency", lambda r: _sum(r, "net_revenue"), "Shopify", shop),
        ("orders", "Orders", "count", lambda r: _sum(r, "orders"), "Shopify", shop),
        (
            "aov",
            "Average order value",
            "currency",
            lambda r: _ratio(r, "net_revenue", "orders"),
            "Shopify",
            shop,
        ),
        ("first_orders", "New-customer orders", "count", lambda r: _sum(r, "first_orders"), "Shopify", shop),
        ("ad_cost", "Google Ads spend", "currency", lambda r: _sum(r, "ad_cost"), "Google Ads", ads),
        (
            "roas",
            "ROAS (Shopify revenue / Ads spend)",
            "ratio",
            lambda r: _ratio(r, "net_revenue", "ad_cost"),
            "Shopify + Google Ads",
            ads,
        ),
        ("sessions", "Sessions", "count", lambda r: _sum(r, "sessions"), "GA4", ga4),
        (
            "conversion_rate",
            "Conversion rate (orders / sessions)",
            "percent",
            lambda r: _ratio(r, "orders", "sessions"),
            "Shopify + GA4",
            ga4,
        ),
        (
            "search_clicks",
            "Google Search clicks",
            "count",
            lambda r: _sum(r, "search_clicks"),
            "Search Console",
            gsc,
        ),
        (
            "search_impressions",
            "Google Search impressions",
            "count",
            lambda r: _sum(r, "search_impressions"),
            "Search Console",
            gsc,
        ),
        (
            "search_ctr",
            "Search click-through rate",
            "percent",
            lambda r: _ratio(r, "search_clicks", "search_impressions"),
            "Search Console",
            gsc,
        ),
        (
            "search_position",
            "Average search position",
            "position",
            lambda r: _ratio(r, "search_position_weighted", "search_impressions"),
            "Search Console",
            gsc,
        ),
    ]


def summarise(rows: Sequence[Row], current: Range, previous: Range, now: datetime) -> list[Kpi]:
    """KPIs for one brand. `rows` are that brand's brand_daily rows covering both ranges."""
    cur, prev = _in(rows, current), _in(rows, previous)
    out: list[Kpi] = []
    for key, label, unit, measure, source, fetched_col in _spec():
        value, covered = measure(cur)
        prev_value, prev_covered = measure(prev)
        fetched = _latest(cur, fetched_col)
        out.append(
            Kpi(
                key,
                label,
                unit,
                value,
                prev_value,
                covered,
                current.days,
                prev_covered,
                source,
                fetched,
                _status(fetched, value, now),
                higher_is_better=key != "search_position",
            )
        )
    return out


def daily(rows: Sequence[Row], current: Range) -> list[dict[str, Any]]:
    """Per-day series for the trend table; missing values stay None."""
    by_day = {x["date"]: x for x in _in(rows, current)}
    out = []
    d: date = current.start
    while d <= current.end:
        x = by_day.get(d, {})
        out.append(
            {
                "date": d,
                "orders": x.get("orders"),
                "net_revenue": _d(x.get("net_revenue")),
                "ad_cost": _d(x.get("ad_cost")),
                "sessions": x.get("sessions"),
                "revenue_complete": x.get("revenue_complete"),
            }
        )
        d += timedelta(days=1)
    return out
