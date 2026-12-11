from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from mos.metrics.periods import Range, period_range
from mos.metrics.summary import daily, summarise

NOW = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)


def test_rolling_periods_end_yesterday_and_compare_with_the_window_before() -> None:
    cur, prev = period_range("last_7", date(2026, 12, 11))
    assert (cur.start, cur.end, cur.days) == (date(2026, 12, 4), date(2026, 12, 10), 7)
    assert (prev.start, prev.end) == (date(2026, 11, 27), date(2026, 12, 3))


def test_mtd_compares_with_the_same_days_of_last_month() -> None:
    cur, prev = period_range("mtd", date(2026, 12, 11))
    assert (cur.start, cur.end) == (date(2026, 12, 1), date(2026, 12, 10))
    assert (prev.start, prev.end) == (date(2026, 11, 1), date(2026, 11, 10))
    # 31st of a month compared with a 30-day month is capped at that month's end.
    cur, prev = period_range("mtd", date(2026, 4, 1))
    assert (cur.start, cur.end) == (date(2026, 3, 1), date(2026, 3, 31))
    assert prev.end == date(2026, 2, 28)


def test_prev_month() -> None:
    cur, prev = period_range("prev_month", date(2026, 12, 11))
    assert (cur.start, cur.end) == (date(2026, 11, 1), date(2026, 11, 30))
    assert (prev.start, prev.end) == (date(2026, 10, 1), date(2026, 10, 31))


def row(d: date, **v: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "date": d,
        "orders": None,
        "net_revenue": None,
        "first_orders": None,
        "ad_cost": None,
        "sessions": None,
        "revenue_complete": None,
        "shopify_fetched_at": None,
        "ads_fetched_at": None,
        "ga4_fetched_at": None,
    }
    return {**base, **v}


def kpis(rows: list[dict[str, Any]], cur: Range, prev: Range) -> dict[str, Any]:
    return {k.key: k for k in summarise(rows, cur, prev, NOW)}


def test_sums_ratios_and_change() -> None:
    cur, prev = Range(date(2026, 12, 9), date(2026, 12, 10)), Range(date(2026, 12, 7), date(2026, 12, 8))
    f = NOW - timedelta(hours=2)
    rows = [
        row(
            date(2026, 12, 7),
            orders=10,
            net_revenue=Decimal("100"),
            ad_cost=Decimal("50"),
            shopify_fetched_at=f,
        ),
        row(
            date(2026, 12, 8),
            orders=10,
            net_revenue=Decimal("100"),
            ad_cost=Decimal("50"),
            shopify_fetched_at=f,
        ),
        row(
            date(2026, 12, 9),
            orders=20,
            net_revenue=Decimal("300"),
            ad_cost=Decimal("100"),
            sessions=400,
            shopify_fetched_at=f,
            ads_fetched_at=f,
            ga4_fetched_at=f,
        ),
        row(
            date(2026, 12, 10),
            orders=20,
            net_revenue=Decimal("100"),
            ad_cost=Decimal("100"),
            sessions=600,
            shopify_fetched_at=f,
            ads_fetched_at=f,
            ga4_fetched_at=f,
        ),
    ]
    k = kpis(rows, cur, prev)
    assert k["net_revenue"].value == Decimal("400") and k["net_revenue"].previous == Decimal("200")
    assert k["net_revenue"].change == Decimal("1")
    assert k["aov"].value == Decimal("10")
    assert k["roas"].value == Decimal("2")  # 400 / 200, not the mean of daily ratios
    assert k["conversion_rate"].value == Decimal("0.04")  # 40 orders / 1000 sessions
    assert k["net_revenue"].status == "live" and k["net_revenue"].days_covered == 2


def test_missing_data_is_unavailable_not_zero() -> None:
    cur, prev = Range(date(2026, 12, 9), date(2026, 12, 10)), Range(date(2026, 12, 7), date(2026, 12, 8))
    k = kpis([], cur, prev)
    assert all(x.value is None and x.status == "unavailable" for x in k.values())
    # Partly loaded period: value covers 1 of 2 days and says so.
    rows = [row(date(2026, 12, 10), orders=5, net_revenue=Decimal("50"), shopify_fetched_at=NOW)]
    k = kpis(rows, cur, prev)
    assert (
        k["orders"].value == Decimal("5")
        and k["orders"].days_covered == 1
        and k["orders"].days_in_period == 2
    )
    assert k["orders"].previous is None and k["orders"].change is None
    assert k["roas"].value is None and k["roas"].status == "unavailable"


def test_old_loads_are_cached_not_live() -> None:
    cur, prev = Range(date(2026, 12, 10), date(2026, 12, 10)), Range(date(2026, 12, 9), date(2026, 12, 9))
    rows = [row(date(2026, 12, 10), orders=5, shopify_fetched_at=NOW - timedelta(days=3))]
    assert kpis(rows, cur, prev)["orders"].status == "cached"


def test_daily_fills_missing_days_with_none() -> None:
    d = daily([row(date(2026, 12, 10), orders=3)], Range(date(2026, 12, 9), date(2026, 12, 10)))
    assert [(x["date"], x["orders"]) for x in d] == [(date(2026, 12, 9), None), (date(2026, 12, 10), 3)]


def test_no_change_against_a_less_covered_previous_period() -> None:
    cur, prev = Range(date(2026, 12, 9), date(2026, 12, 10)), Range(date(2026, 12, 7), date(2026, 12, 8))
    rows = [
        row(date(2026, 12, 7), orders=1, shopify_fetched_at=NOW),
        row(date(2026, 12, 9), orders=500, shopify_fetched_at=NOW),
        row(date(2026, 12, 10), orders=600, shopify_fetched_at=NOW),
    ]
    k = kpis(rows, cur, prev)["orders"]
    assert k.previous == Decimal("1") and k.previous_days_covered == 1 and k.days_covered == 2
    assert k.change is None


def test_search_kpis_weight_position_by_impressions() -> None:
    from datetime import UTC, date, datetime

    from mos.metrics.periods import Range
    from mos.metrics.summary import summarise

    now = datetime(2026, 12, 11, tzinfo=UTC)
    rows = [
        {
            "date": date(2026, 12, 9),
            "search_clicks": 10,
            "search_impressions": 100,
            "search_position_weighted": 300,
            "search_fetched_at": now,
        },
        {
            "date": date(2026, 12, 10),
            "search_clicks": 30,
            "search_impressions": 300,
            "search_position_weighted": 1500,
            "search_fetched_at": now,
        },
    ]
    cur = Range(date(2026, 12, 9), date(2026, 12, 10))
    prev = Range(date(2026, 12, 7), date(2026, 12, 8))
    k = {x.key: x for x in summarise(rows, cur, prev, now)}
    assert k["search_clicks"].value == 40
    assert k["search_ctr"].value == Decimal("0.1")
    assert k["search_position"].value == Decimal("4.5")  # (300 + 1500) / 400, not the mean of 3 and 5
    assert k["search_position"].unit == "position" and not k["search_position"].higher_is_better
    assert k["search_clicks"].status == "live" and k["orders"].status == "unavailable"
