"""AI referral traffic: engine classification (Python and SQL agree) and the API."""

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.metrics.ai_traffic import AI_ENGINES, engine, engine_sql
from mos.metrics.warehouse import GA4_SQL, StaticMartReader, get_mart_reader
from tests.test_website import day, db_ready, part  # noqa: F401 - db_ready is a fixture


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("chatgpt.com", "ChatGPT"),
        ("ChatGPT", "ChatGPT"),
        ("openai", "ChatGPT"),
        ("chatgpt.c", "ChatGPT"),
        ("perplexity.ai", "Perplexity"),
        ("gemini.google.com", "Gemini"),
        ("copilot.microsoft.com", "Copilot"),
        ("claude.ai", "Claude"),
        ("l.meta.ai", "Meta AI"),
        ("chat.deepseek.com", "DeepSeek"),
        ("grok.com", "Grok"),
        ("chat.mistral.ai", "Mistral"),
        ("you.com", "You.com"),
        ("google", None),
        ("(direct)", None),
        ("facebook.com", None),
        ("youtube.com", None),
        ("metaai-fans.com", None),
        (None, None),
    ],
)
def test_engine(source: str | None, expected: str | None) -> None:
    assert engine(source) == expected


def test_engine_sql_uses_every_pattern_and_views_are_filtered() -> None:
    sql = engine_sql()
    assert all(f"r'{p}'" in sql and f"'{n}'" in sql for n, p in AI_ENGINES)
    for kind in ("ai_daily", "ai_totals", "ai_engines", "ai_landing_pages", "ai_countries", "ai_devices"):
        assert (
            "is not null" in GA4_SQL[kind] and "$ai" not in GA4_SQL[kind] and "$filter" not in GA4_SQL[kind]
        )
    assert "$filter" not in GA4_SQL["channels"] and "regexp_contains" not in GA4_SQL["channels"]


def test_ai_traffic_api(db_ready: None) -> None:  # noqa: F811
    yesterday = datetime.now(ZoneInfo("Asia/Kolkata")).date() - timedelta(days=1)
    site_days = [day(yesterday - timedelta(days=i)) for i in range(14)]
    ai_days = [day(yesterday - timedelta(days=i), 100) for i in range(14) if i != 2]  # one day without AI
    reader = StaticMartReader(
        [],
        web={
            ("etravelsim", "daily"): site_days,
            ("etravelsim", "totals"): [part("all", 7000, 6000, transactions=70)],
            ("etravelsim", "ai_totals"): [part("all", 700, 300, transactions=35, revenue=900)],
            ("etravelsim", "ai_daily"): ai_days,
            ("etravelsim", "ai_engines"): [part("ChatGPT", 650, 280), part("Gemini", 50, 20)],
            ("etravelsim", "ai_landing_pages"): [part("etravelsim.com/products/japan-esim", 300, 100)],
        },
    )
    app.dependency_overrides[get_mart_reader] = lambda: reader
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": "owner@matrix.in"}).status_code == 200
    body = c.get("/api/v1/ai-visibility/traffic?days=7").json()
    assert body["engines_tracked"][0] == "ChatGPT"
    by = {b["brand"]: b for b in body["brands"]}
    et = by["etravelsim"]
    assert et["compared"] and et["currency"] == "USD"
    t = {x["key"]: x for x in et["totals"]}
    assert t["sessions"]["current"] == 700 and t["sessions"]["previous"] == 300
    assert et["share_of_sessions"] == pytest.approx(0.1) and et["prev_share_of_sessions"] == pytest.approx(
        0.05
    )
    assert et["site_conversion_rate"] == pytest.approx(0.01)
    assert [d["sessions"] for d in et["daily"]][-3] == 0  # a loaded day with no AI sessions is zero
    assert et["engines"][0]["key"] == "ChatGPT" and et["engines"][0]["share"] == pytest.approx(650 / 700)
    assert et["landing_pages_total"] == 1 and et["countries"] == []
    m = by["matrix"]
    assert m["totals"] == [] and m["data_status"] == "unavailable" and m["share_of_sessions"] is None
    assert c.get(f"/api/v1/ai-visibility/traffic?brand_id={uuid.uuid4()}").status_code in (403, 404)
