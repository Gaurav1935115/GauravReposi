"""Action Centre: rule engine persistence and API permissions against real Postgres."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.db import SessionLocal
from mos.metrics.warehouse import StaticMartReader
from mos.recommendations.engine import run
from tests.test_recommendation_rules import TODAY, fortnight

DB = "postgresql://mos:mos@localhost:5432/mos"
NOW = datetime(2026, 12, 11, 4, 0, tzinfo=UTC)  # 09:30 IST


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    conn.execute("truncate recommendations cascade")
    yield
    conn.close()


def brand_ids() -> dict[str, str]:
    with psycopg.connect(DB) as c:
        return {slug: str(i) for slug, i in c.execute("select slug, id from brands")}


def reader() -> StaticMartReader:
    rows: list[dict[str, Any]] = fortnight({"net_revenue": 600000})  # Matrix ROAS 3.0 -> 2.0
    queries = {"etravelsim": [{"query": "europe esim", "clicks": 3, "impressions": 5000, "position": 5.0}]}
    return StaticMartReader(rows, queries)


async def run_engine(now: datetime = NOW) -> dict[str, Any]:
    async with SessionLocal() as db:
        return await run(db, reader(), now)


def login(email: str) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": email}).status_code == 200
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.cookies["mos_csrf"]}


async def test_engine_is_idempotent_and_keeps_decisions() -> None:
    assert TODAY == NOW.date()
    assert await run_engine() == {"created": 2, "updated": 0, "expired": 0}
    assert await run_engine() == {"created": 0, "updated": 2, "expired": 0}
    with psycopg.connect(DB, autocommit=True) as c:
        rows = c.execute(
            "select b.slug, r.rule_key, r.status from recommendations r join brands b on b.id = r.brand_id"
            " order by 1"
        ).fetchall()
        assert rows == [("etravelsim", "low_ctr_queries", "open"), ("matrix", "roas_drop", "open")]
        c.execute("update recommendations set status = 'rejected' where rule_key = 'roas_drop'")
        audits = c.execute(
            "select count(*) from audit_log where action = 'recommendation.create'"
            " and object_id in (select id::text from recommendations)"
        ).fetchone()
    assert audits is not None and audits[0] == 2
    await run_engine()
    with psycopg.connect(DB) as c:
        st = c.execute("select status from recommendations where rule_key = 'roas_drop'").fetchone()
    assert st is not None and st[0] == "rejected"  # a decision is never overwritten by a re-run
    # Not produced again for a week: open recommendations expire.
    async with SessionLocal() as db:
        out = await run(db, StaticMartReader([]), datetime(2026, 12, 20, tzinfo=UTC))
    assert out["expired"] == 1


async def test_api_decisions_permissions_comments_and_isolation() -> None:
    await run_engine()
    ids = brand_ids()
    o = login("owner@matrix.in")
    recs = o.get("/api/v1/actions").json()
    assert {r["rule_key"] for r in recs} == {"roas_drop", "low_ctr_queries"}
    roas = next(r for r in recs if r["rule_key"] == "roas_drop")
    assert roas["evidence"]["current"]["roas"] == "2.0000" and roas["can_decide"]

    # A specialist on Matrix can see and comment, but not approve.
    uid = o.post("/api/v1/admin/users", json={"email": "spec@matrix.in"}, headers=csrf(o)).json()["id"]
    o.put(
        f"/api/v1/admin/users/{uid}/brands/{ids['matrix']}/roles",
        json={"roles": ["specialist"]},
        headers=csrf(o),
    )
    s = login("spec@matrix.in")
    mine = s.get("/api/v1/actions").json()
    assert [r["rule_key"] for r in mine] == ["roas_drop"]  # ETravelSim's item is invisible
    assert not mine[0]["can_decide"]
    other = next(r for r in recs if r["rule_key"] == "low_ctr_queries")
    assert (
        s.post(f"/api/v1/actions/{other['id']}/comments", json={"body": "x"}, headers=csrf(s)).status_code
        == 404
    )
    d = s.post(f"/api/v1/actions/{roas['id']}/decision", json={"decision": "approve"}, headers=csrf(s))
    assert d.status_code == 403
    r = s.post(
        f"/api/v1/actions/{roas['id']}/comments", json={"body": "Brand campaign CPCs rose"}, headers=csrf(s)
    )
    assert r.status_code == 201 and r.json()["user_email"] == "spec@matrix.in"

    # Owner assigns the specialist, approves; the specialist (as owner) marks it done.
    r = o.put(f"/api/v1/actions/{roas['id']}/owner", json={"owner_user_id": uid}, headers=csrf(o))
    assert r.json()["owner_email"] == "spec@matrix.in"
    stranger = str(uuid.uuid4())
    assert (
        o.put(
            f"/api/v1/actions/{roas['id']}/owner", json={"owner_user_id": stranger}, headers=csrf(o)
        ).status_code
        == 422
    )
    r = o.post(
        f"/api/v1/actions/{roas['id']}/decision", json={"decision": "approve", "note": "ok"}, headers=csrf(o)
    )
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert r.json()["decided_by_email"] == "owner@matrix.in"
    again = o.post(f"/api/v1/actions/{roas['id']}/decision", json={"decision": "approve"}, headers=csrf(o))
    assert again.status_code == 409
    r = s.post(f"/api/v1/actions/{roas['id']}/decision", json={"decision": "done"}, headers=csrf(s))
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert [c["body"] for c in o.get(f"/api/v1/actions/{roas['id']}/comments").json()] == [
        "Brand campaign CPCs rose"
    ]
    assert o.get("/api/v1/actions", params={"status_filter": "done"}).json()[0]["id"] == roas["id"]
    with psycopg.connect(DB) as c:
        actions = [
            a
            for (a,) in c.execute(
                "select action from audit_log where object_id = %s order by id", (roas["id"],)
            )
        ]
    assert "recommendation.approve" in actions and "recommendation.done" in actions
    assert "recommendation.assign" in actions and "recommendation.comment" in actions


async def test_engine_stores_grounded_explanation_when_gateway_given() -> None:
    from sqlalchemy import select

    from mos.models import Recommendation
    from tests.test_recommendation_explain import Fake, gw, reply

    fake = Fake([reply("The data in this item shows a change worth checking before acting on it.")] * 2)
    async with SessionLocal() as db:
        out = await run(db, reader(), NOW, gateway=gw(fake))
        assert out["created"] == 2
        recs = (await db.scalars(select(Recommendation))).all()
    assert {r.explanation_model for r in recs} == {"fake-model"}
    assert all(r.explanation and r.explanation.startswith("The data") for r in recs)


async def test_rerun_adds_explanations_to_items_created_without_ai() -> None:
    from sqlalchemy import select

    from mos.models import Recommendation
    from tests.test_recommendation_explain import Fake, gw, reply

    assert (await run_engine())["created"] == 2  # no gateway: no explanations
    fake = Fake([reply("The data in this item shows a change worth checking before acting on it.")] * 2)
    async with SessionLocal() as db:
        out = await run(db, reader(), NOW, gateway=gw(fake))
        assert out == {"created": 0, "updated": 2, "expired": 0, "explained": 2}
        recs = (await db.scalars(select(Recommendation))).all()
    assert all(r.explanation for r in recs)


class MemStore:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def set(self, key: str, value: str, *, ex: int | None = None) -> None:
        self.data[key] = value


def test_run_now_queues_once_and_needs_approver(monkeypatch: pytest.MonkeyPatch) -> None:
    from mos.api.routes import actions as actions_routes

    def audits() -> int:
        with psycopg.connect(DB) as c:
            row = c.execute("select count(*) from audit_log where action = 'recommendations.run'").fetchone()
        return int(row[0]) if row else 0

    before = audits()  # audit_log is append-only, so count what this test adds
    store = MemStore()
    queued: list[tuple[str, tuple[Any, ...]]] = []
    monkeypatch.setattr(actions_routes, "enqueue", lambda name, *a: queued.append((name, a)))
    app.dependency_overrides[actions_routes.state_store] = lambda: store
    try:
        with TestClient(app) as o:
            assert o.post("/api/v1/auth/dev-login", json={"email": "owner@matrix.in"}).status_code == 200
            assert o.get("/api/v1/actions/run").json()["status"] == "never"
            r = o.post("/api/v1/actions/run", headers=csrf(o))
            assert r.status_code == 202 and r.json()["status"] == "queued"
            assert queued == [("mos.worker.tasks.run_recommendations", ("manual",))]
            assert o.post("/api/v1/actions/run", headers=csrf(o)).status_code == 409  # one at a time
            assert o.get("/api/v1/actions/run").json()["trigger"] == "manual"

            ids = brand_ids()
            uid = o.post("/api/v1/admin/users", json={"email": "viewer@matrix.in"}, headers=csrf(o)).json()[
                "id"
            ]
            o.put(
                f"/api/v1/admin/users/{uid}/brands/{ids['matrix']}/roles",
                json={"roles": ["viewer"]},
                headers=csrf(o),
            )
        with TestClient(app) as v:
            assert v.post("/api/v1/auth/dev-login", json={"email": "viewer@matrix.in"}).status_code == 200
            assert v.post("/api/v1/actions/run", headers=csrf(v)).status_code == 403
    finally:
        app.dependency_overrides.pop(actions_routes.state_store, None)
    assert audits() == before + 1


async def test_provider_error_does_not_stop_the_run() -> None:
    from mos.ai_gateway.gateway import Gateway, Route, Tier

    class Broken:
        name = "broken"

        async def complete(self, **kw: Any) -> Any:
            raise RuntimeError("401 from provider")

    g = Gateway(
        {"broken": Broken()}, {Tier.STANDARD: [Route("broken", "m")]}, budget_remaining_usd=Decimal("1")
    )  # type: ignore[dict-item]
    async with SessionLocal() as db:
        out = await run(db, reader(), NOW, gateway=g)
    assert out == {
        "created": 2,
        "updated": 0,
        "expired": 0,
        "explained": 0,
        "ai_errors": 2,
        "ai_error": "RuntimeError",
    }
