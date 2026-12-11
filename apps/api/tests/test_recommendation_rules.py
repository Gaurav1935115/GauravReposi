from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from mos.recommendations import rules

TODAY = date(2026, 12, 11)
FETCHED = datetime(2026, 12, 11, 2, 0, tzinfo=UTC)


def day(d: date, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "date": d,
        "brand": "matrix",
        "currency": "INR",
        "ad_currency": "INR",
        "net_revenue": Decimal(900000),
        "ad_cost": Decimal(300000),
        "orders": 450,
        "ad_conversions": 300.0,
        "shopify_fetched_at": FETCHED,
        "ads_fetched_at": FETCHED,
    }
    base.update(kw)
    return base


def fortnight(cur: dict[str, Any], prev: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    out = []
    for i in range(1, 15):
        d = TODAY - timedelta(days=i)
        out.append(day(d, **(cur if i <= 7 else (prev or {}))))
    return out


def test_roas_drop_fires_on_a_full_fortnight_and_records_evidence() -> None:
    rows = fortnight({"net_revenue": Decimal(600000)})  # ROAS 3.0 -> 2.0
    [c] = rules.roas_drop("matrix", rows, TODAY)
    assert c.rule_key == "roas_drop" and c.dedupe_key == "roas_drop:2026-12-04"
    assert c.evidence["current"]["roas"] == "2.0000" and c.evidence["previous"]["roas"] == "3.0000"
    assert c.evidence["drop"] == "0.3333" and c.priority == 20
    assert "₹21,00,000" in c.summary  # Indian grouping
    assert rules._money(Decimal("1234.6"), "USD") == "$1,235" and rules._money(Decimal(999), "INR") == "₹999"
    assert c.evidence["sources"][0]["fetched_at"] == FETCHED.isoformat()


def test_roas_drop_needs_complete_data_and_enough_spend() -> None:
    rows = fortnight({"net_revenue": Decimal(600000)})
    assert rules.roas_drop("matrix", rows[:-1], TODAY) == []  # one day missing
    gap = fortnight({"net_revenue": Decimal(600000)})
    gap[9]["ad_cost"] = None
    assert rules.roas_drop("matrix", gap, TODAY) == []
    small = fortnight({"net_revenue": Decimal(600), "ad_cost": Decimal(2000)}, {"ad_cost": Decimal(2000)})
    assert rules.roas_drop("matrix", small, TODAY) == []  # under the weekly spend floor
    steady = fortnight({})
    assert rules.roas_drop("matrix", steady, TODAY) == []
    mixed = fortnight({"net_revenue": Decimal(600000)})
    mixed[0]["ad_currency"] = "USD"
    assert rules.roas_drop("matrix", mixed, TODAY) == []


def test_tracking_flags_zero_conversion_days_and_over_reporting() -> None:
    rows = fortnight({})
    # Window is the 7 days ending the day before yesterday (Ads lag).
    rows[1]["ad_conversions"] = 0.0
    rows[2]["ad_conversions"] = 0.0
    out = rules.tracking_discrepancy("matrix", rows, TODAY)
    assert [c.dedupe_key for c in out] == ["tracking_zero:2026-12-03"]
    assert out[0].risk == "high" and out[0].evidence["zero_conversion_days"] == ["2026-12-09", "2026-12-08"]

    over = fortnight({"ad_conversions": 600.0})
    [c] = rules.tracking_discrepancy("matrix", over, TODAY)
    assert (
        c.dedupe_key == "tracking_over:2026-12-03" and c.evidence["ratio"] == "1.2381"
    )  # 6 days x 600 + 1 day x 300 vs 7 x 450
    assert rules.tracking_discrepancy("matrix", fortnight({}), TODAY) == []


def test_low_ctr_queries_picks_page_one_queries_with_few_clicks() -> None:
    queries = [
        {"query": "usa esim", "clicks": 5, "impressions": 4000, "position": 4.2, "top_page": "/usa"},
        {"query": "esim", "clicks": 200, "impressions": 5000, "position": 3.0},  # healthy CTR
        {"query": "japan esim", "clicks": 1, "impressions": 900, "position": 2.0},  # too few impressions
        {"query": "uk sim", "clicks": 2, "impressions": 3000, "position": 14.0},  # page two
        {"query": "roaming", "clicks": 10, "impressions": 1500, "position": 8.0},
    ]
    [c] = rules.low_ctr_queries("matrix", queries, TODAY)
    assert [q["query"] for q in c.evidence["queries"]] == ["usa esim", "roaming"]
    assert c.evidence["start"] == "2026-11-11" and c.evidence["end"] == "2026-12-08"
    assert c.risk == "low"
    assert rules.low_ctr_queries("matrix", [], TODAY) == []


def test_wasted_search_terms_lists_costly_terms_without_conversions() -> None:
    terms = [
        {
            "search_term": "free esim",
            "campaign_name": "Generic",
            "currency": "INR",
            "clicks": 40,
            "impressions": 900,
            "cost": Decimal(8000),
            "conversions": 0.0,
            "fetched_at": FETCHED,
        },
        {
            "search_term": "esim usa",
            "campaign_name": "USA",
            "currency": "INR",
            "clicks": 60,
            "impressions": 1200,
            "cost": Decimal(9000),
            "conversions": 3.0,
        },  # converts
        {
            "search_term": "jio recharge",
            "campaign_name": "Generic",
            "currency": "INR",
            "clicks": 12,
            "impressions": 400,
            "cost": Decimal(3500),
            "conversions": 0.0,
        },
        {
            "search_term": "sim",
            "campaign_name": "Generic",
            "currency": "INR",
            "clicks": 30,
            "impressions": 800,
            "cost": Decimal(5000),
            "conversions": 0.0,
            "excluded": True,
        },  # already negative
        {
            "search_term": "cheap",
            "campaign_name": "Generic",
            "currency": "INR",
            "clicks": 5,
            "impressions": 100,
            "cost": Decimal(4000),
            "conversions": 0.0,
        },  # too few clicks
    ]
    [c] = rules.wasted_search_terms("etravelsim", terms, TODAY)
    assert [t["search_term"] for t in c.evidence["search_terms"]] == ["free esim", "jio recharge"]
    assert c.evidence["total_cost"] == "11500.00" and c.evidence["currency"] == "INR"
    assert "₹11,500" in c.title and c.dedupe_key == "wasted_terms:2026-11-10"
    mixed = [*terms, {**terms[0], "search_term": "x", "currency": "USD", "cost": Decimal(100)}]
    assert rules.wasted_search_terms("etravelsim", mixed, TODAY) == []  # never sums across currencies


def test_products_without_sales_needs_views_and_zero_orders() -> None:
    products: list[dict[str, Any]] = [
        {"product_id": "1", "product_name": "Europe eSIM", "item_views": 1600, "orders": 0},
        {"product_id": "2", "product_name": "USA eSIM", "item_views": 2000, "orders": 40},
        {"product_id": "3", "product_name": "Chad eSIM", "item_views": 120, "orders": 0},
        {"product_id": "4", "product_name": "Japan eSIM", "item_views": None, "orders": 0},  # views unknown
        {"product_id": "5", "product_name": "Peru eSIM", "item_views": 350, "orders": 0},
    ]
    [c] = rules.products_without_sales("etravelsim", products, TODAY)
    assert [p["product"] for p in c.evidence["products"]] == ["Europe eSIM", "Peru eSIM"]
    assert c.evidence["start"] == "2026-11-26" and c.evidence["end"] == "2026-12-09"
