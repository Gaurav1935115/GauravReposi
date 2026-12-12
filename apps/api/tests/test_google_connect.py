import base64
import json
import os
import uuid
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.api.routes import google_connect
from mos.config import get_settings
from mos.connectors.search_console.client import SearchConsoleAuthError
from mos.connectors.search_console.oauth import (
    RefreshTokenSource,
    StateError,
    auth_url,
    id_token_email,
    read_state,
    sign_state,
    valid_redirect,
)
from mos.models import IntegrationConnection
from mos.sync.factory import build_connector

DB = "postgresql://mos:mos@localhost:5432/mos"
REDIRECT = "https://mos-web.example.run.app/integrations/google/callback"


def test_state_is_signed_and_expires() -> None:
    st = sign_state({"u": "1"}, "k", now=1000)
    assert read_state(st, "k", now=1500)["u"] == "1"
    with pytest.raises(StateError):
        read_state(st, "other-key", now=1500)
    with pytest.raises(StateError):
        read_state(st[:-2] + "xx", "k", now=1500)
    with pytest.raises(StateError, match="too long"):
        read_state(st, "k", now=1000 + 901)


def test_redirect_and_auth_url() -> None:
    assert valid_redirect(REDIRECT)
    assert valid_redirect("http://localhost:3000/integrations/google/callback")
    for bad in (
        "http://evil.example/integrations/google/callback",
        "https://x.example/other",
        "https://x.example/integrations/google/callback?next=/x",
    ):
        assert not valid_redirect(bad)
    q = parse_qs(urlsplit(auth_url("cid", REDIRECT, "st", "g@matrix.in")).query)
    assert q["scope"] == ["openid email https://www.googleapis.com/auth/webmasters.readonly"]
    assert (
        q["access_type"] == ["offline"] and q["prompt"] == ["consent"] and q["login_hint"] == ["g@matrix.in"]
    )


def id_token(email: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def test_id_token_email() -> None:
    assert id_token_email(id_token("g@matrix.in")) == "g@matrix.in"
    assert id_token_email(None) is None and id_token_email("junk") is None


async def test_refresh_token_source_caches_and_reports_revocation() -> None:
    calls: list[dict[str, list[str]]] = []

    def ok(req: httpx.Request) -> httpx.Response:
        calls.append(parse_qs(req.content.decode()))
        return httpx.Response(200, json={"access_token": f"at{len(calls)}", "expires_in": 3600})

    src = RefreshTokenSource(
        client_id="c", client_secret="s", refresh_token="rt", transport=httpx.MockTransport(ok)
    )
    assert await src() == "at1" and await src() == "at1"  # reused until near expiry
    assert calls[0]["grant_type"] == ["refresh_token"] and calls[0]["refresh_token"] == ["rt"]

    def revoked(req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    bad = RefreshTokenSource(
        client_id="c", client_secret="s", refresh_token="rt", transport=httpx.MockTransport(revoked)
    )
    with pytest.raises(SearchConsoleAuthError, match="revoked"):
        await bad()


# ---- API ---------------------------------------------------------------------------------------


class Google:
    """Google's token endpoint and Search Console sites.get, with one property the account can read."""

    def __init__(self, readable: str = "sc-domain:etravelsim.com") -> None:
        self.readable = readable
        self.token_requests: list[dict[str, list[str]]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.googleapis.com":
            form = parse_qs(req.content.decode())
            self.token_requests.append(form)
            return httpx.Response(
                200,
                json={
                    "access_token": "at",
                    "expires_in": 3600,
                    "refresh_token": f"rt-{len(self.token_requests)}",
                    "id_token": id_token("gaurav@matrix.in"),
                },
            )
        assert req.headers["authorization"] == "Bearer at"
        if self.readable.replace(":", "%3A") in str(req.url):
            return httpx.Response(200, json={"siteUrl": self.readable, "permissionLevel": "siteOwner"})
        return httpx.Response(403, json={"error": {"message": "no access"}})


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> Iterator[Google]:
    try:
        psycopg.connect(DB).close()
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    monkeypatch.setenv("MOS_OIDC_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("MOS_GOOGLE_OAUTH_CLIENT_SECRET_REF", "env:TEST_GOOGLE_CLIENT_SECRET")
    monkeypatch.setenv("TEST_GOOGLE_CLIENT_SECRET", "csecret")
    get_settings.cache_clear()
    google = Google()
    monkeypatch.setattr(google_connect, "TRANSPORT", httpx.MockTransport(google))
    with psycopg.connect(DB, autocommit=True) as c:
        c.execute("delete from integration_connections where integration_key = 'search_console'")
    yield google
    get_settings.cache_clear()


def login(email: str) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": email}).status_code == 200
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.cookies["mos_csrf"]}


def brand_id(slug: str) -> str:
    with psycopg.connect(DB) as c:
        row = c.execute("select id from brands where slug = %s", (slug,)).fetchone()
    assert row is not None
    return str(row[0])


def start(o: TestClient, prop: str = "sc-domain:etravelsim.com") -> str:
    r = o.post(
        "/api/v1/integrations/google/start",
        json={"brand_id": brand_id("etravelsim"), "property": prop, "redirect_uri": REDIRECT},
        headers=csrf(o),
    )
    assert r.status_code == 200, r.text
    q = parse_qs(urlsplit(r.json()["url"]).query)
    assert q["client_id"] == ["cid.apps.googleusercontent.com"] and q["redirect_uri"] == [REDIRECT]
    return q["state"][0]


def test_connect_with_google_creates_then_updates_connection(configured: Google) -> None:
    o = login("owner@matrix.in")
    r = o.post(
        "/api/v1/integrations/google/finish",
        json={"code": "c1", "state": start(o), "redirect_uri": REDIRECT},
        headers=csrf(o),
    )
    assert r.status_code == 200, r.text
    conn = r.json()
    assert (
        conn["integration_key"] == "search_console"
        and conn["external_account_id"] == "sc-domain:etravelsim.com"
    )
    assert conn["google_account"] == "gaurav@matrix.in" and conn["sync_frequency_minutes"] == 720
    form = configured.token_requests[0]
    assert (
        form["code"] == ["c1"] and form["client_secret"] == ["csecret"] and form["redirect_uri"] == [REDIRECT]
    )
    with psycopg.connect(DB) as c:
        row = c.execute(
            "select secret_ref, config from integration_connections where id = %s", (conn["id"],)
        ).fetchone()
    assert row is not None and row[1]["auth"] == "oauth"
    ref = row[0]
    assert ref.startswith("env:MOS_TOKEN_") and os.environ[ref[4:]] == "rt-1"  # token kept out of the DB
    # Connecting again replaces the token on the same connection.
    r = o.post(
        "/api/v1/integrations/google/finish",
        json={"code": "c2", "state": start(o), "redirect_uri": REDIRECT},
        headers=csrf(o),
    )
    assert r.json()["id"] == conn["id"]
    # The sync factory reads through the stored refresh token.
    with psycopg.connect(DB) as c:
        row2 = c.execute(
            "select secret_ref, config from integration_connections where id = %s", (conn["id"],)
        ).fetchone()
    assert row2 is not None and os.environ[row2[0][4:]] == "rt-2"
    ic = IntegrationConnection(
        id=uuid.UUID(conn["id"]),
        brand_id=uuid.UUID(conn["brand_id"]),
        integration_key="search_console",
        external_account_id="sc-domain:etravelsim.com",
        secret_ref=row2[0],
        config=row2[1],
    )
    connector: Any = build_connector(ic)
    assert isinstance(connector.client._token, RefreshTokenSource)


def test_connect_with_google_refusals(configured: Google) -> None:
    o = login("owner@matrix.in")
    # An account that can't read the property: nothing stored.
    r = o.post(
        "/api/v1/integrations/google/finish",
        json={"code": "c", "state": start(o, "sc-domain:matrix.in"), "redirect_uri": REDIRECT},
        headers=csrf(o),
    )
    assert r.status_code == 422 and "gaurav@matrix.in can't open sc-domain:matrix.in" in r.json()["detail"]
    # Tampered state, or a different redirect from the one signed.
    st = start(o)
    r = o.post(
        "/api/v1/integrations/google/finish",
        json={"code": "c", "state": st + "x", "redirect_uri": REDIRECT},
        headers=csrf(o),
    )
    assert r.status_code == 400
    r = o.post(
        "/api/v1/integrations/google/finish",
        json={"code": "c", "state": st, "redirect_uri": "http://localhost:3000/integrations/google/callback"},
        headers=csrf(o),
    )
    assert r.status_code == 400
    # Bad inputs to start.
    for body in (
        {"property": "etravelsim.com", "redirect_uri": REDIRECT},
        {"property": "sc-domain:etravelsim.com", "redirect_uri": "https://evil.example/x"},
    ):
        r = o.post(
            "/api/v1/integrations/google/start",
            json={"brand_id": brand_id("etravelsim"), **body},
            headers=csrf(o),
        )
        assert r.status_code == 422
    with psycopg.connect(DB) as c:
        n = c.execute(
            "select count(*) from integration_connections where integration_key = 'search_console'"
        ).fetchone()
    assert n is not None and n[0] == 0


def test_start_without_client_secret_is_refused(configured: Google, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_GOOGLE_CLIENT_SECRET")
    o = login("owner@matrix.in")
    r = o.post(
        "/api/v1/integrations/google/start",
        json={
            "brand_id": brand_id("etravelsim"),
            "property": "sc-domain:etravelsim.com",
            "redirect_uri": REDIRECT,
        },
        headers=csrf(o),
    )
    assert r.status_code == 503 and "mos-google-oauth-client-secret" in r.json()["detail"]
