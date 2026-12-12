import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.metrics import merchant_center as mc
from mos.metrics.warehouse import StaticMartReader, get_mart_reader

DB = "postgresql://mos:mos@localhost:5432/mos"
SNAP = date(2026, 12, 11)
FETCHED = datetime(2026, 12, 11, 20, tzinfo=UTC)


def st(status: str, n: int, stock: int) -> dict[str, object]:
    return {
        "status": status,
        "products": n,
        "in_stock": stock,
        "snapshot_date": SNAP,
        "fetched_at": FETCHED,
        "all_offers": 3641,
    }


STATUS = [
    st("approved", 27306, 27200),
    st("not_listed", 302, 300),
    st("disapproved", 46, 46),
    st("pending", 10, 8),
    st("limited", 2, 0),
]


def test_feed_summary() -> None:
    f = mc.feed_summary(STATUS)
    assert f.products == 27666 and f.offers == 3641 and f.in_stock == 27554
    assert f.by_status == {
        "approved": 27306,
        "limited": 2,
        "disapproved": 46,
        "pending": 10,
        "not_listed": 302,
    }
    assert f.approval_rate == pytest.approx(27306 / (27666 - 302))
    assert f.snapshot_date == SNAP
    assert mc.feed_summary([st("not_listed", 5, 5)]).approval_rate is None


def test_issues_put_disapprovals_first() -> None:
    rows = [
        {
            "code": "missing_potentially_required_attribute",
            "servability": "unaffected",
            "products": 1050,
            "offers": 99,
        },
        {"code": "image_unwanted_overlays", "servability": "disapproved", "products": 12, "offers": 4},
        {
            "code": "item_missing_required_attribute",
            "servability": "disapproved",
            "products": 28,
            "offers": 28,
        },
    ]
    assert [i.code for i in mc.issues(rows)] == [
        "item_missing_required_attribute",
        "image_unwanted_overlays",
        "missing_potentially_required_attribute",
    ]


def test_shopping_totals_and_daily() -> None:
    d0 = date(2026, 12, 8)
    rows = [{"date": d0 + timedelta(days=i), "clicks": 100 + i, "impressions": 1000} for i in range(3)]
    t = {
        x.key: x
        for x in mc.shopping_totals(
            rows, d0 + timedelta(days=1), d0 + timedelta(days=2), d0 - timedelta(days=1), d0
        )
    }
    assert t["clicks"].current == 203 and t["clicks"].previous == 100
    assert t["ctr"].current == pytest.approx(203 / 2000)
    # No earlier export at all: unknown, not zero.
    t2 = {x.key: x for x in mc.shopping_totals(rows, d0, d0, d0 - timedelta(days=5), d0 - timedelta(days=4))}
    assert t2["clicks"].previous is None and t2["clicks"].change is None
    pts = mc.daily(rows, d0 - timedelta(days=1), d0)
    assert [(p.clicks, p.impressions) for p in pts] == [(None, None), (100, 1000)]


def test_offers_sorted_with_change() -> None:
    o = mc.offers(
        [
            {
                "offer_id": "a",
                "title": "A",
                "clicks": 5,
                "impressions": 50,
                "prev_clicks": 9,
                "prev_impressions": 60,
            },
            {
                "offer_id": "b",
                "title": "B",
                "clicks": 7,
                "impressions": 0,
                "prev_clicks": 0,
                "prev_impressions": 0,
            },
        ],
        10,
    )
    assert [x.offer_id for x in o] == ["b", "a"] and o[1].click_change == -4 and o[0].ctr is None


@pytest.fixture
def db_ready() -> Iterator[None]:
    try:
        psycopg.connect(DB).close()
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    yield
    app.dependency_overrides.clear()


def test_merchant_center_api(db_ready: None) -> None:
    today = datetime.now(UTC).date()
    newest = today - timedelta(days=2)
    days = [{"date": newest - timedelta(days=i), "clicks": 10, "impressions": 100} for i in range(10)]
    reader = StaticMartReader(
        [],
        merchant={
            ("etravelsim", "status"): STATUS,
            ("etravelsim", "issues"): [
                {
                    "code": "image_unwanted_overlays",
                    "servability": "disapproved",
                    "description": "Promotional overlay",
                    "products": 12,
                    "offers": 4,
                }
            ],
            ("etravelsim", "issue_products"): [
                {
                    "product_id": "online:en:US:x",
                    "offer_id": "x",
                    "title": "X",
                    "link": "https://e/x",
                    "status": "disapproved",
                    "codes": ["image_unwanted_overlays"],
                    "disapproving": True,
                }
            ],
            ("etravelsim", "daily"): days,
            ("etravelsim", "offers"): [
                {
                    "offer_id": "x",
                    "title": "X",
                    "clicks": 70,
                    "impressions": 700,
                    "prev_clicks": 30,
                    "prev_impressions": 300,
                }
            ],
        },
    )
    app.dependency_overrides[get_mart_reader] = lambda: reader
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": "owner@matrix.in"}).status_code == 200
    body = c.get("/api/v1/merchant-center?days=7").json()
    by = {b["brand"]: b for b in body["brands"]}
    et = by["etravelsim"]
    assert et["feed"]["products"] == 27666 and et["feed"]["by_status"]["disapproved"] == 46
    assert et["issues"][0]["code"] == "image_unwanted_overlays" and et["issue_products"][0]["disapproving"]
    assert et["end"] == newest.isoformat() and len(et["daily"]) == 7
    totals = {t["key"]: t for t in et["totals"]}
    assert (
        totals["clicks"]["current"] == 70 and totals["clicks"]["previous"] == 30
    )  # only 3 earlier days loaded
    assert et["offers"][0]["click_change"] == 40
    m = by["matrix"]
    assert m["feed"] is None and m["totals"] == [] and m["data_status"] == "unavailable"
    assert c.get(f"/api/v1/merchant-center?brand_id={uuid.uuid4()}").status_code in (403, 404)
