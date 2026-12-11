"""Shopify client-credentials tokens (Dev Dashboard apps) and the factory that picks the auth mode."""

from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from mos.connectors.shopify.auth import ClientCredentialsToken, StaticToken
from mos.connectors.shopify.client import ShopifyAuthError, ShopifyClient
from mos.models import IntegrationConnection
from mos.sync.factory import shopify_tokens
from tests.fixtures.shopify import gql

SHOP = "x.myshopify.com"


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def token_server(log: list[dict[str, list[str]]], *, status: int = 200, ttl: int = 86399) -> Any:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/admin/oauth/access_token" and req.method == "POST"
        form = parse_qs(req.content.decode())
        log.append(form)
        if status != 200:
            return httpx.Response(status, json={"error": "invalid_client"})
        return httpx.Response(
            200, json={"access_token": f"tok{len(log)}", "scope": "read_orders", "expires_in": ttl}
        )

    return httpx.MockTransport(handler)


async def test_client_credentials_fetches_caches_and_refreshes_before_expiry() -> None:
    log: list[dict[str, list[str]]] = []
    clock = FakeClock()
    tokens = ClientCredentialsToken(SHOP, "cid", "csecret", transport=token_server(log), clock=clock)
    assert await tokens.get() == "tok1"
    assert log[0] == {
        "grant_type": ["client_credentials"],
        "client_id": ["cid"],
        "client_secret": ["csecret"],
    }
    clock.t += 20 * 3600
    assert await tokens.get() == "tok1"  # still cached
    clock.t += 4 * 3600  # inside the 15-minute refresh margin
    assert await tokens.get() == "tok2"
    assert "csecret" not in repr(tokens) and "tok2" not in repr(tokens)


async def test_client_credentials_rejected_is_auth_error_without_secret() -> None:
    tokens = ClientCredentialsToken(SHOP, "cid", "csecret", transport=token_server([], status=400))
    with pytest.raises(ShopifyAuthError) as err:
        await tokens.get()
    assert "csecret" not in str(err.value)


async def test_client_refreshes_token_once_on_401() -> None:
    log: list[dict[str, list[str]]] = []
    seen: list[str] = []

    def api(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/admin/oauth/access_token":
            return token_server(log).handle_request(req)  # type: ignore[no-any-return]
        seen.append(req.headers["X-Shopify-Access-Token"])
        if len(seen) == 1:
            return httpx.Response(401)
        return httpx.Response(200, json=gql({"shop": {"name": "x"}}))

    transport = httpx.MockTransport(api)
    tokens = ClientCredentialsToken(SHOP, "cid", "csecret", transport=transport)
    client = ShopifyClient(SHOP, tokens, transport=transport)
    assert (await client.query("{ shop { name } }"))["shop"]["name"] == "x"
    assert seen == ["tok1", "tok2"]


async def test_client_gives_up_after_second_401() -> None:
    def api(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/admin/oauth/access_token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 86399})
        return httpx.Response(401)

    transport = httpx.MockTransport(api)
    client = ShopifyClient(
        SHOP, ClientCredentialsToken(SHOP, "c", "s", transport=transport), transport=transport
    )
    with pytest.raises(ShopifyAuthError):
        await client.query("{ shop { name } }")


class Secrets:
    def get(self, ref: str) -> str:
        return {"gsm:secret": "value"}[ref]


def test_factory_picks_auth_mode_from_config() -> None:
    cc = IntegrationConnection(
        external_account_id=SHOP,
        secret_ref="gsm:secret",
        config={"client_id": "cid", "auth": "client_credentials"},
    )
    tokens = shopify_tokens(cc, Secrets())
    assert isinstance(tokens, ClientCredentialsToken) and tokens.client_id == "cid"
    assert tokens.client_secret == "value"
    legacy = IntegrationConnection(external_account_id=SHOP, secret_ref="gsm:secret", config={})
    assert shopify_tokens(legacy, Secrets()) == StaticToken("value")
