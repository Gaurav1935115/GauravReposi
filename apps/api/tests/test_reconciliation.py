import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.metrics import reconciliation as rc
from mos.metrics.warehouse import RECON_SQL, StaticMartReader, get_mart_reader

DB = "postgresql://mos:mos@localhost:5432/mos"
D0 = date(2026, 12, 1)


def day(d: date, shop: int = 100, matched: int = 80, ga4_only: int = 2) -> dict[str, object]:
    return {
        "date": d,
        "shopify_orders": shop,
        "shopify_revenue": shop * 20.0,
        "orders_unconverted": 1,
        "matched_orders": matched,
        "matched_revenue": matched * 20.0,
        "ga4_purchases": matched + ga4_only,
        "ga4_only": ga4_only,
        "ga4_revenue": matched * 19.0,
        "shopify_fetched_at": datetime.now(UTC) - timedelta(hours=1),
        "ga4_fetched_at": datetime.now(UTC) - timedelta(hours=2),
    }


def ad(d: date, conv: float = 50, value: float = 900) -> dict[str, object]:
    return {
        "date": d,
        "ad_currency": "USD",
        "ad_cost": 300,
        "ad_conversions": conv,
        "ad_conversions_value": value,
    }


def test_totals_and_tracking_rate() -> None:
    rows = [day(D0), day(D0 + timedelta(days=1), shop=200, matched=150)]
    ads = [ad(D0), ad(D0 + timedelta(days=1), conv=60)]
    one = D0 + timedelta(days=1)
    t = {x.key: x for x in rc.totals(rows, ads, (40.0, 32.0), one, one, D0, D0, compare=True)}
    assert t["shopify_orders"].current == 200 and t["shopify_orders"].change == 1.0
    assert t["tracked_rate"].current == 0.75 and t["tracked_rate"].previous == 0.8
    assert t["tracked_rate"].better is False  # a lower share tracked is worse
    assert t["missed"].current == 50 and t["ga4_only"].current == 2
    assert t["ga4_purchases"].current == 152 and t["ad_conversions"].current == 60
    assert t["ads_vs_ga4_paid"].current == 1.5 and t["ads_vs_ga4_paid"].better is None
    no = {x.key: x for x in rc.totals(rows, [], (0.0, None), one, one, D0, D0, compare=False)}
    assert no["ad_conversions"].current is None  # no Ads data: unknown, never zero
    assert no["shopify_orders"].previous is None
    part = {x.key: x for x in rc.totals(rows, ads[1:], (40.0, None), D0, one, D0, D0, compare=False)}
    assert part["ad_conversions"].current is None  # one of two days loaded: no partial total


def test_series_gaps() -> None:
    s = rc.series([day(D0)], [ad(D0 + timedelta(days=1))], D0, D0 + timedelta(days=1))
    assert s[0].shopify_orders == 100 and s[0].ad_conversions is None
    assert s[1].shopify_orders is None and s[1].ad_conversions == 50


def test_sales_channels() -> None:
    rows = [
        {
            "key": "web",
            "orders": 900,
            "revenue": 1e4,
            "matched": 810,
            "ga4_only": 0,
            "prev_orders": 800,
            "prev_matched": 760,
        },
        {
            "key": "152930385921",
            "orders": 300,
            "revenue": 3e3,
            "matched": 0,
            "ga4_only": 0,
            "prev_orders": 0,
            "prev_matched": 0,
        },
        {
            "key": "(not in Shopify)",
            "orders": 0,
            "revenue": 0,
            "matched": 0,
            "ga4_only": 12,
            "prev_orders": 0,
            "prev_matched": 0,
        },
        {
            "key": "pos",
            "orders": 0,
            "revenue": 0,
            "matched": 0,
            "ga4_only": 0,
            "prev_orders": 0,
            "prev_matched": 0,
        },
    ]
    cs = rc.sales_channels(rows, compare=True)
    assert [c.label for c in cs] == ["Online store", "App 152930385921", "Not in Shopify (GA4 only)"]
    web = cs[0]
    assert (
        web.tracked_rate == 0.9 and web.missed == 90 and web.share == 0.75 and web.prev_tracked_rate == 0.95
    )
    assert cs[1].tracked_rate == 0 and cs[1].prev_tracked_rate is None
    assert rc.sales_channel_label("pos") == "Point of sale"


def test_ga4_channels_paid_flag() -> None:
    rows = [
        {
            "key": "Direct",
            "purchases": 10,
            "matched": 9,
            "shopify_revenue": 200,
            "ga4_revenue": 190,
            "prev_purchases": 8,
        },
        {"key": "Cross-network", "purchases": 30, "matched": 30, "shopify_revenue": 600, "ga4_revenue": 590},
    ]
    cs = rc.ga4_channels(rows, compare=False)
    assert [c.key for c in cs] == ["Cross-network", "Direct"] and cs[0].paid and not cs[1].paid
    assert cs[0].prev_purchases is None


def test_recon_sql_is_parameterised() -> None:
    for sql in RECON_SQL.values():
        assert "$cur" not in sql and "@brand" in sql


@pytest.fixture
def db_ready() -> Iterator[None]:
    try:
        psycopg.connect(DB).close()
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    yield
    app.dependency_overrides.clear()


def test_reconciliation_api(db_ready: None) -> None:
    y = datetime.now(ZoneInfo("Asia/Kolkata")).date() - timedelta(days=1)
    # Shopify has yesterday but GA4 does not yet: the period ends the day before.
    rows = [day(y, matched=0, ga4_only=0)] + [day(y - timedelta(days=i)) for i in range(1, 17)]
    reader = StaticMartReader(
        [],
        recon={
            ("etravelsim", "daily"): rows,
            # Ads is a day behind GA4: the period ends on its last day.
            ("etravelsim", "ads"): [ad(y - timedelta(days=i)) for i in range(2, 16)],
            ("etravelsim", "sales_channels"): [
                {
                    "key": "web",
                    "orders": 700,
                    "revenue": 1.4e4,
                    "matched": 560,
                    "ga4_only": 0,
                    "prev_orders": 700,
                    "prev_matched": 560,
                }
            ],
            ("etravelsim", "ga4_channels"): [
                {
                    "key": "Paid Search",
                    "purchases": 100,
                    "matched": 98,
                    "shopify_revenue": 2e3,
                    "ga4_revenue": 1.9e3,
                    "prev_purchases": 90,
                }
            ],
        },
    )
    app.dependency_overrides[get_mart_reader] = lambda: reader
    with TestClient(app) as c:
        assert c.post("/api/v1/auth/dev-login", json={"email": "owner@matrix.in"}).status_code == 200
        body = c.get("/api/v1/reconciliation?days=7").json()
        by = {b["brand"]: b for b in body["brands"]}
        et = by["etravelsim"]
        assert et["end"] == (y - timedelta(days=2)).isoformat() and et["compared"] is True
        t = {x["key"]: x for x in et["totals"]}
        assert t["shopify_orders"]["current"] == 700 and t["tracked_rate"]["current"] == 0.8
        assert t["ad_conversions"]["current"] == 350 and t["ads_vs_ga4_paid"]["current"] == 3.5
        assert len(et["daily"]) == 7 and et["sales_channels"][0]["label"] == "Online store"
        assert et["currency"] == "USD" and et["data_status"] == "live" and et["unconverted_orders"] == 7
        assert by["matrix"]["totals"] == [] and by["matrix"]["data_status"] == "unavailable"
        assert c.get(f"/api/v1/reconciliation?brand_id={uuid.uuid4()}").status_code in (403, 404)
