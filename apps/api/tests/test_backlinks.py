"""Backlink Intelligence: analysis, a check run with a fake DataForSEO client, and the API."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import psycopg
import pytest

from mos.api.routes import backlinks as routes
from mos.backlinks import analysis as bl
from mos.backlinks.service import run_backlinks
from mos.connectors.dataforseo.client import DataForSEOAuthError, DataForSEOClient, DataForSEOError
from mos.db import SessionLocal
from tests.test_knowledge_api import brand_ids, csrf, grant, login

DB = "postgresql://mos:mos@localhost:5432/mos"
NOW = datetime.now(UTC)


def ts(days_ago: int) -> str:
    return (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S +00:00")


def inter(
    domain: str, backlinks: int, attrs: dict[str, int] | None = None, days: int = 100
) -> dict[str, Any]:
    return {"domain_intersection": {"1": {"target": domain, "rank": 100, "backlinks": backlinks,
            "first_seen": ts(days), "referring_links_attributes": attrs or {}}}, "summary": {}}  # fmt: skip


# ---- analysis ----------------------------------------------------------------------------------


def test_clean_domain_profile_and_rows() -> None:
    assert bl.clean_domain(" https://www.Airalo.com/en/ ") == "airalo.com"
    p = bl.profile({"rank": 261, "backlinks": 7437, "referring_domains": 561, "backlinks_spam_score": 5})
    assert p["rank"] == 261 and p["referring_domains"] == 561 and p["spam_score"] == 5
    assert p["broken_backlinks"] is None
    d = bl.ref_domain({"domain": "www.Blog.com", "rank": 46, "backlinks": 12, "first_seen": ts(2),
                       "lost_date": None, "backlinks_spam_score": 60,
                       "referring_links_attributes": {"nofollow": 3, "sponsored": 1}}, "live")  # fmt: skip
    assert d["domain"] == "blog.com" and d["nofollow"] == 3 and d["sponsored"] == 1
    assert d["first_seen"] is not None and d["lost_date"] is None
    assert bl.ref_domain({"domain": "x.com", "first_seen": "garbage"}, "live")["first_seen"] is None
    a = bl.anchor({"anchor": "eSIM", "backlinks": 4, "referring_domains": 2})
    assert a == {"anchor": "eSIM", "backlinks": 4, "referring_domains": 2, "nofollow": 0, "first_seen": None}
    assert bl.estimate(1000) == Decimal("0.05")


def test_merge_gaps_scores_and_order() -> None:
    per = [
        ("Airalo", [inter("esimcompare.co", 4883, {"nofollow": 2630, "sponsored": 525}), inter("blog.io", 3),
                    inter("www.holafly.com", 9), inter("shop.etravelsim.com", 2)]),
        ("Holafly", [inter("esimcompare.co", 1221, {"sponsored": 512}, days=10), inter("spam.biz", 50)]),
    ]  # fmt: skip
    gaps = bl.merge_gaps(per, "etravelsim.com", ["airalo.com", "holafly.com"])
    assert set(gaps) == {"esimcompare.co", "blog.io", "spam.biz"}
    g = gaps["esimcompare.co"]
    assert g.competitors == ["Airalo", "Holafly"] and g.competitor_count == 2
    assert (g.backlinks, g.nofollow, g.sponsored) == (6104, 2630, 1037)
    assert g.first_seen is not None and (NOW - g.first_seen).days >= 99
    ranks = bl.by_target({"items": [{"target": "esimcompare.co", "rank": 361}, {"target": "blog.io", "rank": 500},
                                    {"target": "spam.biz", "rank": 900}]}, "rank")  # fmt: skip
    spam = bl.by_target({"items": [{"target": "spam.biz", "spam_score": 80}, {"target": "blog.io", "spam_score": 2}]},
                        "spam_score")  # fmt: skip
    bl.apply_scores(gaps, ranks, spam)
    ordered = sorted(gaps.values(), key=bl.gap_order)
    # Two competitors first, then higher rank; likely spam last whatever its rank.
    assert [x.domain for x in ordered] == ["esimcompare.co", "blog.io", "spam.biz"]
    assert bl.likely_spam(30) and not bl.likely_spam(29) and not bl.likely_spam(None)


def test_recent_new_and_lost() -> None:
    rows = [
        {"domain": "a.com", "status": "live", "first_seen": NOW - timedelta(days=3), "lost_date": None},
        {"domain": "b.com", "status": "live", "first_seen": NOW - timedelta(days=90), "lost_date": None},
        {"domain": "c.com", "status": "lost", "first_seen": NOW - timedelta(days=200), "lost_date": NOW - timedelta(days=5)},
        {"domain": "d.com", "status": "lost", "first_seen": None, "lost_date": NOW - timedelta(days=60)},
    ]  # fmt: skip
    r = bl.recent(rows, NOW)
    assert [x["domain"] for x in r["new"]] == ["a.com"] and [x["domain"] for x in r["lost"]] == ["c.com"]


async def test_client_backlinks_errors() -> None:
    def api(req: httpx.Request) -> httpx.Response:
        code = 40204 if "summary" in req.url.path else 20000
        task = {"status_code": code, "status_message": "Access denied", "cost": 0, "result": [{"items": []}]}
        return httpx.Response(200, json={"status_code": 20000, "cost": 0.02, "tasks": [task]})

    c = DataForSEOClient("l", "p", transport=httpx.MockTransport(api), backoff_seconds=0)
    with pytest.raises(DataForSEOError, match="isn't active"):
        await c.backlinks("summary", {"target": "x.com"})
    assert (await c.backlinks("anchors", {"target": "x.com"})) == {"items": []}
    assert c.usage.cost_usd == Decimal("0.04")


# ---- run + API (Postgres) -------------------------------------------------------------------


@pytest.fixture
def clean_db() -> Iterator[None]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    conn.execute("truncate backlink_runs, backlink_settings cascade")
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
    def __init__(self, fail: dict[str, Exception] | None = None) -> None:
        self.usage, self.calls, self.fail = Usage(), [], fail or {}  # type: ignore[var-annotated]

    async def backlinks(self, endpoint: str, task: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((endpoint, task))
        self.usage.cost_usd += Decimal("0.02")
        key = f"{endpoint}:{task.get('target') or task.get('targets')}"
        for k, e in self.fail.items():
            if key.startswith(k):
                raise e
        if endpoint == "summary":
            n = {"etravelsim.com": 561, "airalo.com": 9000}.get(task["target"], 100)
            return {"rank": n // 10, "backlinks": n * 10, "referring_domains": n, "backlinks_spam_score": 4}
        if endpoint == "referring_domains":
            if task.get("backlinks_status_type") == "lost":
                return {
                    "items": [{"domain": "gone.com", "rank": 50, "lost_date": ts(4), "first_seen": ts(300)}]
                }
            return {"items": [{"domain": "esimforjapan.com", "rank": 46, "backlinks": 12, "first_seen": ts(1)},
                              {"domain": "old.org", "rank": 300, "backlinks": 2, "first_seen": ts(400),
                               "backlinks_spam_score": 70}]}  # fmt: skip
        if endpoint == "anchors":
            return {"items": [{"anchor": "etravelsim", "backlinks": 40, "referring_domains": 30},
                              {"anchor": "<script>x</script>", "backlinks": 1, "referring_domains": 1}]}  # fmt: skip
        if endpoint == "domain_intersection":
            t = task["targets"]["1"]
            assert task["exclude_targets"] == ["etravelsim.com"]
            return {"items": [inter("esimcompare.co", 50), inter(f"only-{t}", 5)]}
        if endpoint == "bulk_ranks":
            return {"items": [{"target": t, "rank": 200} for t in task["targets"]]}
        if endpoint == "bulk_spam_score":
            return {"items": [{"target": "only-airalo.com", "spam_score": 90}]}
        raise AssertionError(endpoint)


async def run(rid: str, client: FakeClient) -> dict[str, Any]:
    async with SessionLocal() as db:
        return await run_backlinks(db, client, uuid.UUID(rid))


async def test_check_and_api(clean_db: None, queued: list[tuple[Any, ...]]) -> None:
    ids = brand_ids()
    et = ids["etravelsim"]
    o = login("owner@matrix.in")
    a = o.get(f"/api/v1/backlinks?brand_id={et}").json()
    assert a["data_status"] == "unavailable" and a["profiles"] == [] and a["can_manage"]
    assert [c["name"] for c in a["settings"]["competitors"]][:2] == ["Airalo", "Holafly"]
    s = {"brand_id": et, "monthly_budget_usd": "10", "weekly": True, "competitors": [
        {"name": "Airalo", "domain": "https://www.airalo.com/"}, {"name": "Holafly", "domain": "holafly.com"},
        {"name": "Dup", "domain": "airalo.com"}, {"name": "Us", "domain": "etravelsim.com"}]}  # fmt: skip
    r = o.put("/api/v1/backlinks/settings", headers=csrf(o), json=s)
    assert [c["domain"] for c in r.json()["competitors"]] == ["airalo.com", "holafly.com"]

    rid = o.post("/api/v1/backlinks/runs", headers=csrf(o), json={"brand_id": et}).json()["id"]
    assert queued == [("mos.worker.tasks.backlinks_run", rid)]
    assert o.post("/api/v1/backlinks/runs", headers=csrf(o), json={"brand_id": et}).status_code == 409
    client = FakeClient({"summary:holafly.com": DataForSEOError("timeout")})
    out = await run(rid, client)
    assert out["status"] == "done" and out["errors"] == 1 and out["done"] == 10
    assert [c[0] for c in client.calls].count("domain_intersection") == 2

    a = o.get(f"/api/v1/backlinks?brand_id={et}").json()
    assert a["data_status"] == "cached" and a["running"] is False
    assert [(p["name"], p["referring_domains"]) for p in a["profiles"]] == [
        ("ETravelSim", 561), ("Airalo", 9000), ("Holafly", None)]  # fmt: skip
    assert a["profiles"][2]["error"]
    assert [d["domain"] for d in a["new_domains"]] == ["esimforjapan.com"]
    assert [d["domain"] for d in a["lost_domains"]] == ["gone.com"]
    assert next(d for d in a["domains"] if d["domain"] == "old.org")["likely_spam"] is True
    assert a["anchors"][1]["anchor"] == "<script>x</script>"  # stored as data; the page escapes it
    gaps = {g["domain"]: g for g in a["gaps"]}
    assert gaps["esimcompare.co"]["competitors"] == ["Airalo", "Holafly"]
    assert a["gaps"][0]["domain"] == "esimcompare.co" and a["gaps"][-1]["domain"] == "only-airalo.com"
    assert gaps["only-airalo.com"]["likely_spam"] and a["gaps_total"] == 3
    assert Decimal(a["month_spend_usd"]) == Decimal("0.20") and len(a["history"]) == 1

    # A second check: previous values come along for the change column.
    rid2 = o.post("/api/v1/backlinks/runs", headers=csrf(o), json={"brand_id": et}).json()["id"]
    assert (await run(rid2, FakeClient()))["status"] == "done"
    a = o.get(f"/api/v1/backlinks?brand_id={et}").json()
    assert a["profiles"][0]["prev_referring_domains"] == 561 and len(a["history"]) == 2


async def test_stops_on_activation_auth_and_budget(clean_db: None, queued: list[tuple[Any, ...]]) -> None:
    et = brand_ids()["etravelsim"]
    o = login("owner@matrix.in")
    rid = o.post("/api/v1/backlinks/runs", headers=csrf(o), json={"brand_id": et}).json()["id"]
    c = FakeClient({"summary:etravelsim.com": DataForSEOError(
        "Backlinks API isn't active on this DataForSEO account (Plans and Subscriptions)")})  # fmt: skip
    out = await run(rid, c)
    assert out["status"] == "stopped" and len(c.calls) == 1
    assert "isn't active" in o.get(f"/api/v1/backlinks?brand_id={et}").json()["runs"][0]["message"]

    rid = o.post("/api/v1/backlinks/runs", headers=csrf(o), json={"brand_id": et}).json()["id"]
    c = FakeClient({"referring_domains": DataForSEOAuthError("bad")})
    assert (await run(rid, c))["status"] == "stopped"

    s = {
        "brand_id": et,
        "monthly_budget_usd": "0.10",
        "weekly": False,
        "competitors": [{"name": "A", "domain": "a.com"}],
    }
    o.put("/api/v1/backlinks/settings", headers=csrf(o), json=s)
    # 0.02 + 0.18 already spent this month: over budget.
    assert o.post("/api/v1/backlinks/runs", headers=csrf(o), json={"brand_id": et}).status_code == 409
    s["monthly_budget_usd"] = "0.30"
    o.put("/api/v1/backlinks/settings", headers=csrf(o), json=s)
    rid = o.post("/api/v1/backlinks/runs", headers=csrf(o), json={"brand_id": et}).json()["id"]
    c = FakeClient()
    out = await run(rid, c)
    assert (
        out["status"] == "stopped"
        and "budget" in o.get(f"/api/v1/backlinks?brand_id={et}").json()["runs"][0]["message"]
    )


def test_permissions_and_isolation(clean_db: None, queued: list[tuple[Any, ...]]) -> None:
    ids = brand_ids()
    et = ids["etravelsim"]
    o = login("owner@matrix.in")
    grant(o, "viewer@matrix.in", et, ["viewer"])
    grant(o, "mx@matrix.in", ids["matrix"], ["marketing_manager"])
    v = login("viewer@matrix.in")
    a = v.get(f"/api/v1/backlinks?brand_id={et}").json()
    assert a["can_manage"] is False
    assert v.post("/api/v1/backlinks/runs", headers=csrf(v), json={"brand_id": et}).status_code == 403
    s = a["settings"] | {"brand_id": et}
    assert v.put("/api/v1/backlinks/settings", headers=csrf(v), json=s).status_code == 403
    m = login("mx@matrix.in")
    assert m.get(f"/api/v1/backlinks?brand_id={et}").status_code == 404
    mx = m.get(f"/api/v1/backlinks?brand_id={ids['matrix']}").json()
    assert [c["domain"] for c in mx["settings"]["competitors"]] == [
        "airalo.com", "holafly.com", "tsim.in", "zetsim.com", "jetpacglobal.com"]  # fmt: skip
