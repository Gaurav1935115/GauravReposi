"""AI answers (prompt tracking) API and run against real Postgres, with a fake DataForSEO client."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from mos.ai_visibility.service import run_answers
from mos.api.main import app
from mos.api.routes import ai_visibility as routes
from mos.connectors.dataforseo.client import DataForSEOAuthError, DataForSEOError
from mos.db import SessionLocal
from mos.metrics.warehouse import StaticMartReader, get_mart_reader
from tests.test_knowledge_api import brand_ids, csrf, grant, login

DB = "postgresql://mos:mos@localhost:5432/mos"


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    conn.execute("truncate ai_answers, ai_answer_runs, ai_prompts, ai_visibility_settings cascade")
    yield
    conn.close()


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    calls: list[tuple[Any, ...]] = []
    monkeypatch.setattr(routes, "enqueue", lambda *a: calls.append(a))
    return calls


@dataclass
class Usage:
    cost_usd: Decimal = Decimal(0)


class FakeClient:
    """Answers by platform; an Exception in the list is raised instead."""

    def __init__(self, answers: dict[str, list[Any]], cost: str = "0.03") -> None:
        self.answers, self.cost, self.calls = answers, Decimal(cost), []  # type: ignore[var-annotated]
        self.usage = Usage()

    async def llm_response(self, *, platform: str, model: str, prompt: str, country: str | None,
                           max_output_tokens: int = 2048) -> dict[str, Any]:  # fmt: skip
        self.calls.append((platform, model, prompt, country))
        self.usage.cost_usd += self.cost
        a = self.answers[platform].pop(0)
        if isinstance(a, Exception):
            raise a
        text, urls = a
        return {
            "model_name": model + "-dated",
            "items": [{"sections": [{"text": text, "annotations": [{"url": u, "title": ""} for u in urls]}]}],
        }


async def run(rid: str, client: FakeClient) -> dict[str, Any]:
    async with SessionLocal() as db:
        return await run_answers(db, client, uuid.UUID(rid))


async def test_prompts_run_and_results(queued: list[tuple[Any, ...]]) -> None:
    ids = brand_ids()
    et = ids["etravelsim"]
    o = login("owner@matrix.in")
    # No prompts yet: nothing to run.
    assert o.post("/api/v1/ai-visibility/runs", headers=csrf(o), json={"brand_id": et}).status_code == 409
    r = o.post("/api/v1/ai-visibility/prompts", headers=csrf(o), json={
        "brand_id": et, "texts": ["best eSIM for Japan", "  best  esim for japan ", "hi", "cheap eSIM USA"]})  # fmt: skip
    assert r.status_code == 201 and [p["text"] for p in r.json()] == ["best eSIM for Japan", "cheap eSIM USA"]
    p1, p2 = (p["id"] for p in r.json())

    a = o.get(f"/api/v1/ai-visibility/answers?brand_id={et}").json()
    assert a["settings"]["engines"] == ["chatgpt", "gemini", "perplexity"]
    assert a["settings"]["country"] == "US" and a["can_manage"] and a["can_edit"]
    assert any(c["name"] == "Airalo" for c in a["settings"]["competitors"])
    assert a["summary"] == [] and a["running"] is False and len(a["results"]) == 2

    # Narrow to two assistants for this test.
    s = a["settings"] | {"brand_id": et, "engines": ["chatgpt", "perplexity"], "brand_terms": ["eTravel Sim"]}
    assert o.put("/api/v1/ai-visibility/settings", headers=csrf(o), json=s).status_code == 200

    r = o.post("/api/v1/ai-visibility/runs", headers=csrf(o), json={"brand_id": et})
    assert r.status_code == 202 and queued == [("mos.worker.tasks.ai_answers_run", r.json()["id"])]
    rid = r.json()["id"]
    assert o.post("/api/v1/ai-visibility/runs", headers=csrf(o), json={"brand_id": et}).status_code == 409

    client = FakeClient({
        "chat_gpt": [("Airalo and ETravelSim both work in Japan.", ["https://www.etravelsim.com/japan"]),
                     ("Holafly is popular for the USA.", ["https://holafly.com/usa"])],
        "perplexity": [DataForSEOError("Task timed out"), ("Try eTravel Sim or Saily.", [])],
    })  # fmt: skip
    out = await run(rid, client)
    assert out["status"] == "done" and (out["done"], out["errors"]) == (4, 1)
    assert Decimal(out["cost_usd"]) == Decimal("0.12")
    assert {c[3] for c in client.calls} == {"US"} and client.calls[0][:2] == ("chat_gpt", "gpt-4.1-mini")

    a = o.get(f"/api/v1/ai-visibility/answers?brand_id={et}").json()
    grid = {x["prompt_id"]: x["engines"] for x in a["results"]}
    assert grid[p1]["chatgpt"]["mentioned"] and grid[p1]["chatgpt"]["position"] == 2
    assert grid[p1]["perplexity"]["error"] == "Task timed out"
    assert not grid[p2]["chatgpt"]["mentioned"] and grid[p2]["perplexity"]["position"] == 1
    summ = {x["engine"]: x for x in a["summary"]}
    assert summ["chatgpt"]["answers"] == 2 and summ["chatgpt"]["cited"] == 1
    assert summ["perplexity"]["answers"] == 1 and summ["perplexity"]["mention_rate"] == 1.0
    voice = {v["name"]: v for v in a["share_of_voice"]}
    assert voice["ETravelSim"]["answers"] == 2 and voice["ETravelSim"]["is_brand"]
    assert voice["Airalo"]["first"] == 1
    doms = {d["domain"]: d for d in a["cited_domains"]}
    assert doms["etravelsim.com"]["is_brand"] and doms["holafly.com"]["competitor"] == "Holafly"
    assert a["runs"][0]["status"] == "done" and a["runs"][0]["mention_rate"] == 2 / 3
    assert Decimal(a["month_spend_usd"]) == Decimal("0.12")

    detail = o.get(f"/api/v1/ai-visibility/answers/{grid[p1]['chatgpt']['answer_id']}").json()
    assert detail["model"] == "gpt-4.1-mini-dated" and detail["citations"][0]["domain"] == "etravelsim.com"
    assert detail["brands_in_order"] == ["Airalo", "ETravelSim"] and Decimal(detail["cost_usd"]) == Decimal(
        "0.03"
    )

    # Pausing a prompt keeps its last answers on show but leaves it out of the next run.
    assert o.patch(f"/api/v1/ai-visibility/prompts/{p2}", headers=csrf(o),
                   json={"active": False}).json()["active"] is False  # fmt: skip
    rid2 = o.post("/api/v1/ai-visibility/runs", headers=csrf(o), json={"brand_id": et}).json()["id"]
    client2 = FakeClient({"chat_gpt": [DataForSEOAuthError("bad login")], "perplexity": []})
    out = await run(rid2, client2)
    assert out["status"] == "stopped" and out["done"] == 1 and len(client2.calls) == 1
    a = o.get(f"/api/v1/ai-visibility/answers?brand_id={et}").json()
    assert a["runs"][0]["message"] == "DataForSEO rejected the login or password."
    assert len(a["results"]) == 2  # the paused prompt still shows its earlier answers


async def test_budget_stops_the_run(queued: list[tuple[Any, ...]]) -> None:
    et = brand_ids()["etravelsim"]
    o = login("owner@matrix.in")
    o.post(
        "/api/v1/ai-visibility/prompts", headers=csrf(o), json={"brand_id": et, "texts": ["a b c", "d e f"]}
    )
    s = o.get(f"/api/v1/ai-visibility/answers?brand_id={et}").json()["settings"]
    # The second answer's estimate (0.05) on top of the first's cost (0.03) is over 0.07.
    s |= {"brand_id": et, "engines": ["chatgpt"], "monthly_budget_usd": "0.07"}
    assert o.put("/api/v1/ai-visibility/settings", headers=csrf(o), json=s).status_code == 200
    rid = o.post("/api/v1/ai-visibility/runs", headers=csrf(o), json={"brand_id": et}).json()["id"]
    client = FakeClient({"chat_gpt": [("x", []), ("y", [])]})
    out = await run(rid, client)
    assert out["status"] == "stopped" and out["done"] == 1 and len(client.calls) == 1
    a = o.get(f"/api/v1/ai-visibility/answers?brand_id={et}").json()
    assert "budget" in a["runs"][0]["message"]
    s["monthly_budget_usd"] = "0.03"
    o.put("/api/v1/ai-visibility/settings", headers=csrf(o), json=s)
    r = o.post("/api/v1/ai-visibility/runs", headers=csrf(o), json={"brand_id": et})
    assert r.status_code == 409 and "budget" in r.json()["detail"]


def test_permissions_isolation_and_ideas(queued: list[tuple[Any, ...]]) -> None:
    ids = brand_ids()
    et = ids["etravelsim"]
    o = login("owner@matrix.in")
    grant(o, "writer@matrix.in", et, ["editor"])
    grant(o, "viewer@matrix.in", et, ["viewer"])
    grant(o, "mx@matrix.in", ids["matrix"], ["marketing_manager"])
    w = login("writer@matrix.in")
    r = w.post("/api/v1/ai-visibility/prompts", headers=csrf(w), json={"brand_id": et, "texts": ["a b c"]})
    assert r.status_code == 201
    pid = r.json()[0]["id"]
    a = w.get(f"/api/v1/ai-visibility/answers?brand_id={et}").json()
    assert a["can_edit"] and not a["can_manage"]
    assert w.post("/api/v1/ai-visibility/runs", headers=csrf(w), json={"brand_id": et}).status_code == 403
    s = a["settings"] | {"brand_id": et}
    assert w.put("/api/v1/ai-visibility/settings", headers=csrf(w), json=s).status_code == 403

    v = login("viewer@matrix.in")
    assert v.get(f"/api/v1/ai-visibility/answers?brand_id={et}").status_code == 200
    assert v.post("/api/v1/ai-visibility/prompts", headers=csrf(v),
                  json={"brand_id": et, "texts": ["x y z"]}).status_code == 403  # fmt: skip
    assert v.patch(f"/api/v1/ai-visibility/prompts/{pid}", headers=csrf(v),
                   json={"active": False}).status_code == 403  # fmt: skip

    m = login("mx@matrix.in")
    assert m.get(f"/api/v1/ai-visibility/answers?brand_id={et}").status_code == 404
    assert m.patch(f"/api/v1/ai-visibility/prompts/{pid}", headers=csrf(m),
                   json={"active": False}).status_code == 404  # fmt: skip
    mx = m.get(f"/api/v1/ai-visibility/answers?brand_id={ids['matrix']}").json()
    assert mx["results"] == [] and mx["settings"]["country"] == "IN"
    assert any(c["name"] == "T-Sim" for c in mx["settings"]["competitors"])

    queries = [
        {"key": "best esim for japan", "clicks": 3, "impressions": 900, "position": 8.0, "prev_clicks": 1,
         "prev_impressions": 500, "prev_position": 9.0, "top_page": None},
        {"key": "a b c", "clicks": 1, "impressions": 800, "position": 8.0, "prev_clicks": 1,
         "prev_impressions": 500, "prev_position": 9.0, "top_page": None},
        {"key": "esim", "clicks": 30, "impressions": 9000, "position": 3.0, "prev_clicks": 1,
         "prev_impressions": 500, "prev_position": 9.0, "top_page": None},
    ]  # fmt: skip
    app.dependency_overrides[get_mart_reader] = lambda: StaticMartReader(
        [], breakdowns={("etravelsim", "query"): queries}
    )
    try:
        ideas = o.get(f"/api/v1/ai-visibility/prompt-ideas?brand_id={et}").json()
    finally:
        app.dependency_overrides.pop(get_mart_reader, None)
    assert [i["text"] for i in ideas] == ["best esim for japan"]
