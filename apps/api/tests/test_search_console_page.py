import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.metrics import search_console as sc
from mos.metrics.warehouse import StaticMartReader, get_mart_reader

DB = "postgresql://mos:mos@localhost:5432/mos"
D = date(2026, 12, 1)


def day(d: date, clicks: int | None, impressions: int | None, pos: float = 5.0, **kw: Any) -> dict[str, Any]:
    return {
        "brand": "etravelsim",
        "date": d,
        "search_clicks": clicks,
        "search_impressions": impressions,
        "search_position_weighted": None if impressions is None else pos * impressions,
        "search_fetched_at": datetime.combine(d + timedelta(days=2), datetime.min.time(), UTC),
        **kw,
    }


def test_totals_compare_with_previous_period() -> None:
    rows = [day(D, 10, 100, 4.0), day(D + timedelta(days=1), 30, 300, 4.0)]  # current: 40 / 400, pos 4
    rows += [
        day(D - timedelta(days=2), 20, 400, 6.0),
        day(D - timedelta(days=1), 0, 100, 6.0),
    ]  # prev: 20/500
    t = {
        x.key: x
        for x in sc.totals(rows, D, D + timedelta(days=1), D - timedelta(days=2), D - timedelta(days=1))
    }
    assert (t["clicks"].current, t["clicks"].previous, t["clicks"].change, t["clicks"].better) == (
        40,
        20,
        1.0,
        True,
    )
    assert t["impressions"].change == pytest.approx(-0.2) and t["impressions"].better is False
    assert t["ctr"].current == pytest.approx(0.1) and t["ctr"].previous == pytest.approx(0.04)
    # Position: lower is better; change = positions gained.
    assert (t["position"].current, t["position"].previous, t["position"].change, t["position"].better) == (
        4.0,
        6.0,
        2.0,
        True,
    )


def test_missing_previous_period_is_unknown_not_zero() -> None:
    rows = [day(D, 10, 100), day(D - timedelta(days=1), None, None)]
    t = {x.key: x for x in sc.totals(rows, D, D, D - timedelta(days=1), D - timedelta(days=1))}
    assert t["clicks"].current == 10 and t["clicks"].previous is None and t["clicks"].change is None


def test_complete_through_skips_a_day_fetched_before_it_ended() -> None:
    fetched = datetime(2026, 12, 12, 5, 40, tzinfo=UTC)  # before 12 Dec 08:00 UTC: 11 Dec still running
    rows = [
        day(date(2026, 12, 10), 5, 50, search_fetched_at=fetched),
        day(date(2026, 12, 11), 2, 20, search_fetched_at=fetched),
    ]
    assert sc.complete_through(rows) == date(2026, 12, 10)
    assert sc.complete_through([day(date(2026, 12, 12), None, None)]) is None


def test_daily_fills_gaps_with_none() -> None:
    pts = sc.daily([day(D, 5, 50), day(D + timedelta(days=2), 1, 10)], D, D + timedelta(days=2))
    assert [p.clicks for p in pts] == [5, None, 1]
    assert pts[0].ctr == pytest.approx(0.1) and pts[0].position == pytest.approx(5.0) and pts[1].ctr is None


ROWS = [
    {
        "key": "travel esim",
        "clicks": 212,
        "impressions": 17269,
        "position": 8.46,
        "prev_clicks": 178,
        "prev_impressions": 15000,
        "prev_position": 9.0,
        "top_page": "https://etravelsim.com/",
    },
    {
        "key": "etravelsim",
        "clicks": 771,
        "impressions": 18792,
        "position": 1.5,
        "prev_clicks": 742,
        "prev_impressions": 18000,
        "prev_position": 1.5,
        "top_page": "https://etravelsim.com/",
    },
    {
        "key": "buy esim",
        "clicks": 60,
        "impressions": 1501,
        "position": 14.1,
        "prev_clicks": 18,
        "prev_impressions": 0,
        "prev_position": None,
    },
    {
        "key": "rare esim",
        "clicks": 0,
        "impressions": 90,
        "position": 6.0,
        "prev_clicks": 0,
        "prev_impressions": 0,
        "prev_position": None,
    },
]


def test_stats_order_and_changes() -> None:
    s = sc.stats(ROWS)
    assert [x.key for x in s] == ["etravelsim", "travel esim", "buy esim", "rare esim"]
    te = s[1]
    assert te.click_change == 34 and te.position == 8.5 and te.position_change == 0.5
    assert te.ctr == pytest.approx(212 / 17269)
    assert s[2].position_change is None  # no previous position: unknown


def test_opportunities_are_positions_4_to_20_with_enough_impressions() -> None:
    opp = sc.opportunities(sc.stats(ROWS), min_impressions=100, n=10)
    assert [x.key for x in opp] == [
        "travel esim",
        "buy esim",
    ]  # brand query at 1.5 and low-volume query excluded
    assert sc.min_impressions(7) == 100 and sc.min_impressions(28) == 280


@pytest.fixture
def db_ready() -> Iterator[None]:
    try:
        psycopg.connect(DB).close()
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    yield
    app.dependency_overrides.clear()


def login(email: str) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": email}).status_code == 200
    return c


def test_search_console_api(db_ready: None) -> None:
    today = datetime.now(UTC).date()
    newest = today - timedelta(days=3)  # Search Console lags; the window ends on the newest day with data
    rows = [day(newest - timedelta(days=i), 10, 100) for i in range(14)]
    rows.append(day(today - timedelta(days=1), None, None))  # recent day without search data
    reader = StaticMartReader(
        rows,
        breakdowns={
            ("etravelsim", "query"): ROWS,
            ("etravelsim", "country"): [
                {
                    "key": "ind",
                    "clicks": 5,
                    "impressions": 50,
                    "position": 3.0,
                    "prev_clicks": 4,
                    "prev_impressions": 40,
                    "prev_position": 3.5,
                }
            ],
        },
    )
    app.dependency_overrides[get_mart_reader] = lambda: reader
    o = login("owner@matrix.in")
    body = o.get("/api/v1/search-console?days=7").json()
    by = {b["brand"]: b for b in body["brands"]}
    et = by["etravelsim"]
    assert et["end"] == newest.isoformat() and et["start"] == (newest - timedelta(days=6)).isoformat()
    assert et["previous_end"] == (newest - timedelta(days=7)).isoformat()
    totals = {t["key"]: t for t in et["totals"]}
    assert totals["clicks"]["current"] == 70 and totals["clicks"]["previous"] == 70
    assert totals["clicks"]["change"] == 0 and totals["clicks"]["better"] is None
    assert len(et["daily"]) == 7 and et["queries"][0]["key"] == "etravelsim"
    assert len(et["previous_daily"]) == 7
    assert et["previous_daily"][-1]["date"] == et["previous_end"]
    assert [q["key"] for q in et["opportunities"]] == ["travel esim", "buy esim"]
    assert et["countries"][0]["key"] == "ind" and et["pages"] == []
    assert et["data_status"] in ("live", "cached")
    m = by["matrix"]
    assert m["totals"] == [] and m["end"] is None and m["data_status"] == "unavailable"
    ids = {b["brand"]: b["brand_id"] for b in body["brands"]}
    assert o.get(f"/api/v1/search-console?brand_id={ids['matrix']}").json()["brands"][0]["brand"] == "matrix"
    assert o.get(f"/api/v1/search-console?brand_id={uuid.uuid4()}").status_code in (403, 404)
