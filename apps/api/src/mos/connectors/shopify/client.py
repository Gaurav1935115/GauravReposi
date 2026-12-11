"""Shopify Admin GraphQL client with cost-based throttling.

Shopify Plus: 20,000-point bucket restoring at 1,000 points/s; any single query ≤ 1,000 points
(shopify.dev/docs/apps/build/apis/graphql-admin/rate-limits). We read `extensions.cost` on every
response and wait before the next call if the bucket can't cover the last query's cost.
"""

import asyncio
import secrets
from dataclasses import dataclass, field
from typing import Any

import httpx

API_VERSION = "2026-10"


class ShopifyError(Exception):
    pass


class ShopifyAuthError(ShopifyError):
    pass


@dataclass
class Usage:
    calls: int = 0
    points: float = 0.0
    throttled: int = 0


@dataclass
class ShopifyClient:
    shop_domain: str  # e.g. etravelsim.myshopify.com
    access_token: str = field(repr=False)
    api_version: str = API_VERSION
    transport: httpx.AsyncBaseTransport | None = None
    max_retries: int = 5
    usage: Usage = field(default_factory=Usage)
    _available: float | None = None
    _restore_rate: float = 50.0
    _last_cost: float = 0.0

    @property
    def endpoint(self) -> str:
        return f"https://{self.shop_domain}/admin/api/{self.api_version}/graphql.json"

    async def _wait_for_budget(self) -> None:
        if self._available is not None and self._last_cost > self._available:
            await asyncio.sleep((self._last_cost - self._available) / self._restore_rate)

    async def query(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {"X-Shopify-Access-Token": self.access_token, "Content-Type": "application/json"}
        async with httpx.AsyncClient(transport=self.transport, timeout=60) as http:
            for attempt in range(self.max_retries + 1):
                await self._wait_for_budget()
                resp = await http.post(
                    self.endpoint, json={"query": query, "variables": variables or {}}, headers=headers
                )
                self.usage.calls += 1
                if resp.status_code in (401, 403):
                    raise ShopifyAuthError(f"Shopify rejected credentials ({resp.status_code})")
                if resp.status_code == 429 or resp.status_code >= 500:
                    await asyncio.sleep(_backoff(attempt, resp.headers.get("Retry-After")))
                    continue
                resp.raise_for_status()
                body: dict[str, Any] = resp.json()
                self._track_cost(body)
                errors = body.get("errors") or []
                if any((e.get("extensions") or {}).get("code") == "THROTTLED" for e in errors):
                    self.usage.throttled += 1
                    await asyncio.sleep(_backoff(attempt, None))
                    continue
                if errors:
                    raise ShopifyError("; ".join(str(e.get("message")) for e in errors))
                data: dict[str, Any] = body["data"]
                return data
        raise ShopifyError("Shopify request failed after retries")

    def _track_cost(self, body: dict[str, Any]) -> None:
        cost = (body.get("extensions") or {}).get("cost") or {}
        throttle = cost.get("throttleStatus") or {}
        self._last_cost = float(cost.get("requestedQueryCost") or 0)
        self.usage.points += float(cost.get("actualQueryCost") or 0)
        if throttle:
            self._available = float(throttle.get("currentlyAvailable", 0))
            self._restore_rate = float(throttle.get("restoreRate", self._restore_rate)) or 50.0


def _backoff(attempt: int, retry_after: str | None) -> float:
    if retry_after:
        try:
            return float(retry_after)
        except ValueError:
            pass
    return float(min(30.0, (2**attempt) * 0.5 + secrets.randbelow(1000) / 1000))
