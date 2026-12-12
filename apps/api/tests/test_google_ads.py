import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.metrics import google_ads as ga
from mos.metrics.warehouse import ADS_SQL, StaticMartReader, get_mart_reader

DB = "postgresql://mos:mos@localhost:5432/mos"
FETCHED = datetime(2026, 12, 11, 20, tzinfo=UTC)
D0 = date(2026, 12, 1)


def day(d: date, cost: float = 1000, conv: float = 4, value: float = 3000) -> dict[str, object]:
    return {
        "date": d,
        "currency": "INR",
        "cost": cost,
        "clicks": 100,
        "impressions": 2000,
        "conversions": conv,
        "conversions_value": value,
        "fetched_at": FETCHED,
    }


def test_totals_compare_only_full_previous_period() -> None:
    rows = [day(D0 + timedelta(days=i)) for i in range(4)]  # 1-4 Dec loaded
    cur = {
        t.key: t
        for t in ga.totals(rows, D0 + timedelta(days=2), D0 + timedelta(days=3), D0, D0 + timedelta(days=1))
    }
    assert cur["cost"].current == 2000 and cur["cost"].previous == 2000
    assert cur["roas"].current == pytest.approx(3.0) and cur["cpa"].current == pytest.approx(250)
    assert cur["cost"].better is None  # spend change is neither good nor bad
    # Previous period only half loaded (a new transfer): no comparison rather than fake growth.
    half = {
        t.key: t
        for t in ga.totals(rows, D0 + timedelta(days=1), D0 + timedelta(days=2), D0 - timedelta(days=1), D0)
    }
    assert half["cost"].previous is None and half["cost"].change is None


def test_direction_of_better() -> None:
    rows = [day(D0, cost=1000, conv=4), day(D0 + timedelta(days=1), cost=1000, conv=8, value=8000)]
    t = {x.key: x for x in ga.totals(rows, D0 + timedelta(days=1), D0 + timedelta(days=1), D0, D0)}
    assert t["cpa"].current == 125 and t["cpa"].better is True  # cheaper conversions
    assert t["roas"].better is True and t["conversions"].better is True
    pts = ga.daily(rows, D0 - timedelta(days=1), D0)
    assert pts[0].cost is None and pts[1].cost == 1000


def test_campaigns_and_wasted_terms() -> None:
    cs = ga.campaigns(
        [
            {
                "campaign_id": "1",
                "name": "A",
                "cost": 50,
                "clicks": 5,
                "impressions": 9,
                "conversions": 0,
                "conversions_value": 0,
                "prev_cost": 40,
                "prev_conversions_value": 80,
            },
            {
                "campaign_id": "2",
                "name": "B",
                "cost": 500,
                "clicks": 50,
                "impressions": 900,
                "conversions": 5,
                "conversions_value": 2000,
                "prev_cost": 0,
                "prev_conversions_value": 0,
            },
        ],
        compare=True,
    )
    assert [c.campaign_id for c in cs] == ["2", "1"]
    assert cs[0].roas == 4 and cs[0].cpa == 100 and cs[0].prev_roas is None and cs[1].prev_roas == 2
    ts = ga.terms(
        [
            {"search_term": "free esim", "status": "NONE", "cost": 300, "clicks": 9, "conversions": 0},
            {"search_term": "esim japan", "status": "ADDED", "cost": 900, "clicks": 40, "conversions": 6},
            {"search_term": "sim free", "status": "EXCLUDED", "cost": 20, "clicks": 1, "conversions": 0},
        ],
        10,
    )
    assert [t.search_term for t in ts] == ["esim japan", "free esim", "sim free"]
    assert [t.wasted for t in ts] == [False, True, False] and ga.wasted_spend(ts) == 300


def test_ads_sql_is_parameterised() -> None:
    for sql in ADS_SQL.values():
        assert "$sums" not in sql and "$value" not in sql and "@brand" in sql


def test_entities_with_comparison() -> None:
    es = ga.entities(
        [
            {
                "ad_group_id": "1",
                "name": "A",
                "cost": 0,
                "clicks": 0,
                "impressions": 5,
                "conversions": 0,
                "conversions_value": 0,
                "prev_cost": 100,
                "prev_conversions_value": 250,
            },
            {
                "ad_group_id": "2",
                "name": "B",
                "cost": 80,
                "clicks": 4,
                "impressions": 40,
                "conversions": 2,
                "conversions_value": 160,
            },
        ],
        "ad_group_id",
        "name",
        compare=True,
    )
    assert [e.id for e in es] == ["2", "1"] and es[0].cpc == 20 and es[0].roas == 2
    assert es[1].roas is None and es[1].prev_roas == 2.5 and es[1].quality_score is None


@pytest.fixture
def db_ready() -> Iterator[None]:
    try:
        psycopg.connect(DB).close()
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    yield
    app.dependency_overrides.clear()


def test_google_ads_api(db_ready: None) -> None:
    yesterday = datetime.now(ZoneInfo("Asia/Kolkata")).date() - timedelta(days=1)
    # Today's partial day is ignored; 10 complete days are loaded, so a 7-day window has no full comparison.
    days = [day(yesterday + timedelta(days=1), cost=99999)] + [
        day(yesterday - timedelta(days=i)) for i in range(10)
    ]
    reader = StaticMartReader(
        [],
        ads={
            ("etravelsim", "daily"): days,
            ("etravelsim", "campaigns"): [
                {
                    "campaign_id": "1",
                    "name": "A",
                    "channel": "SEARCH",
                    "status": "ENABLED",
                    "cost": 7000,
                    "clicks": 700,
                    "impressions": 14000,
                    "conversions": 28,
                    "conversions_value": 21000,
                    "prev_cost": 3000,
                    "prev_conversions_value": 9000,
                }
            ],
            ("etravelsim", "ad_groups"): [
                {
                    "ad_group_id": "g1",
                    "name": "Brand",
                    "campaign": "A",
                    "status": "ENABLED",
                    "cost": 500,
                    "clicks": 50,
                    "impressions": 1000,
                    "conversions": 5,
                    "conversions_value": 1500,
                    "prev_cost": 400,
                    "prev_conversions_value": 800,
                }
            ],
            ("etravelsim", "keywords"): [
                {
                    "keyword_id": "g1~9",
                    "keyword": "etravelsim",
                    "match_type": "EXACT",
                    "status": "ENABLED",
                    "quality_score": 10,
                    "ad_group": "Brand",
                    "campaign": "A",
                    "cost": 200,
                    "clicks": 40,
                    "impressions": 400,
                    "conversions": 4,
                    "conversions_value": 900,
                    "prev_cost": 0,
                    "prev_conversions_value": 0,
                }
            ],
            ("etravelsim", "terms"): [
                {
                    "search_term": "free esim",
                    "campaign": "A",
                    "status": "NONE",
                    "cost": 300,
                    "clicks": 9,
                    "conversions": 0,
                }
            ],
        },
    )
    app.dependency_overrides[get_mart_reader] = lambda: reader
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": "owner@matrix.in"}).status_code == 200
    body = c.get("/api/v1/google-ads?days=7").json()
    by = {b["brand"]: b for b in body["brands"]}
    et = by["etravelsim"]
    assert et["end"] == yesterday.isoformat() and len(et["daily"]) == 7 and et["currency"] == "INR"
    t = {x["key"]: x for x in et["totals"]}
    assert t["cost"]["current"] == 7000 and t["cost"]["previous"] is None and et["compared"] is False
    assert et["campaigns"][0]["roas"] == 3 and et["campaigns"][0]["prev_roas"] is None
    # 10 days loaded: the previous 7-day period has 3 known days, the rest are gaps (never zero).
    prev = et["previous_daily"]
    assert len(prev) == 7 and [d["cost"] for d in prev].count(None) == 4
    g, k = et["ad_groups"][0], et["keywords"][0]
    assert g["roas"] == 3 and g["cpc"] == 10 and g["prev_roas"] is None  # no full earlier period
    assert k["name"] == "etravelsim" and k["quality_score"] == 10 and k["ctr"] == 0.1 and k["cpa"] == 50
    assert et["wasted_spend"] == 300 and et["terms_total"] == 1
    m = by["matrix"]
    assert m["totals"] == [] and m["data_status"] == "unavailable"
    assert c.get(f"/api/v1/google-ads?brand_id={uuid.uuid4()}").status_code in (403, 404)
