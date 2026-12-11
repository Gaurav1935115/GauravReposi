"""Shopify Admin API access tokens.

Two ways to authenticate:

- `StaticToken`: a long-lived Admin API token (legacy custom apps created in the Shopify admin).
- `ClientCredentialsToken`: apps created in the Shopify Dev Dashboard and installed on stores in
  the same organisation. The app exchanges its client ID and secret for a token at
  `POST https://{shop}/admin/oauth/access_token` with `grant_type=client_credentials`.
  Tokens expire after 24 hours, so we cache them and fetch a new one shortly before expiry
  (shopify.dev/docs/apps/build/dev-dashboard/create-apps-using-dev-dashboard).

Tokens and client secrets are never logged or included in exception messages.
"""

import asyncio
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from mos.connectors.shopify.errors import ShopifyAuthError, ShopifyError
from mos.errors import must

DEFAULT_TTL_SECONDS = 24 * 3600
# Refresh this long before the token expires so a long sync never starts with a nearly dead token.
REFRESH_MARGIN_SECONDS = 15 * 60


class Clock(Protocol):
    def __call__(self) -> float: ...


class TokenProvider(Protocol):
    async def get(self) -> str: ...

    def invalidate(self) -> bool:
        """Forget the cached token. Returns True if a fresh one can be fetched."""
        ...


@dataclass
class StaticToken:
    token: str = field(repr=False)

    async def get(self) -> str:
        return self.token

    def invalidate(self) -> bool:
        return False


@dataclass
class ClientCredentialsToken:
    shop_domain: str
    client_id: str
    client_secret: str = field(repr=False)
    transport: httpx.AsyncBaseTransport | None = None
    clock: Clock | None = None
    _token: str | None = field(default=None, repr=False)
    _expires_at: float = 0.0
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def _now(self) -> float:
        return self.clock() if self.clock else time.monotonic()

    async def get(self) -> str:
        async with self._lock:
            if self._token is None or self._now() >= self._expires_at - REFRESH_MARGIN_SECONDS:
                await self._fetch()
            return must(self._token, "Shopify access token")

    def invalidate(self) -> bool:
        self._token = None
        self._expires_at = 0.0
        return True

    async def _fetch(self) -> None:
        url = f"https://{self.shop_domain}/admin/oauth/access_token"
        form = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }
        async with httpx.AsyncClient(transport=self.transport, timeout=30) as http:
            resp = await http.post(url, data=form)
        if resp.status_code in (400, 401, 403):
            raise ShopifyAuthError(
                f"Shopify refused the client credentials ({resp.status_code}). "
                "Check the client secret and that the app is installed on this store."
            )
        if resp.status_code >= 300:
            raise ShopifyError(f"Shopify token request failed ({resp.status_code})")
        body = resp.json()
        token = body.get("access_token")
        if not token:
            raise ShopifyAuthError("Shopify token response had no access_token")
        ttl = float(body.get("expires_in") or DEFAULT_TTL_SECONDS)
        self._token = str(token)
        self._expires_at = self._now() + ttl
