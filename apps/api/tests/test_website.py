import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.metrics import website as web
from mos.metrics.warehouse import GA4_DIMENSIONS, GA4_SQL, StaticMartReader, get_mart_reader

DB = "postgresql://mos:mos@localhost:5432/mos"
FETCHED = datetime(2026, 12, 11, 20, tzinfo=UTC)
D0 = date(2026, 12, 1)


def day(d: date, sessions: int = 1000) -> dict[str, object]:
    return {
        "date": d,
        "sessions": sessions,
        "users": sessions - 100,
        "engaged_sessions": sessions // 4,
        "transactions": 30,
        "revenue": 600.0,
        "fetched_at": datetime.now(UTC),
    }


def part(
    key: str, sessions: int, prev: int, transactions: int = 10, revenue: float = 200
) -> dict[str, object]:
    return {
        "key": key,
        "sessions": sessions,
        "users": sessions - 10,
        "new_users": sessions // 2,
        "engaged_sessions": sessions // 2,
        "engagement_seconds": sessions * 30,
        "page_views": sessions * 3,
        "transactions": transactions,
        "revenue": revenue,
        "prev_sessions": prev,
        "prev_users": prev,
        "prev_engaged_sessions": prev // 2,
        "prev_transactions": 5,
        "prev_revenue": 100,
        "fetched_at": FETCHED,
    }


FUNNEL = {
    "sessions": 1000,
    "viewed_item": 400,
    "added_to_cart": 60,
    "began_checkout": 90,
    "purchased": 30,
    "prev_sessions": 800,
    "prev_viewed_item": 300,
    "prev_added_to_cart": 50,
    "prev_began_checkout": 70,
    "prev_purchased": 20,
}


def test_totals_and_comparison() -> None:
    t = {x.key: x for x in web.totals(part("all", 1000, 800), compare=True)}
    assert t["sessions"].current == 1000 and t["sessions"].change == pytest.approx(0.25)
    assert t["sessions"].better is True and t["engagement_rate"].current == 0.5
    assert t["conversion_rate"].current == pytest.approx(0.01) and t["revenue_per_session"].current == 0.2
    assert t["avg_engagement"].current == 30 and t["new_users"].previous is None
    no = {x.key: x for x in web.totals(part("all", 1000, 800), compare=False)}
    assert no["sessions"].previous is None and no["sessions"].change is None
    unknown = {x.key: x for x in web.totals(None, compare=True)}
    assert unknown["sessions"].current is None  # nothing loaded: unknown, never zero


def test_daily_gaps() -> None:
    pts = web.daily([day(D0)], D0 - timedelta(days=1), D0)
    assert pts[0].sessions is None and pts[1].sessions == 1000 and pts[1].revenue == 600


def test_breakdown_rates_and_share() -> None:
    rows = web.breakdown([part("Paid Search", 300, 0), part("Organic Search", 700, 500, 7, 70)], 1000, True)
    assert [r.key for r in rows] == ["Organic Search", "Paid Search"]
    o, p = rows
    assert o.share == 0.7 and o.sessions_change == pytest.approx(0.4) and o.conversion_rate == 0.01
    assert o.pages_per_session == 3 and o.revenue_per_session == 0.1 and o.prev_conversion_rate == 0.01
    assert p.sessions_change is None and p.prev_sessions == 0  # new this period: no % change
    assert web.breakdown([part("x", 5, 5)], None, False)[0].prev_sessions is None


def test_funnel_steps() -> None:
    steps = web.funnel(FUNNEL, compare=True)
    assert [s.key for s in steps] == [k for k, _ in web.FUNNEL_STEPS]
    assert steps[0].of_previous is None and steps[1].of_start == 0.4
    assert steps[3].of_previous == 1.5  # Buy now skips the cart: steps are not nested
    assert steps[4].prev_of_start == 0.025
    assert web.funnel(None, True) == [] and web.funnel(FUNNEL, False)[4].prev_sessions is None


def test_ga4_sql_is_parameterised() -> None:
    assert set(GA4_DIMENSIONS) <= set(GA4_SQL)
    for sql in GA4_SQL.values():
        assert "$sums" not in sql and "$dim" not in sql and "@brand" in sql and "$sessions" in sql


@pytest.fixture
def db_ready() -> Iterator[None]:
    try:
        psycopg.connect(DB).close()
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    yield
    app.dependency_overrides.clear()


def test_website_api(db_ready: None) -> None:
    yesterday = datetime.now(ZoneInfo("Asia/Kolkata")).date() - timedelta(days=1)
    days = [day(yesterday + timedelta(days=1), 5)] + [day(yesterday - timedelta(days=i)) for i in range(14)]
    reader = StaticMartReader(
        [],
        web={
            ("etravelsim", "daily"): days,
            ("etravelsim", "totals"): [part("all", 7000, 6000)],
            ("etravelsim", "funnel"): [FUNNEL],
            ("etravelsim", "channels"): [part("Organic Search", 4000, 3000), part("Direct", 3000, 3000)],
            ("etravelsim", "landing_pages"): [part("etravelsim.com/", 2000, 1000)],
        },
    )
    app.dependency_overrides[get_mart_reader] = lambda: reader
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": "owner@matrix.in"}).status_code == 200
    body = c.get("/api/v1/website-analytics?days=7").json()
    by = {b["brand"]: b for b in body["brands"]}
    et = by["etravelsim"]
    assert et["end"] == yesterday.isoformat() and et["currency"] == "USD" and et["compared"] is True
    assert len(et["daily"]) == 7 and len(et["previous_daily"]) == 7
    t = {x["key"]: x for x in et["totals"]}
    assert t["sessions"]["current"] == 7000 and t["sessions"]["previous"] == 6000
    assert et["channels"][0]["key"] == "Organic Search" and et["channels"][0]["share"] == pytest.approx(4 / 7)
    assert et["landing_pages_total"] == 1 and et["devices"] == [] and len(et["funnel"]) == 5
    assert et["data_status"] == "live"
    m = by["matrix"]
    assert m["totals"] == [] and m["data_status"] == "unavailable" and m["currency"] == "INR"
    assert c.get(f"/api/v1/website-analytics?brand_id={uuid.uuid4()}").status_code in (403, 404)
