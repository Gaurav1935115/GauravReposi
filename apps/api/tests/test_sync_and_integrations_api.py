"""Sync engine, integrations API and webhooks against real Postgres."""

import base64
import hashlib
import hmac
import json
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.api.routes import integrations as integrations_routes
from mos.api.routes import webhooks as webhook_routes
from mos.connectors.shopify.client import ShopifyClient
from mos.connectors.shopify.connector import ShopifyConnector
from mos.db import SessionLocal
from mos.models import IntegrationConnection
from mos.sinks import MemorySink
from mos.sync.engine import SyncSkipped, run_sync
from tests.fixtures.shopify import gql, order

DB = "postgresql://mos:mos@localhost:5432/mos"


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    conn.execute("truncate integration_connections cascade")
    yield
    conn.close()


def brand_ids() -> dict[str, str]:
    with psycopg.connect(DB) as c:
        return {slug: str(i) for slug, i in c.execute("select slug, id from brands")}


def make_connection(**over: Any) -> uuid.UUID:
    cid = uuid.uuid4()
    vals = {
        "id": cid,
        "brand": brand_ids()["etravelsim"],
        "acct": "etravelsim.myshopify.com",
        "ref": "env:TEST_SHOPIFY_TOKEN",
        "cfg": json.dumps({"webhook_secret_ref": "env:TEST_SHOPIFY_WEBHOOK"}),
    }
    vals.update(over)
    with psycopg.connect(DB, autocommit=True) as c:
        c.execute(
            "insert into integration_connections (id, brand_id, integration_key, external_account_id, display_name,"
            " status, automation_level, secret_ref, scopes_granted, sync_frequency_minutes, cursor, config)"
            " values (%(id)s, %(brand)s, 'shopify', %(acct)s, 'ETravelSim', 'disconnected', 1, %(ref)s, '{}', 15,"
            " '{}'::jsonb, %(cfg)s::jsonb)",
            vals,
        )
    return cid


def shopify_factory(handler: Any) -> Any:
    def factory(_: IntegrationConnection) -> ShopifyConnector:
        return ShopifyConnector(
            ShopifyClient("etravelsim.myshopify.com", "tok", transport=httpx.MockTransport(handler)),
            pii_key=b"k",
        )

    return factory


def ok_handler(req: httpx.Request) -> httpx.Response:
    q = json.loads(req.content)["query"]
    if "orders(" in q:
        bad = order(3)
        bad["currencyCode"] = "us"
        nodes = [order(1, "2026-12-01T10:00:00Z"), order(2, "2026-12-01T12:00:00Z"), bad]
        return httpx.Response(200, json=gql({"orders": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}))
    return httpx.Response(200, json=gql({"products": {"pageInfo": {"hasNextPage": False}, "nodes": []}}))


async def test_sync_records_run_cursor_usage_and_quality() -> None:
    cid = make_connection()
    sink = MemorySink()
    async with SessionLocal() as db:
        run = await run_sync(
            db, cid, kind="incremental", connector_factory=shopify_factory(ok_handler), sink=sink
        )
    assert (run.status, run.rows_in, run.rows_valid, run.rows_rejected) == ("partial", 3, 2, 1)
    assert len(sink.tables["raw_shopify.orders"]) == 2
    assert sink.tables["raw_shopify.orders"][0]["_brand"] == "etravelsim"
    with psycopg.connect(DB) as c:
        st, cursor, lock = c.execute(
            "select status, cursor, sync_lock_until from integration_connections where id=%s", (cid,)
        ).fetchone()  # type: ignore[misc]
        assert st == "connected" and lock is None
        assert cursor["orders_updated_at"] == "2026-12-01T12:00:00+00:00"
        assert c.execute("select message from sync_errors").fetchone()[0].startswith("bad shop_currency")  # type: ignore[index]
        assert c.execute("select calls from api_usage where connection_id=%s", (cid,)).fetchone()[0] == 2  # type: ignore[index]
        assert (
            c.execute("select status from data_quality_checks where check_key='rejection_rate'").fetchone()[0]
            == "fail"
        )  # type: ignore[index]


async def test_auth_failure_marks_connection_error_and_redacts() -> None:
    cid = make_connection()
    async with SessionLocal() as db:
        run = await run_sync(
            db,
            cid,
            kind="incremental",
            sink=MemorySink(),
            connector_factory=shopify_factory(lambda r: httpx.Response(401)),
        )
    assert run.status == "failed"
    with psycopg.connect(DB) as c:
        st, msg = c.execute(
            "select status, last_error_message from integration_connections where id=%s", (cid,)
        ).fetchone()  # type: ignore[misc]
    assert st == "error" and "ShopifyAuthError" in msg


async def test_concurrent_run_is_skipped() -> None:
    cid = make_connection()
    with psycopg.connect(DB, autocommit=True) as c:
        c.execute(
            "update integration_connections set sync_lock_until = now() + interval '1 hour' where id=%s",
            (cid,),
        )
    async with SessionLocal() as db:
        with pytest.raises(SyncSkipped):
            await run_sync(
                db, cid, kind="incremental", sink=MemorySink(), connector_factory=shopify_factory(ok_handler)
            )


# ---- API --------------------------------------------------------------------------------------


def login(email: str) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": email}).status_code == 200
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.cookies["mos_csrf"]}


def test_integrations_api_permissions_and_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    queued: list[tuple[str, tuple[Any, ...]]] = []
    monkeypatch.setattr(integrations_routes, "enqueue", lambda name, *a: queued.append((name, a)))
    ids = brand_ids()
    o = login("owner@matrix.in")
    body = {
        "brand_id": ids["etravelsim"],
        "integration_key": "shopify",
        "external_account_id": "ETravelSim.myshopify.com",
        "secret_ref": "shpat_" + "a" * 32,
    }
    assert o.post("/api/v1/integrations", json=body, headers=csrf(o)).status_code == 422  # raw secret refused
    body["secret_ref"] = "gsm:projects/p/secrets/shopify/versions/latest"
    r = o.post("/api/v1/integrations", json=body, headers=csrf(o))
    assert r.status_code == 201, r.text
    conn = r.json()
    assert conn["external_account_id"] == "etravelsim.myshopify.com" and conn["data_status"] == "unavailable"
    assert conn["automation_level"] == 1
    body2 = {**body, "integration_key": "google_ads", "external_account_id": "123-456-7890"}
    assert o.post("/api/v1/integrations", json=body2, headers=csrf(o)).status_code == 422  # not built yet

    assert o.post(f"/api/v1/integrations/{conn['id']}/refresh", headers=csrf(o)).status_code == 202
    r = o.post(
        f"/api/v1/integrations/{conn['id']}/backfill", json={"start_date": "2020-01-01"}, headers=csrf(o)
    )
    assert r.status_code == 202
    assert [q[0] for q in queued] == [
        "mos.worker.tasks.sync_connection",
        "mos.worker.tasks.backfill_connection",
    ]
    # 1 Jan means midnight India time (the brand's reporting timezone), not midnight UTC.
    assert queued[1][1][1] == "2019-12-31T18:30:00+00:00"
    assert o.get(f"/api/v1/integrations/{conn['id']}/runs").json() == []

    # Dev Dashboard app: client ID is stored in config; secret_ref points at the client secret.
    body3 = {**body, "external_account_id": "matrix-test.myshopify.com", "client_id": "6f54f08e1640a846"}
    r = o.post("/api/v1/integrations", json=body3, headers=csrf(o))
    assert r.status_code == 201, r.text
    with psycopg.connect(DB) as c:
        row = c.execute(
            "select config from integration_connections where id = %s", (r.json()["id"],)
        ).fetchone()
    assert row is not None and row[0] == {"client_id": "6f54f08e1640a846", "auth": "client_credentials"}
    bad = {**body3, "external_account_id": "other.myshopify.com", "client_id": "not a client id!"}
    assert o.post("/api/v1/integrations", json=bad, headers=csrf(o)).status_code == 422

    # Search Console: no secret (runtime service account), property kept as typed, twice-daily minimum.
    gsc = {
        "brand_id": ids["etravelsim"],
        "integration_key": "search_console",
        "external_account_id": "sc-domain:etravelsim.com",
    }
    r = o.post("/api/v1/integrations", json=gsc, headers=csrf(o))
    assert r.status_code == 201, r.text
    assert r.json()["sync_frequency_minutes"] == 720
    with psycopg.connect(DB) as c:
        ref = c.execute(
            "select secret_ref from integration_connections where id = %s", (r.json()["id"],)
        ).fetchone()
    assert ref is not None and ref[0] == "none:service-account"
    url_prop = {**gsc, "external_account_id": "https://www.ETravelSim.com/"}
    assert o.post("/api/v1/integrations", json=url_prop, headers=csrf(o)).json()["external_account_id"] == (
        "https://www.ETravelSim.com/"
    )
    bad_prop = {**gsc, "external_account_id": "etravelsim.com"}
    assert o.post("/api/v1/integrations", json=bad_prop, headers=csrf(o)).status_code == 422
    no_secret = {**body, "external_account_id": "nosecret.myshopify.com"}
    no_secret.pop("secret_ref")
    assert o.post("/api/v1/integrations", json=no_secret, headers=csrf(o)).status_code == 422

    # DataForSEO: domain normalised, keywords validated, daily minimum, budget default, keyword updates.
    dfs = {
        "brand_id": ids["etravelsim"],
        "integration_key": "dataforseo",
        "external_account_id": "https://www.ETravelSim.com/",
        "secret_ref": "gsm:projects/p/secrets/dataforseo-password/versions/latest",
        "login_ref": "gsm:projects/p/secrets/dataforseo-login/versions/latest",
        "keywords": [{"keyword": "Europe eSIM", "country": "US"}],
    }
    r = o.post("/api/v1/integrations", json=dfs, headers=csrf(o))
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["external_account_id"] == "etravelsim.com" and d["sync_frequency_minutes"] == 1440
    assert d["monthly_budget_usd"] == "50" and d["keywords"][0]["keyword"] == "europe esim"
    for bad_dfs in (
        {**dfs, "external_account_id": "other.example.org", "keywords": [{"keyword": "x", "country": "ZZ"}]},
        {**dfs, "external_account_id": "other2.example.org", "login_ref": "plain-login"},
        {**dfs, "external_account_id": "not a domain"},
    ):
        assert o.post("/api/v1/integrations", json=bad_dfs, headers=csrf(o)).status_code == 422
    r = o.put(
        f"/api/v1/integrations/{d['id']}/keywords",
        json={
            "keywords": [{"keyword": "japan esim", "country": "IN", "device": "mobile"}],
            "monthly_budget_usd": 20,
        },
        headers=csrf(o),
    )
    assert r.status_code == 200, r.text
    assert r.json()["keywords"] == [
        {"keyword": "japan esim", "country": "IN", "device": "mobile", "language": "en"}
    ]
    assert r.json()["monthly_budget_usd"] == "20"
    r = o.put(f"/api/v1/integrations/{conn['id']}/keywords", json={"keywords": []}, headers=csrf(o))
    assert r.status_code == 422  # not a DataForSEO connection

    # A Matrix-only analyst can't see or touch the ETravelSim connection.
    uid = o.post("/api/v1/admin/users", json={"email": "analyst@matrix.in"}, headers=csrf(o)).json()["id"]
    o.put(
        f"/api/v1/admin/users/{uid}/brands/{ids['matrix']}/roles",
        json={"roles": ["analyst"]},
        headers=csrf(o),
    )
    a = login("analyst@matrix.in")
    assert a.get("/api/v1/integrations").json() == []
    assert a.get(f"/api/v1/integrations/{conn['id']}/runs").status_code == 404
    assert a.post(f"/api/v1/integrations/{conn['id']}/refresh", headers=csrf(a)).status_code == 404


def sign(body: bytes, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def test_shopify_webhook_signed_with_client_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_SHOPIFY_CLIENT_SECRET", "csecret")
    monkeypatch.setattr(webhook_routes, "enqueue", lambda name, *a: None)
    cid = make_connection(
        ref="env:TEST_SHOPIFY_CLIENT_SECRET",
        cfg=json.dumps({"client_id": "cid", "auth": "client_credentials"}),
    )
    body = b'{"id": 1002}'
    headers = {
        "X-Shopify-Hmac-Sha256": sign(body, "csecret"),
        "X-Shopify-Topic": "orders/updated",
        "X-Shopify-Shop-Domain": "etravelsim.myshopify.com",
        "X-Shopify-Webhook-Id": "evt-cc-1",
    }
    c = TestClient(app)
    assert c.post(f"/api/v1/webhooks/shopify/{cid}", content=body, headers=headers).json() == {
        "status": "queued"
    }


def test_shopify_webhook(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_SHOPIFY_WEBHOOK", "whsec")
    queued: list[Any] = []
    monkeypatch.setattr(webhook_routes, "enqueue", lambda name, *a: queued.append(a))
    cid = make_connection()
    c = TestClient(app)
    body = b'{"id": 1001}'
    headers = {
        "X-Shopify-Hmac-Sha256": sign(body, "whsec"),
        "X-Shopify-Topic": "orders/updated",
        "X-Shopify-Shop-Domain": "etravelsim.myshopify.com",
        "X-Shopify-Webhook-Id": "evt-1",
    }
    url = f"/api/v1/webhooks/shopify/{cid}"
    assert c.post(url, content=body, headers=headers).json() == {"status": "queued"}
    assert c.post(url, content=body, headers=headers).json() == {"status": "duplicate"}
    assert len(queued) == 1
    assert (
        c.post(
            url,
            content=body,
            headers={
                **headers,
                "X-Shopify-Hmac-Sha256": sign(body, "wrong"),
                "X-Shopify-Webhook-Id": "evt-2",
            },
        ).status_code
        == 401
    )
    assert (
        c.post(
            url,
            content=body,
            headers={
                **headers,
                "X-Shopify-Shop-Domain": "evil.myshopify.com",
                "X-Shopify-Webhook-Id": "evt-3",
            },
        ).status_code
        == 401
    )
    assert (
        c.post(f"/api/v1/webhooks/shopify/{uuid.uuid4()}", content=body, headers=headers).status_code == 401
    )


async def test_budget_capped_connector_gets_month_spend_and_cost_is_recorded() -> None:
    from decimal import Decimal

    from mos.connectors.dataforseo.client import DataForSEOClient
    from mos.connectors.dataforseo.connector import DataForSEOConnector, normalise_keywords
    from tests.test_dataforseo import Api

    cid = make_connection()
    made: list[DataForSEOConnector] = []

    def factory(_: IntegrationConnection) -> DataForSEOConnector:
        client = DataForSEOClient("l", "p", transport=httpx.MockTransport(Api()))
        kws = normalise_keywords([{"keyword": "europe esim", "country": "US"}])
        c = DataForSEOConnector(client, target_domain="etravelsim.com", keywords=kws)
        made.append(c)
        return c

    async with SessionLocal() as db:
        run = await run_sync(db, cid, kind="incremental", connector_factory=factory, sink=MemorySink())
        assert run.status == "succeeded" and run.rows_valid == 1
        assert (run.progress_done, run.progress_total) == (1, 1)
    with psycopg.connect(DB) as c:
        row = c.execute(
            "select unit, calls, cost_usd from api_usage where connection_id = %s", (cid,)
        ).fetchone()
        c.execute("update integration_connections set cursor = '{}'::jsonb where id = %s", (cid,))
    assert row is not None and (row[0], row[1], row[2]) == ("usd", 1, Decimal("0.0040"))
    async with SessionLocal() as db:
        await run_sync(db, cid, kind="incremental", connector_factory=factory, sink=MemorySink())
    # The second run started from what the first spent this month.
    assert made[0].month_spent_usd == 0 and made[1].month_spent_usd == Decimal("0.0040")


def test_running_sync_shows_progress_and_blocks_another(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(integrations_routes, "enqueue", lambda name, *a: None)
    owner = login("owner@matrix.in")
    cid = make_connection()
    with psycopg.connect(DB) as c:
        c.execute(
            "update integration_connections set sync_lock_until = now() + interval '1 hour' where id = %s",
            (cid,),
        )
        c.execute(
            "insert into sync_runs (id, connection_id, kind, status, rows_in, rows_valid, rows_rejected, "
            "cursor_before, cursor_after, progress_done, progress_total) "
            "values (%s, %s, 'manual', 'running', 0, 0, 0, '{}', '{}', 12, 56)",
            (uuid.uuid4(), cid),
        )
    [conn] = [x for x in owner.get("/api/v1/integrations").json() if x["id"] == str(cid)]
    assert conn["running"]["progress_done"] == 12 and conn["running"]["progress_total"] == 56
    r = owner.post(f"/api/v1/integrations/{cid}/refresh", headers=csrf(owner))
    assert r.status_code == 409 and "already running" in r.json()["detail"]
    r = owner.post(
        f"/api/v1/integrations/{cid}/backfill", json={"start_date": "2026-01-01"}, headers=csrf(owner)
    )
    assert r.status_code == 409
    assert owner.get(f"/api/v1/integrations/{cid}/runs").json()[0]["progress_total"] == 56
    # A lock that ran out (a crashed worker) no longer counts as running.
    with psycopg.connect(DB) as c:
        c.execute(
            "update integration_connections set sync_lock_until = now() - interval '1 minute' where id = %s",
            (cid,),
        )
    [conn] = [x for x in owner.get("/api/v1/integrations").json() if x["id"] == str(cid)]
    assert conn["running"] is None
