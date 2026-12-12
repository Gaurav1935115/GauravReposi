"""Competitor Intelligence: analysis, a check run with a fake DataForSEO client, and the API."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx
import psycopg
import pytest

from mos.api.routes import competitors as routes
from mos.competitors import analysis as ca
from mos.competitors.service import run_competitors
from mos.connectors.dataforseo.client import DataForSEOAuthError, DataForSEOClient, DataForSEOError
from mos.db import SessionLocal
from tests.test_knowledge_api import brand_ids, csrf, grant, login

DB = "postgresql://mos:mos@localhost:5432/mos"
BRANDS = [("ETravelSim", "etravelsim.com"), ("Airalo", "airalo.com"), ("Maya Mobile", "maya.net")]


def kw(
    word: str, volume: int, pos: int, ours: int | None = None, url: str = "https://c.com/p"
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "keyword_data": {
            "keyword": word,
            "keyword_info": {"search_volume": volume, "cpc": 1.5},
            "keyword_properties": {"keyword_difficulty": 30},
            "search_intent_info": {"main_intent": "commercial"},
        },
        "first_domain_serp_element": {"rank_group": pos, "url": url},
    }
    if ours is not None:
        item["second_domain_serp_element"] = {"rank_group": ours, "url": "https://etravelsim.com/x"}
    return item


# ---- analysis ----------------------------------------------------------------------------------


def test_footprint_suggestions_and_words() -> None:
    f = ca.footprint({"items": [{"metrics": {"organic": {"pos_1": 15, "pos_2_3": 31, "pos_4_10": 177,
        "pos_11_20": 298, "etv": 1374.4, "count": 1385, "estimated_paid_traffic_cost": 20089.37,
        "is_new": 745, "is_lost": 1729}}}]})  # fmt: skip
    assert (f["keywords"], f["top3"], f["top10"], f["pos_11_20"]) == (1385, 46, 223, 298)
    assert f["etv"] == 1374.4 and f["is_lost"] == 1729
    assert ca.footprint({"items": []})["keywords"] == 0
    s = ca.suggestions({"items": [{"domain": "etravelsim.com", "intersections": 9},
        {"domain": "www.Holafly.com", "intersections": 869, "avg_position": 15.0,
         "full_domain_metrics": {"organic": {"count": 34900, "etv": 46344.0}}},
        {"domain": "airalo.com", "intersections": 700}]}, "etravelsim.com", ["airalo.com"])  # fmt: skip
    assert s == [{"domain": "holafly.com", "shared_keywords": 869, "avg_position": 15.0, "keywords": 34900,
                  "etv": 46344.0}]  # fmt: skip
    assert ca.clean_words([" eSIM ", "esim", "Sim  Card", ""]) == ["esim", "sim card"]
    assert ca.topic_regex(["esim", "e-sim", "sim card"]) == r"esim|e\-sim|sim\ card"
    assert ca.topic_regex([]) is None
    assert ca.brand_regex([("Maya Mobile", "maya.net")]) == r"maya|maya\ mobile|mayamobile"
    assert ca.estimate(300) == Decimal("0.04")
    assert (
        ca.target_key("Switzerland", "de") == "Switzerland" and ca.target_key("Canada", "fr") == "Canada|fr"
    )
    assert ca.parse_target("Canada|fr") == ("Canada", "fr") and ca.parse_target("Germany") == (
        "Germany",
        "de",
    )
    assert ca.valid_target("India|hi") and not ca.valid_target("Spain|en") and not ca.valid_target("Atlantis")
    assert ca.target_label("Canada") == "Canada (English)" and ca.target_label("Japan") == "Japan"
    assert len(ca.all_targets()) == len(ca.MARKETS) + 5


def test_branded_and_merge() -> None:
    assert ca.branded("airalo japan esim", BRANDS) and ca.branded("maya mobile review", BRANDS)
    assert ca.branded("mayamobile esim", BRANDS) and ca.branded("etravelsim coupon", BRANDS)
    assert not ca.branded("japan esim", BRANDS) and not ca.branded("airaloha esim", BRANDS)
    per = [
        ("Airalo", [kw("japan esim", 9000, 2), kw("airalo esim", 50000, 1), kw("usa esim", 4000, 12),
                    kw("Japan  eSIM", 9000, 3)]),
        ("Maya Mobile", [kw("japan esim", 9000, 5), kw("europe esim", 6000, 7)]),
    ]  # fmt: skip
    gap = ca.merge_keywords(per, "gap", BRANDS)
    assert set(gap) == {"japan esim", "europe esim"}  # branded and position 12 dropped
    j = gap["japan esim"]
    assert [c["name"] for c in j.competitors] == ["Airalo", "Maya Mobile"] and j.competitor_count == 2
    assert j.best == {"name": "Airalo", "position": 2, "url": "https://c.com/p"} and j.our_position is None
    behind = ca.merge_keywords([("Airalo", [kw("uk esim", 3000, 2, ours=9), kw("fr esim", 900, 8, ours=4),
                                            kw("de esim", 900, 5, ours=5)])], "behind", BRANDS)  # fmt: skip
    assert list(behind) == ["uk esim"] and behind["uk esim"].our_position == 9
    rows = [{"keyword": "b", "search_volume": 10, "competitor_count": 1},
            {"keyword": "a", "search_volume": 10, "competitor_count": 2},
            {"keyword": "c", "search_volume": None, "competitor_count": 3}]  # fmt: skip
    assert [r["keyword"] for r in sorted(rows, key=ca.keyword_order)] == ["a", "b", "c"]
    assert ca.new_keywords(["A", "b"], None) == set() and ca.new_keywords(["A", "b"], ["a"]) == {"b"}
    assert ca.pct_change(110, 100) == pytest.approx(0.1) and ca.pct_change(5, 0) is None


async def test_client_labs() -> None:
    def api(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/v3/dataforseo_labs/google/domain_rank_overview/live"
        task = {"status_code": 20000, "cost": 0.0101, "result": [None]}
        return httpx.Response(200, json={"status_code": 20000, "cost": 0.0101, "tasks": [task]})

    c = DataForSEOClient("l", "p", transport=httpx.MockTransport(api), backoff_seconds=0)
    assert (await c.labs("domain_rank_overview", {"target": "x.com"})) == {"items": []}
    assert c.usage.cost_usd == Decimal("0.0101")


# ---- run + API (Postgres) -------------------------------------------------------------------


@pytest.fixture
def clean_db() -> Iterator[None]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    conn.execute("truncate competitor_runs, competitor_settings, competitor_markets cascade")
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
    def __init__(self, fail: dict[str, Exception] | None = None, extra: bool = False) -> None:
        self.usage, self.calls, self.fail, self.extra = Usage(), [], fail or {}, extra  # type: ignore[var-annotated]

    async def labs(self, endpoint: str, task: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((endpoint, task))
        self.usage.cost_usd += Decimal("0.01")
        key = f"{endpoint}:{task.get('target') or task.get('target1')}"
        for k, e in self.fail.items():
            if key.startswith(k):
                raise e
        assert task["location_name"] == "United Kingdom" and task["language_code"] == "en"
        if endpoint == "domain_rank_overview":
            n = {"etravelsim.com": 1000, "airalo.com": 30000}.get(task["target"], 500)
            return {
                "items": [{"metrics": {"organic": {"count": n, "etv": n * 2.0, "pos_1": 1, "pos_4_10": 9}}}]
            }
        if endpoint == "competitors_domain":
            return {"items": [{"domain": "etravelsim.com", "intersections": 1385},
                              {"domain": "saily.com", "intersections": 678}]}  # fmt: skip
        if endpoint == "domain_intersection":
            assert task["target2"] == "etravelsim.com"
            assert task["filters"][2][1] == "not_regex" and "airalo" in task["filters"][2][2]
            assert task["filters"][4][1] == "regex"
            t = task["target1"]
            if task["intersections"]:
                return {"items": [kw("uk esim", 3000, 2, ours=9)]}
            items = [kw("japan esim", 9000, 2), kw(f"{t.split('.')[0]} esim", 100, 1),
                     kw(f"esim plan {len(t)}", 100, 4)]  # fmt: skip
            if self.extra:
                items.append(kw("thailand esim", 5000, 3))
            return {"items": items}
        raise AssertionError(endpoint)


def put_market(o: Any, brand: str, market: str, comps: list[dict[str, str]], words: list[str],
               lang: str = "en") -> httpx.Response:  # fmt: skip
    body = {"brand_id": brand, "market": market, "language_code": lang, "competitors": comps,
            "topic_words": words}  # fmt: skip
    return o.put("/api/v1/competitors/markets", headers=csrf(o), json=body)  # type: ignore[no-any-return]


async def run(rid: str, client: FakeClient) -> dict[str, Any]:
    async with SessionLocal() as db:
        return await run_competitors(db, client, uuid.UUID(rid))


async def test_check_and_api(clean_db: None, queued: list[tuple[Any, ...]]) -> None:
    et = brand_ids()["etravelsim"]
    o = login("owner@matrix.in")
    a = o.get(f"/api/v1/competitors?brand_id={et}").json()
    assert a["data_status"] == "unavailable" and a["snapshots"] == [] and a["can_manage"]
    assert a["settings"]["location_name"] == "United States"
    ms = a["market_settings"]
    assert ms["market"] == "United States" and not ms["saved"] and "esim" in ms["topic_words"]
    assert ms["key"] == ms["label"] == "United States" and ms["language_code"] == "en"
    s = {"brand_id": et, "monthly_budget_usd": "10", "weekly": True, "location_name": "United Kingdom"}
    r = o.put("/api/v1/competitors/settings", headers=csrf(o), json=s).json()
    assert r["markets"] == ["United Kingdom"]
    bad = s | {"location_name": "Atlantis"}
    assert o.put("/api/v1/competitors/settings", headers=csrf(o), json=bad).status_code == 422
    uk_comps = [{"name": "Airalo", "domain": "https://www.airalo.com/"}, {"name": "Holafly", "domain": "holafly.com"},
                {"name": "Dup", "domain": "airalo.com"}, {"name": "Us", "domain": "etravelsim.com"}]  # fmt: skip
    r = put_market(o, et, "United Kingdom", uk_comps, ["eSIM", "roaming", "esim"]).json()
    assert [c["domain"] for c in r["competitors"]] == ["airalo.com", "holafly.com"] and r["saved"]
    assert r["topic_words"] == ["esim", "roaming"] and r["language_code"] == "en"
    assert put_market(o, et, "United Kingdom", uk_comps, [], "de").status_code == 422  # not offered
    assert put_market(o, et, "Atlantis", uk_comps, []).status_code == 422

    rid = o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).json()[0]["id"]
    assert queued == [("mos.worker.tasks.competitors_run", rid)]
    assert o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).status_code == 409
    out = await run(rid, FakeClient({"domain_rank_overview:holafly.com": DataForSEOError("timeout")}))
    assert out["status"] == "done" and out["errors"] == 1 and out["done"] == 8

    a = o.get(f"/api/v1/competitors?brand_id={et}").json()
    assert a["data_status"] == "cached" and a["location_name"] == "United Kingdom"
    assert [(x["name"], x["keywords"]) for x in a["snapshots"]] == [
        ("ETravelSim", 1000), ("Airalo", 30000), ("Holafly", None)]  # fmt: skip
    assert a["snapshots"][2]["error"] and a["snapshots"][0]["top10"] == 10
    assert [x["domain"] for x in a["suggestions"]] == ["saily.com"]
    gap = {k["keyword"]: k for k in a["gap"]}
    assert set(gap) == {"japan esim", "esim plan 10", "esim plan 11"}  # branded dropped
    assert gap["japan esim"]["competitor_count"] == 2 and a["gap"][0]["keyword"] == "japan esim"
    assert a["gap_new"] == 0 and not any(k["is_new"] for k in a["gap"])
    assert a["behind"][0]["our_position"] == 9 and a["behind_total"] == 1
    assert Decimal(a["month_spend_usd"]) == Decimal("0.08")

    # A second check: changes since the previous one.
    rid2 = o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).json()[0]["id"]
    assert (await run(rid2, FakeClient(extra=True)))["status"] == "done"
    a = o.get(f"/api/v1/competitors?brand_id={et}").json()
    assert a["snapshots"][0]["prev_keywords"] == 1000 and len(a["history"]) == 2
    assert a["snapshots"][2]["keywords"] == 500 and a["snapshots"][2]["prev_keywords"] is None
    assert a["gap_new"] == 1 and [k["keyword"] for k in a["gap"] if k["is_new"]] == ["thailand esim"]

    # Changing the market starts a fresh comparison, with that market's own competitors and topic words.
    o.put("/api/v1/competitors/settings", headers=csrf(o), json=s | {"location_name": "India"})
    a = o.get(f"/api/v1/competitors?brand_id={et}").json()
    assert a["market_settings"]["market"] == "India" and not a["market_settings"]["saved"]
    assert a["market_settings"]["label"] == "India (English)"
    assert {"key": "India|hi", "label": "India (Hindi)"} in a["locations"]
    put_market(o, et, "India", [{"name": "Airalo", "domain": "airalo.com"}], ["roaming"])
    rid3 = o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).json()[0]["id"]
    c = FakeClient()
    c.labs = _any_location(c.labs)  # type: ignore[method-assign]
    assert (await run(rid3, c))["status"] == "done"
    targets = {t.get("target") or t.get("target1") for _, t in c.calls}
    assert targets == {"etravelsim.com", "airalo.com"}  # India's own list, not the UK's Holafly
    assert all(t["filters"][4][2] == "roaming" for e, t in c.calls if e == "domain_intersection")
    a = o.get(f"/api/v1/competitors?brand_id={et}").json()
    assert a["location_name"] == "India" and a["previous_checked_at"] is None and len(a["history"]) == 1
    uk_ms = o.get(f"/api/v1/competitors?brand_id={et}&location_name=United Kingdom").json()["market_settings"]
    assert [c["domain"] for c in uk_ms["competitors"]] == ["airalo.com", "holafly.com"]
    # The UK checks are still there, under their own market.
    assert [(m["name"], m["tracked"]) for m in a["markets"]] == [("India", True), ("United Kingdom", False)]
    uk = o.get(f"/api/v1/competitors?brand_id={et}&location_name=United Kingdom").json()
    assert uk["market"] == "United Kingdom" and len(uk["history"]) == 2 and uk["gap_new"] == 1

    # Several markets: Run now starts one check per market; each market keeps its own data.
    s2 = s | {"markets": ["United Kingdom", "India", "United Kingdom"]}
    r = o.put("/api/v1/competitors/settings", headers=csrf(o), json=s2).json()
    assert r["markets"] == ["United Kingdom", "India"] and r["location_name"] == "United Kingdom"
    queued.clear()
    runs = o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).json()
    assert len(runs) == 2 and len(queued) == 2
    a = o.get(f"/api/v1/competitors?brand_id={et}").json()
    assert a["market"] == "United Kingdom" and all(m["running"] for m in a["markets"])
    # The India check finishes; the UK one is still running.
    c = FakeClient()
    c.labs = _any_location(c.labs)  # type: ignore[method-assign]
    assert (await run(runs[1]["id"], c))["status"] == "done"
    one = {"brand_id": et, "location_name": "United Kingdom"}
    assert o.post("/api/v1/competitors/runs", headers=csrf(o), json=one).status_code == 409
    india = o.get(f"/api/v1/competitors?brand_id={et}&location_name=India").json()
    assert india["running"] is False and len(india["history"]) == 2
    other = {"brand_id": et, "location_name": "Japan"}
    assert o.post("/api/v1/competitors/runs", headers=csrf(o), json=other).status_code == 422

    # A non-English market is checked in its own language (DataForSEO rejects English for Germany), and a
    # market can be checked in several languages, each with its own settings and history.
    ms = {"markets": ["Germany", "Switzerland|fr", "Switzerland|de"]}
    r = o.put("/api/v1/competitors/settings", headers=csrf(o), json=s | ms).json()
    assert r["markets"] == ["Germany", "Switzerland|fr", "Switzerland"]  # default language: plain name
    bad = s | {"markets": ["Germany|fr"]}
    assert o.put("/api/v1/competitors/settings", headers=csrf(o), json=bad).status_code == 422
    assert put_market(o, et, "Switzerland", [], ["carte sim"], "fr").json()["key"] == "Switzerland|fr"
    runs = o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).json()
    assert len(runs) == 3
    langs: dict[str, set[str]] = {}

    async def lang(endpoint: str, task: dict[str, Any]) -> dict[str, Any]:
        langs.setdefault(task["location_name"], set()).add(task["language_code"])
        if endpoint == "domain_intersection" and task["language_code"] == "fr":
            raise AssertionError("no competitors saved for Switzerland in French")
        return {"items": []}

    for x in runs:
        c = FakeClient()
        c.labs = lang  # type: ignore[method-assign]
        assert (await run(x["id"], c))["status"] == "done"
    assert langs == {"Germany": {"de"}, "Switzerland": {"fr", "de"}}
    a = o.get(f"/api/v1/competitors?brand_id={et}&location_name=Switzerland|fr").json()
    assert a["market"] == "Switzerland|fr" and a["language_code"] == "fr" and len(a["history"]) == 1
    assert a["market_settings"]["competitors"] == [] and a["market_settings"]["topic_words"] == ["carte sim"]
    labels = [(m["name"], m["label"]) for m in a["markets"]][:3]
    assert labels == [("Germany", "Germany"), ("Switzerland|fr", "Switzerland (French)"),
                      ("Switzerland", "Switzerland (German)")]  # fmt: skip
    de = o.get(f"/api/v1/competitors?brand_id={et}&location_name=Switzerland").json()
    assert de["language_code"] == "de" and de["market_settings"]["competitors"] and len(de["history"]) == 1
    one = {"brand_id": et, "location_name": "Switzerland|it"}
    assert o.post("/api/v1/competitors/runs", headers=csrf(o), json=one).status_code == 422

    # The settings form: load any market and language, and "Save and track" adds it to the list.
    g = o.get(f"/api/v1/competitors/markets?brand_id={et}&market=Canada&language_code=fr").json()
    assert g["key"] == "Canada|fr" and not g["saved"] and g["competitors"]
    assert (
        o.get(f"/api/v1/competitors/markets?brand_id={et}&market=Spain&language_code=en").status_code == 422
    )
    put_market(o, et, "Canada", [{"name": "Airalo", "domain": "airalo.com"}], ["carte sim"], "fr")
    a = o.get(f"/api/v1/competitors?brand_id={et}").json()
    assert a["settings"]["markets"][-1] == "Canada|fr"
    assert [t["key"] for t in a["tracked_settings"]] == a["settings"]["markets"]
    assert a["tracked_settings"][-1]["topic_words"] == ["carte sim"]
    assert {"code": "fr", "name": "French"} in next(c for c in a["countries"] if c["market"] == "Canada")[
        "languages"
    ]
    body = {"brand_id": et, "market": "Japan", "language_code": "ja", "competitors": [], "topic_words": [],
            "track": False}  # fmt: skip
    o.put("/api/v1/competitors/markets", headers=csrf(o), json=body)
    assert "Japan" not in o.get(f"/api/v1/competitors?brand_id={et}").json()["settings"]["markets"]
    ten = ["United States", "United Kingdom", "India", "Australia", "Ireland", "Germany", "France", "Spain",
           "Italy", "Japan"]  # fmt: skip
    o.put("/api/v1/competitors/settings", headers=csrf(o), json=s | {"markets": ten})
    assert put_market(o, et, "Brazil", [], [], "pt").status_code == 422  # 10 already tracked


def _any_location(fn: Any) -> Any:
    async def call(endpoint: str, task: dict[str, Any]) -> dict[str, Any]:
        return await fn(endpoint, task | {"location_name": "United Kingdom"})

    return call


async def test_stops_on_auth_and_budget(clean_db: None, queued: list[tuple[Any, ...]]) -> None:
    et = brand_ids()["etravelsim"]
    o = login("owner@matrix.in")
    s = {"brand_id": et, "monthly_budget_usd": "10", "weekly": True, "location_name": "United Kingdom"}
    o.put("/api/v1/competitors/settings", headers=csrf(o), json=s)
    put_market(o, et, "United Kingdom", [{"name": "Airalo", "domain": "airalo.com"}], [])
    rid = o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).json()[0]["id"]
    c = FakeClient({"domain_rank_overview:etravelsim.com": DataForSEOAuthError("bad")})
    assert (await run(rid, c))["status"] == "stopped" and len(c.calls) == 1
    assert "login" in o.get(f"/api/v1/competitors?brand_id={et}").json()["runs"][0]["message"]

    # 0.01 already spent; each call is estimated at 0.01 + 0.0001 per row.
    o.put("/api/v1/competitors/settings", headers=csrf(o), json=s | {"monthly_budget_usd": "0.01"})
    assert o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).status_code == 409
    o.put("/api/v1/competitors/settings", headers=csrf(o), json=s | {"monthly_budget_usd": "0.05"})
    rid = o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).json()[0]["id"]
    out = await run(rid, FakeClient())
    assert out["status"] == "stopped"
    assert "budget" in o.get(f"/api/v1/competitors?brand_id={et}").json()["runs"][0]["message"]

    o.put("/api/v1/competitors/settings", headers=csrf(o), json=s | {"monthly_budget_usd": "1"})
    rid = o.post("/api/v1/competitors/runs", headers=csrf(o), json={"brand_id": et}).json()[0]["id"]
    c = FakeClient()
    c.labs = _no_filters_check(c.labs)  # type: ignore[method-assign]
    assert (await run(rid, c))["status"] == "done"


def _no_filters_check(fn: Any) -> Any:
    """With no topic words only the position and branded filters are sent."""

    async def call(endpoint: str, task: dict[str, Any]) -> dict[str, Any]:
        if endpoint == "domain_intersection":
            assert len(task["filters"]) == 3 and task["filters"][2][1] == "not_regex"
            return {"items": []}
        return await fn(endpoint, task)

    return call


def test_permissions_and_isolation(clean_db: None, queued: list[tuple[Any, ...]]) -> None:
    ids = brand_ids()
    et = ids["etravelsim"]
    o = login("owner@matrix.in")
    grant(o, "viewer@matrix.in", et, ["viewer"])
    grant(o, "mx@matrix.in", ids["matrix"], ["marketing_manager"])
    v = login("viewer@matrix.in")
    a = v.get(f"/api/v1/competitors?brand_id={et}").json()
    assert a["can_manage"] is False
    assert v.post("/api/v1/competitors/runs", headers=csrf(v), json={"brand_id": et}).status_code == 403
    s = a["settings"] | {"brand_id": et}
    assert v.put("/api/v1/competitors/settings", headers=csrf(v), json=s).status_code == 403
    assert put_market(v, et, "United States", [], []).status_code == 403
    m = login("mx@matrix.in")
    assert m.get(f"/api/v1/competitors?brand_id={et}").status_code == 404
    mx = m.get(f"/api/v1/competitors?brand_id={ids['matrix']}").json()
    assert mx["settings"]["location_name"] == "India"
    assert m.put("/api/v1/competitors/markets", headers=csrf(m), json={"brand_id": et, "market": "India",
                 "language_code": "en"}).status_code == 404  # fmt: skip
    assert [c["domain"] for c in mx["market_settings"]["competitors"]][:3] == [
        "airalo.com",
        "holafly.com",
        "tsim.in",
    ]
