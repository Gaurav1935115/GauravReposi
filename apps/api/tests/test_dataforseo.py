import json
from datetime import date
from decimal import Decimal
from typing import Any

import httpx
import pytest

from mos.connectors.base import ConnectionStatus
from mos.connectors.dataforseo.client import DataForSEOAuthError, DataForSEOClient, DataForSEOError
from mos.connectors.dataforseo.connector import DataForSEOConnector, match, normalise_keywords

DAY = date(2026, 12, 12)
KWS = normalise_keywords(
    [
        {"keyword": "Europe  eSIM", "country": "us"},
        {"keyword": "europe esim", "country": "GB", "device": "mobile"},
        {"keyword": "japan esim", "country": "IN"},
    ]
)


def serp(keyword: str, domains: list[str], cost: float = 0.004) -> dict[str, Any]:
    items = [{"type": "paid", "rank_group": 1, "rank_absolute": 1, "domain": "ads.example.com"}] + [
        {"type": "organic", "rank_group": i + 1, "rank_absolute": i + 2, "domain": d, "url": f"https://{d}/x"}
        for i, d in enumerate(domains)
    ]
    result = {
        "keyword": keyword,
        "datetime": "2026-12-12 03:00:00 +00:00",
        "se_results_count": 1000,
        "items": items,
    }
    task = {"status_code": 20000, "status_message": "Ok.", "cost": cost, "result": [result]}
    return {"status_code": 20000, "status_message": "Ok.", "cost": cost, "tasks": [task]}


class Api:
    def __init__(self) -> None:
        self.bodies: list[list[dict[str, Any]]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"].startswith("Basic ")
        if req.url.path.endswith("/appendix/user_data"):
            return httpx.Response(200, json={"status_code": 20000, "tasks": []})
        body = json.loads(req.content)
        self.bodies.append(body)
        kw = body[0]["keyword"]
        return httpx.Response(200, json=serp(kw, ["airalo.com", "www.etravelsim.com", "holafly.com"]))


def connector(api: Any, **kw: Any) -> DataForSEOConnector:
    client = DataForSEOClient("login", "pw", transport=httpx.MockTransport(api), backoff_seconds=0)
    return DataForSEOConnector(client, target_domain="etravelsim.com", keywords=KWS, today=DAY, **kw)


def test_normalise_keywords() -> None:
    assert [k["keyword"] for k in KWS] == ["europe esim", "europe esim", "japan esim"]
    assert KWS[0] == {"keyword": "europe esim", "country": "US", "device": "desktop", "language": "en"}
    assert len(normalise_keywords([{"keyword": "a b", "country": "US"}] * 3)) == 1
    assert normalise_keywords([{"keyword": "esim türkei", "country": "DE"}])[0]["language"] == "de"
    for bad in ([], [{"keyword": "x", "country": "US"}], [{"keyword": "abc", "country": "ZZ"}]):
        with pytest.raises(ValueError):
            normalise_keywords(bad)


def test_domain_match() -> None:
    assert match("www.etravelsim.com", "etravelsim.com") and match("shop.etravelsim.com", "etravelsim.com")
    assert not match("notetravelsim.com", "etravelsim.com")


async def test_sync_records_rank_competitors_and_cost() -> None:
    api = Api()
    c = connector(api)
    batches = [b async for b in c.incremental_sync(None)]
    assert len(batches) == 1 and batches[0].stream == "serp_rank_daily"
    rows = batches[0].rows
    assert len(rows) == 3 and c.validate(batches[0]).ok
    r = rows[0]
    assert (r["rank_group"], r["rank_absolute"], r["url"]) == (2, 3, "https://www.etravelsim.com/x")
    assert r["top_domains"] == ["airalo.com", "www.etravelsim.com", "holafly.com"]
    assert r["location_code"] == 2840 and r["id"] == "2026-12-12:US:desktop:europe esim"
    assert api.bodies[0][0]["resolve_poisoned_results"] is False and api.bodies[0][0]["depth"] == 20
    assert api.bodies[0][0]["resolve_goto_urls"] is True
    assert batches[0].cursor == {"loaded_through": "2026-12-12"}
    assert c.client.usage.cost_usd == Decimal("0.012") and c.client.usage.calls == 3
    # Same day again: nothing is fetched.
    assert [b async for b in c.incremental_sync(batches[0].cursor)] == []
    assert len(api.bodies) == 3


async def test_progress_is_reported_per_keyword() -> None:
    seen: list[tuple[int, int]] = []

    async def hook(done: int, total: int) -> None:
        seen.append((done, total))

    c = connector(Api())
    c.progress_hook = hook
    [_ async for _ in c.incremental_sync(None)]
    assert seen == [(0, 3), (1, 3), (2, 3), (3, 3)]


async def test_unresolved_google_redirects_make_the_rank_unknown() -> None:
    def api(req: httpx.Request) -> httpx.Response:
        body = serp("x", ["google.com", "google.com"])
        for item in body["tasks"][0]["result"][0]["items"][1:]:
            item["url"] = "https://google.com/goto?url=abc"
        return httpx.Response(200, json=body)

    c = connector(api)
    [batch] = [b async for b in c.incremental_sync(None)]
    assert batch.rows[0]["unresolved_results"] == 2 and batch.rows[0]["rank_group"] is None
    result = c.validate(batch)
    # Never recorded as "not ranking": the destinations of those results are unknown.
    assert result.valid_rows == [] and "unresolved Google redirect" in result.rejected[0][1]


async def test_not_found_is_null_rank() -> None:
    def api(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=serp("x", ["airalo.com"]))

    rows = [b async for b in connector(api).incremental_sync(None)][0].rows
    assert rows[0]["rank_group"] is None and rows[0]["url"] is None


async def test_budget_stops_before_exceeding_cap() -> None:
    api = Api()
    # 0.004 already spent this month + 0.004 per call against a 0.01 cap: only one more call fits.
    c = connector(api, monthly_budget_usd=Decimal("0.012"), month_spent_usd=Decimal("0.004"))
    [batch] = [b async for b in c.incremental_sync(None)]
    assert len(batch.rows) == 2 and len(api.bodies) == 2
    assert batch.cursor["budget_stopped"] == {"date": "2026-12-12", "checked": 2, "of": 3}
    assert c.spent() == Decimal("0.012")


async def test_credentials_are_stripped() -> None:
    seen: list[str] = []

    def api(req: httpx.Request) -> httpx.Response:
        seen.append(req.headers["authorization"])
        return httpx.Response(200, json={"status_code": 20000, "tasks": []})

    client = DataForSEOClient("login\n", " pw\n", transport=httpx.MockTransport(api))
    await client.user_data()
    assert seen == [httpx.BasicAuth("login", "pw")._auth_header]


async def test_auth_and_api_errors() -> None:
    def unauthorised(req: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    def bad_status(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"status_code": 40200, "status_message": "Payment required", "cost": 0}
        )

    assert await connector(unauthorised).test_connection() == ConnectionStatus.ERROR
    assert await connector(Api()).test_connection() == ConnectionStatus.CONNECTED
    with pytest.raises(DataForSEOAuthError):
        [b async for b in connector(unauthorised).incremental_sync(None)]
    with pytest.raises(DataForSEOError):
        [b async for b in connector(bad_status).incremental_sync(None)]


async def test_llm_response_request_shape_and_cost() -> None:
    bodies: list[tuple[str, dict[str, Any]]] = []

    def api(req: httpx.Request) -> httpx.Response:
        bodies.append((req.url.path, json.loads(req.content)[0]))
        result = {"model_name": "sonar", "items": [{"sections": [{"text": "Hi", "annotations": []}]}]}
        task = {"status_code": 20000, "cost": 0.007, "result": [result]}
        return httpx.Response(200, json={"status_code": 20000, "cost": 0.007, "tasks": [task]})

    client = DataForSEOClient("login", "pw", transport=httpx.MockTransport(api), backoff_seconds=0)
    r = await client.llm_response(platform="perplexity", model="sonar", prompt="x" * 600, country="US")
    assert r["model_name"] == "sonar" and client.usage.cost_usd == Decimal("0.007")
    await client.llm_response(platform="chat_gpt", model="gpt-4.1-mini", prompt="best esim", country="IN")
    await client.llm_response(platform="gemini", model="gemini-2.5-flash", prompt="best esim", country="IN")
    (p1, b1), (p2, b2), (p3, b3) = bodies
    assert p1.endswith("/ai_optimization/perplexity/llm_responses/live") and len(b1["user_prompt"]) == 500
    assert "web_search" not in b1 and b1["web_search_country_iso_code"] == "US"
    assert b2["web_search"] is True and b2["web_search_country_iso_code"] == "IN"
    assert b3["web_search"] is True and "web_search_country_iso_code" not in b3
