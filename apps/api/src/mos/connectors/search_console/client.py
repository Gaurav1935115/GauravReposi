"""Minimal Search Console API client (Search Analytics + site lookup).

Auth uses the runtime service account (Application Default Credentials) with the read-only scope; the
property owner grants that account "Restricted" access in Search Console. No secret is stored.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

API = "https://searchconsole.googleapis.com/webmasters/v3"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"

TokenSource = Callable[[], Awaitable[str]]


class SearchConsoleError(Exception):
    pass


class SearchConsoleAuthError(SearchConsoleError):
    """The service account has no access to the property (403) or credentials are missing (401)."""


@dataclass
class Usage:
    calls: int = 0
    points: float = 0.0


def adc_token_source() -> TokenSource:  # pragma: no cover - needs real Google credentials
    import google.auth
    import google.auth.transport.requests

    creds, _ = google.auth.default(scopes=[SCOPE])

    def _refresh() -> str:
        if not creds.valid:
            creds.refresh(google.auth.transport.requests.Request())  # type: ignore[no-untyped-call]
        return str(creds.token)

    async def token() -> str:
        return await asyncio.to_thread(_refresh)

    return token


class SearchConsoleClient:
    def __init__(
        self,
        site_url: str,
        token: TokenSource,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int = 3,
        backoff_seconds: float = 2.0,
    ) -> None:
        self.site_url = site_url
        self._token = token
        self._transport = transport
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.usage = Usage()

    def _site_path(self) -> str:
        return f"{API}/sites/{quote(self.site_url, safe='')}"

    async def _request(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        async with httpx.AsyncClient(transport=self._transport, timeout=60) as http:
            for attempt in range(self.max_retries + 1):
                headers = {"Authorization": f"Bearer {await self._token()}"}
                resp = await http.request(method, url, json=body, headers=headers)
                self.usage.calls += 1
                self.usage.points += 1
                if resp.status_code in (401, 403):
                    raise SearchConsoleAuthError(f"HTTP {resp.status_code} for {self.site_url}")
                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempt < self.max_retries:
                        await asyncio.sleep(self.backoff_seconds * 2**attempt)
                        continue
                if resp.status_code >= 400:
                    raise SearchConsoleError(f"HTTP {resp.status_code} for {self.site_url}")
                data: dict[str, Any] = resp.json()
                return data
        raise SearchConsoleError("unreachable")  # pragma: no cover

    async def site(self) -> dict[str, Any]:
        return await self._request("GET", self._site_path())

    async def search_analytics(self, body: dict[str, Any]) -> list[dict[str, Any]]:
        data = await self._request("POST", f"{self._site_path()}/searchAnalytics/query", body)
        rows: list[dict[str, Any]] = data.get("rows", [])
        return rows
