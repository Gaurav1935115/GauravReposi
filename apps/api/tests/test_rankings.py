import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.metrics.rankings import data_status, keyword_ranks, summary
from mos.metrics.warehouse import StaticMartReader, get_mart_reader

DB = "postgresql://mos:mos@localhost:5432/mos"
D1, D2 = date(2026, 12, 11), date(2026, 12, 12)
TOP = [
    "airalo.com",
    "www.etravelsim.com",
    "holafly.com",
    "shop.etravelsim.com",
    "saily.com",
    "nomad.com",
    "x.com",
]


def row(kw: str, d: date, rank: int | None, country: str = "US", **kw2: Any) -> dict[str, Any]:
    return {
        "date": d,
        "keyword": kw,
        "country": country,
        "device": "desktop",
        "target_domain": "etravelsim.com",
        "depth": 20,
        "rank_group": rank,
        "url": f"https://www.etravelsim.com/{kw.replace(' ', '-')}" if rank else None,
        "top_domains": TOP,
        "fetched_at": datetime(2026, 12, 12, 4, 0, tzinfo=UTC),
        **kw2,
    }


ROWS = [
    row("europe esim", D1, 5),
    row("europe esim", D2, 3),  # up 2
    row("japan esim", D1, 4),
    row("japan esim", D2, 9),  # down 5
    row("usa esim", D1, None),
    row("usa esim", D2, 15),  # new
    row("uk esim", D1, 12),
    row("uk esim", D2, None),  # lost
    row("thailand esim", D2, None),  # first check, not ranking
    row("europe esim", D2, 7, country="GB"),  # same keyword, other country: separate entry
]


def test_keyword_ranks_movement_and_order() -> None:
    ranks = keyword_ranks(ROWS, "etravelsim.com")
    by = {(k.keyword, k.country): k for k in ranks}
    assert (by["europe esim", "US"].change, by["europe esim", "US"].movement) == (2, "up")
    assert (by["japan esim", "US"].change, by["japan esim", "US"].movement) == (-5, "down")
    assert by["usa esim", "US"].movement == "new" and by["usa esim", "US"].change is None
    assert by["uk esim", "US"].movement == "lost" and by["uk esim", "US"].best_rank == 12
    assert by["thailand esim", "US"].movement == "first" and by["thailand esim", "US"].rank is None
    assert by["europe esim", "GB"].movement == "first"
    # Competitors leave out the brand's own domain and subdomains; at most five.
    assert by["europe esim", "US"].competitors == [
        "airalo.com",
        "holafly.com",
        "saily.com",
        "nomad.com",
        "x.com",
    ]
    assert by["europe esim", "US"].history == [(D1, 5), (D2, 3)]
    # Best positions first; not-ranking keywords last.
    assert [(k.keyword, k.rank) for k in ranks][:4] == [
        ("europe esim", 3),
        ("europe esim", 7),
        ("japan esim", 9),
        ("usa esim", 15),
    ]
    assert [k.rank for k in ranks][-2:] == [None, None]
    s = summary(ranks)
    assert s == {
        "tracked": 6,
        "not_ranking": 2,
        "top_3": 1,
        "top_10": 3,
        "top_20": 4,
        "up": 1,
        "down": 1,
        "new": 1,
        "lost": 1,
    }


def test_data_status() -> None:
    now = datetime(2026, 12, 12, 12, tzinfo=UTC)
    assert data_status(None, now) == "unavailable"
    assert data_status(now - timedelta(hours=20), now) == "live"
    assert data_status(now - timedelta(days=3), now) == "cached"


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


def test_rankings_api(db_ready: None) -> None:
    today = datetime.now(UTC).date()
    rows = [row("europe esim", today - timedelta(days=1), 5), row("europe esim", today, 3)]
    app.dependency_overrides[get_mart_reader] = lambda: StaticMartReader([], ranks={"etravelsim": rows})
    with psycopg.connect(DB, autocommit=True) as c:
        ids = {slug: i for slug, i in c.execute("select slug, id from brands")}
        c.execute("delete from integration_connections where integration_key = 'dataforseo'")
        c.execute(
            "insert into integration_connections (id, brand_id, integration_key, external_account_id, display_name,"
            " status, automation_level, secret_ref, scopes_granted, sync_frequency_minutes, cursor, config)"
            " values (%s, %s, 'dataforseo', 'etravelsim.com', 'Rank', 'connected', 1, 'env:X', '{}', 1440,"
            " '{}'::jsonb, '{}'::jsonb)",
            (uuid.uuid4(), ids["etravelsim"]),
        )
    o = login("owner@matrix.in")
    body = o.get("/api/v1/rankings").json()
    by = {b["brand"]: b for b in body["brands"]}
    et = by["etravelsim"]
    assert et["tracking"] and et["domain"] == "etravelsim.com"
    assert et["keywords"][0]["rank"] == 3 and et["keywords"][0]["change"] == 2
    assert et["keywords"][0]["movement"] == "up" and len(et["keywords"][0]["history"]) == 2
    assert et["summary"]["top_3"] == 1
    m = by["matrix"]
    assert not m["tracking"] and m["keywords"] == [] and m["data_status"] == "unavailable"
    assert o.get(f"/api/v1/rankings?brand_id={ids['matrix']}").json()["brands"][0]["brand"] == "matrix"
    # A brand the user has no access to is refused.
    assert o.get(f"/api/v1/rankings?brand_id={uuid.uuid4()}").status_code in (403, 404)
