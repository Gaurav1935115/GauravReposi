"""Opportunity queue: the deterministic rules, and the refresh + API against real Postgres."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from mos.api.main import app
from mos.api.routes import content as content_routes
from mos.db import SessionLocal
from mos.metrics.warehouse import StaticMartReader, get_mart_reader
from mos.models import (
    AiAnswer,
    AiAnswerRun,
    BacklinkGap,
    BacklinkRun,
    CompetitorKeyword,
    CompetitorRun,
)
from mos.opportunities import analysis as oa
from tests.test_knowledge_api import brand_ids, csrf, grant, login

DB = "postgresql://mos:mos@localhost:5432/mos"


def q(key: str, clicks: int, imp: int, pos: float, page: str | None = "/p") -> dict[str, Any]:
    return {"key": key, "clicks": clicks, "impressions": imp, "position": pos, "prev_clicks": 0,
            "prev_impressions": 0, "prev_position": None, "top_page": page}  # fmt: skip


# ---- rules ---------------------------------------------------------------------------------------


def test_near_misses_and_estimate() -> None:
    rows = [q("japan esim", 30, 6000, 6.2), q("top query", 900, 3000, 1.4), q("deep", 0, 5000, 31.0),
            q("rare", 0, 100, 8.0), q("usa esim", 0, 400, 14.0, None)]  # fmt: skip
    out = oa.near_misses(rows, 28, 280)
    assert [c.key for c in out] == ["japan esim", "usa esim"]
    j = out[0]
    monthly = 6000 * 30.4 / 28
    assert j.demand == round(monthly) and j.est_visits == round(monthly * (0.10 - 30 / 6000), 1)
    assert j.priority == "high" and j.effort == "low" and "/p" in j.action
    u = out[1]
    assert u.effort == "medium" and u.priority == "low" and "Create or improve" in u.action
    assert oa.ctr(2.4) == 0.15 and oa.ctr(15) == 0.01 and oa.ctr(25) == 0.0 and oa.ctr(None) == 0.0


def test_competitor_ai_and_link_rules() -> None:
    gap = {"kind": "gap", "keyword": "Europe eSIM", "search_volume": 12000, "difficulty": 70, "our_position": None,
           "competitors": [{"name": "Holafly", "position": 4}, {"name": "Airalo", "position": 2}],
           "best_position": 2}  # fmt: skip
    behind = {"kind": "behind", "keyword": "uk esim", "search_volume": 2000, "difficulty": 20, "our_position": 9,
              "competitors": [{"name": "Airalo", "position": 2}], "best_position": 2}  # fmt: skip
    out = oa.competitor_keywords([gap, behind, {**gap, "keyword": "x", "search_volume": None}], "Canada|fr",
                                 "Canada (French)", "fr")  # fmt: skip
    g, b = out
    assert g.key == "europe esim" and g.est_visits == 600.0 and g.effort == "high" and g.priority == "medium"
    assert g.action.startswith("No page ranks yet; Airalo #2, Holafly #4")
    assert b.est_visits == 2000 * (0.15 - 0.02) and b.position == 9 and b.market == "Canada|fr"
    assert "You rank #9;" in b.action
    b2 = oa.competitor_keywords([{**behind, "our_url": "https://etravelsim.com/uk"}], "UK", "UK", "en")[0]
    assert b2.action.startswith("You rank #9 with https://etravelsim.com/uk;")
    answers = [
        {"prompt_text": "best esim for japan", "engine": "chatgpt", "mentioned": False,
         "brands_in_order": ["Airalo", "Holafly"], "error": None},
        {"prompt_text": "best esim for japan", "engine": "gemini", "mentioned": False,
         "brands_in_order": ["Airalo"], "error": None},
        {"prompt_text": "best esim for japan", "engine": "perplexity", "mentioned": True,
         "brands_in_order": ["ETravelSim", "Airalo"], "error": None},
        {"prompt_text": "what is an esim", "engine": "chatgpt", "mentioned": False, "brands_in_order": [],
         "error": None},
        {"prompt_text": "cheap esim", "engine": "chatgpt", "mentioned": False, "brands_in_order": ["Saily"],
         "error": "timeout"},
    ]  # fmt: skip
    ai = oa.ai_gaps(answers, "ETravelSim", "US")
    assert len(ai) == 1 and ai[0].priority == "high" and ai[0].est_visits is None
    assert ai[0].evidence["engines"] == ["chatgpt", "gemini"] and ai[0].evidence["competitors"] == [
        "Airalo",
        "Holafly",
    ]
    links = oa.link_gaps([
        {"domain": "Big.com", "competitors": ["Airalo", "Holafly", "Saily"], "competitor_count": 3, "domain_rank": 500,
         "spam_score": 5},
        {"domain": "spam.biz", "competitors": ["Airalo", "Holafly"], "competitor_count": 2, "domain_rank": 600,
         "spam_score": 45},
        {"domain": "one.com", "competitors": ["Airalo"], "competitor_count": 1, "domain_rank": 900, "spam_score": 1},
        {"domain": "mid.org", "competitors": ["Airalo", "Saily"], "competitor_count": 2, "domain_rank": 250,
         "spam_score": None},
    ])  # fmt: skip
    assert [(x.key, x.priority) for x in links] == [("big.com", "high"), ("mid.org", "medium")]
    rows = [{"priority": "medium", "est_visits": None, "kind": "link_gap", "score": 9, "title": "a"},
            {"priority": "medium", "est_visits": 80.0, "kind": "competitor_gap", "score": 80, "title": "b"},
            {"priority": "high", "est_visits": None, "kind": "ai_answer_gap", "score": 22, "title": "c"},
            {"priority": "medium", "est_visits": None, "kind": "ai_answer_gap", "score": 12, "title": "d"}]  # fmt: skip
    assert [r["title"] for r in sorted(rows, key=oa.order)] == ["c", "b", "d", "a"]


# ---- refresh + API --------------------------------------------------------------------------------


@pytest.fixture
def clean_db(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[Any, ...]]]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    conn.execute(
        "truncate opportunities, opportunity_refreshes, competitor_runs, competitor_settings, competitor_markets,"
        " ai_answer_runs, backlink_runs, content_pieces cascade"
    )
    calls: list[tuple[Any, ...]] = []
    monkeypatch.setattr(content_routes, "enqueue", lambda *a: calls.append(a))
    yield calls
    app.dependency_overrides.clear()
    conn.close()


async def seed(brand: str) -> None:
    bid = uuid.UUID(brand)
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        cr = CompetitorRun(brand_id=bid, trigger="manual", status="done", location_name="United States",
                           language_code="en", started_at=now, finished_at=now, cost_usd=Decimal(0))  # fmt: skip
        ar = AiAnswerRun(brand_id=bid, trigger="manual", status="done", started_at=now, finished_at=now,
                         cost_usd=Decimal(0))  # fmt: skip
        br = BacklinkRun(brand_id=bid, trigger="manual", status="done", started_at=now, finished_at=now,
                         cost_usd=Decimal(0))  # fmt: skip
        db.add_all([cr, ar, br])
        await db.flush()
        db.add(CompetitorKeyword(run_id=cr.id, brand_id=bid, kind="gap", keyword="europe esim", search_volume=12000,
                                 difficulty=20, competitors=[{"name": "Airalo", "position": 2, "url": "u"}],
                                 competitor_count=1, best_position=2))  # fmt: skip
        for engine in ("chatgpt", "gemini"):
            db.add(AiAnswer(run_id=ar.id, brand_id=bid, prompt_text="best esim for japan", engine=engine,
                            checked_at=now, mentioned=False, brands_in_order=["Airalo", "Holafly"],
                            citations=[], competitors_cited=[], cost_usd=Decimal(0)))  # fmt: skip
        db.add(BacklinkGap(run_id=br.id, brand_id=bid, domain="travelblog.com", competitors=["Airalo", "Holafly"],
                           competitor_count=2, domain_rank=300, spam_score=3))  # fmt: skip
        await db.commit()


async def test_refresh_and_api(clean_db: list[tuple[Any, ...]]) -> None:
    ids = brand_ids()
    et = ids["etravelsim"]
    queries = [q("japan esim", 30, 6000, 6.2), q("usa esim", 2, 900, 12.0)]
    app.dependency_overrides[get_mart_reader] = lambda: StaticMartReader(
        [], breakdowns={("etravelsim", "query"): queries}
    )
    o = login("owner@matrix.in")
    a = o.get(f"/api/v1/opportunities?brand_id={et}").json()
    assert a["data_status"] == "unavailable" and a["opportunities"] == [] and a["refreshed_at"] is None
    await seed(et)
    a = o.post("/api/v1/opportunities/refresh", headers=csrf(o), json={"brand_id": et}).json()
    assert a["data_status"] == "cached"
    counts = {s["kind"]: s["count"] for s in a["sources"]}
    assert counts == {"search_near_miss": 2, "competitor_gap": 1, "ai_answer_gap": 1, "link_gap": 1}
    by = {x["title"]: x for x in a["opportunities"]}
    assert by["europe esim"]["market"] == "United States" and by["europe esim"]["est_visits"] == 600.0
    assert by["japan esim"]["ranking_page"] == "/p" and by["europe esim"]["ranking_page"] is None
    assert by["best esim for japan"]["est_visits"] is None and by["travelblog.com"]["kind"] == "link_gap"
    assert all(x["is_new"] and x["status"] == "open" for x in a["opportunities"])
    assert a["opportunities"][0]["priority"] == "high"

    # Snooze, dismiss, create a brief.
    jp, usa, link = by["japan esim"]["id"], by["usa esim"]["id"], by["travelblog.com"]["id"]
    r = o.post(
        f"/api/v1/opportunities/{usa}/status", headers=csrf(o), json={"status": "snoozed", "days": 7}
    ).json()
    assert r["status"] == "snoozed" and r["snoozed_until"]
    o.post(f"/api/v1/opportunities/{link}/status", headers=csrf(o), json={"status": "dismissed"})
    r = o.post(f"/api/v1/opportunities/{jp}/brief", headers=csrf(o)).json()
    assert r["content_piece_id"] and r["content_status"] == "new" and len(clean_db) == 1
    assert o.post(f"/api/v1/opportunities/{jp}/brief", headers=csrf(o)).status_code == 409
    assert o.post(f"/api/v1/opportunities/{link}/brief", headers=csrf(o)).status_code == 422
    piece = o.get(f"/api/v1/content/pieces/{r['content_piece_id']}").json()
    assert piece["target_keyword"] == "japan esim" and "opportunity queue" in (piece["notes"] or "")

    # Next refresh: "usa esim" left the data -> resolved; the dismissed link stays dismissed; within two
    # minutes a refresh request reuses the last one.
    queries[:] = [q("japan esim", 30, 6000, 6.2)]
    with psycopg.connect(DB, autocommit=True) as c:
        c.execute("update opportunity_refreshes set started_at = started_at - interval '1 hour'")
    a = o.post("/api/v1/opportunities/refresh", headers=csrf(o), json={"brand_id": et}).json()
    st = {x["title"]: x["status"] for x in a["opportunities"]}
    assert st["usa esim"] == "resolved" and st["travelblog.com"] == "dismissed" and st["japan esim"] == "open"
    assert len(a["opportunities"]) == 5
    before = o.get(f"/api/v1/opportunities?brand_id={et}").json()["refreshed_at"]
    again = o.post("/api/v1/opportunities/refresh", headers=csrf(o), json={"brand_id": et}).json()
    assert again["refreshed_at"] == before

    # A warehouse failure keeps the Search Console items as they were.
    class Broken(StaticMartReader):
        def search_breakdown(self, *a: Any, **k: Any) -> list[dict[str, Any]]:
            raise RuntimeError("bigquery down")

    app.dependency_overrides[get_mart_reader] = lambda: Broken([])
    with psycopg.connect(DB, autocommit=True) as c:
        c.execute("update opportunity_refreshes set started_at = started_at - interval '1 hour'")
    a = o.post("/api/v1/opportunities/refresh", headers=csrf(o), json={"brand_id": et}).json()
    assert {x["title"]: x["status"] for x in a["opportunities"]}["japan esim"] == "open"
    assert next(s for s in a["sources"] if s["kind"] == "search_near_miss")["note"] == (
        "Search Console data could not be read."
    )

    # Permissions and brand isolation.
    grant(o, "viewer@matrix.in", et, ["viewer"])
    grant(o, "mx@matrix.in", ids["matrix"], ["marketing_manager"])
    v = login("viewer@matrix.in")
    va = v.get(f"/api/v1/opportunities?brand_id={et}").json()
    assert va["can_brief"] is False and va["can_triage"] is False and len(va["opportunities"]) == 5
    eu = next(x["id"] for x in va["opportunities"] if x["title"] == "europe esim")
    assert v.post(f"/api/v1/opportunities/{eu}/brief", headers=csrf(v)).status_code == 403
    done = {"status": "done"}
    assert v.post(f"/api/v1/opportunities/{eu}/status", headers=csrf(v), json=done).status_code == 403
    m = login("mx@matrix.in")
    assert m.get(f"/api/v1/opportunities?brand_id={et}").status_code == 404
    assert (
        m.post(f"/api/v1/opportunities/{eu}/status", headers=csrf(m), json={"status": "done"}).status_code
        == 404
    )
    assert m.get(f"/api/v1/opportunities?brand_id={ids['matrix']}").json()["opportunities"] == []
