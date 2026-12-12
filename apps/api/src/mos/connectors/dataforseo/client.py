"""Minimal DataForSEO client: Google organic SERP, live mode, one task per call.

Auth is HTTP Basic with the API login and password, both read from Secret Manager. Every response
reports what DataForSEO charged (`cost`, USD); `Usage` adds it up so the connector can hold a budget.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

API = "https://api.dataforseo.com/v3"
SERP_PATH = "/serp/google/organic/live/regular"


class DataForSEOError(Exception):
    pass


class DataForSEOAuthError(DataForSEOError):
    """Wrong login or password (HTTP 401 or API status 40100/40101)."""


@dataclass
class Usage:
    calls: int = 0
    points: float = 0.0  # USD charged, as a float: the engine records it as `units` (unit "usd")
    cost_usd: Decimal = Decimal(0)


class DataForSEOClient:
    def __init__(
        self,
        login: str,
        password: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int = 3,
        backoff_seconds: float = 2.0,
    ) -> None:
        # Secret values often carry a trailing newline (`echo ... | gcloud secrets create`), which breaks
        # Basic auth; neither a login nor a password ends in whitespace.
        self._auth = httpx.BasicAuth(login.strip(), password.strip())
        self._transport = transport
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.usage = Usage()

    async def _post(self, path: str, body: list[dict[str, Any]]) -> dict[str, Any]:
        async with httpx.AsyncClient(
            base_url=API, auth=self._auth, transport=self._transport, timeout=300
        ) as http:
            for attempt in range(self.max_retries + 1):
                resp = await http.post(path, json=body)
                if resp.status_code == 401:
                    raise DataForSEOAuthError("DataForSEO rejected the login or password")
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    await asyncio.sleep(self.backoff_seconds * 2**attempt)
                    continue
                if resp.status_code >= 400:
                    raise DataForSEOError(f"DataForSEO HTTP {resp.status_code}")
                data: dict[str, Any] = resp.json()
                self.usage.calls += 1
                cost = Decimal(str(data.get("cost") or 0))
                self.usage.cost_usd += cost
                self.usage.points = float(self.usage.cost_usd)
                code = int(data.get("status_code") or 0)
                if code in (40100, 40101):
                    raise DataForSEOAuthError(str(data.get("status_message")))
                if code != 20000:
                    raise DataForSEOError(f"DataForSEO status {code}: {data.get('status_message')}")
                return data
        raise DataForSEOError("DataForSEO retries exhausted")  # pragma: no cover

    async def serp(
        self, *, keyword: str, location_code: int, language_code: str, device: str, depth: int
    ) -> dict[str, Any]:
        """Return the single task's first result (raises if the task itself failed)."""
        task = {
            "keyword": keyword,
            "location_code": location_code,
            "language_code": language_code,
            "device": device,
            "depth": depth,
            # Defaults to true from 21 Dec 2026 and adds a page's charge; we don't need it.
            "resolve_poisoned_results": False,
            # Google now links results through google.com/goto redirects. Live mode leaves them unresolved
            # unless asked (free, but adds up to 40 s; DataForSEO caps a task at 260 s).
            "resolve_goto_urls": True,
        }
        data = await self._post(SERP_PATH, [task])
        tasks = data.get("tasks") or []
        if not tasks:
            raise DataForSEOError("DataForSEO returned no task")
        t = tasks[0]
        if int(t.get("status_code") or 0) != 20000:
            raise DataForSEOError(f"DataForSEO task status {t.get('status_code')}: {t.get('status_message')}")
        results = t.get("result") or []
        if not results:
            raise DataForSEOError("DataForSEO task returned no result")
        result: dict[str, Any] = results[0]
        return result

    async def llm_response(
        self, *, platform: str, model: str, prompt: str, country: str | None, max_output_tokens: int = 2048
    ) -> dict[str, Any]:
        """One answer from an AI assistant's API (ChatGPT, Gemini, Perplexity, Claude) with web search on,
        via DataForSEO's LLM Responses (live). Returns the task's first result: text sections, citations
        (`annotations`), `search_results` and `money_spent`. These are API answers, which can differ from
        what the consumer apps show a signed-in person."""
        task: dict[str, Any] = {
            "user_prompt": prompt[:500],
            "model_name": model,
            "max_output_tokens": max_output_tokens,
        }
        if platform == "perplexity":
            if country:
                task["web_search_country_iso_code"] = country
        else:
            task["web_search"] = True
            if country and platform == "chat_gpt":
                task["web_search_country_iso_code"] = country
        data = await self._post(f"/ai_optimization/{platform}/llm_responses/live", [task])
        tasks = data.get("tasks") or []
        if not tasks:
            raise DataForSEOError("DataForSEO returned no task")
        t = tasks[0]
        if int(t.get("status_code") or 0) != 20000:
            raise DataForSEOError(f"DataForSEO task status {t.get('status_code')}: {t.get('status_message')}")
        results = t.get("result") or []
        if not results:
            raise DataForSEOError("DataForSEO task returned no result")
        result: dict[str, Any] = results[0]
        return result

    async def backlinks(self, endpoint: str, task: dict[str, Any]) -> dict[str, Any]:
        """One Backlinks API live call (`summary`, `referring_domains`, `anchors`, `domain_intersection`).
        Returns the task's first result: for list endpoints `items` and `total_count`. Backlinks API
        access needs its own activation on the DataForSEO account; without it the task fails with
        status 40204, which is raised as a plain-language `DataForSEOError`."""
        data = await self._post(f"/backlinks/{endpoint}/live", [task])
        tasks = data.get("tasks") or []
        if not tasks:
            raise DataForSEOError("DataForSEO returned no task")
        t = tasks[0]
        code = int(t.get("status_code") or 0)
        if code == 40204:
            raise DataForSEOError(
                "Backlinks API isn't active on this DataForSEO account (Plans and Subscriptions)"
            )
        if code != 20000:
            raise DataForSEOError(f"DataForSEO task status {code}: {t.get('status_message')}")
        results = t.get("result") or []
        if not results:
            raise DataForSEOError("DataForSEO task returned no result")
        result: dict[str, Any] = results[0]
        return result

    async def labs(self, endpoint: str, task: dict[str, Any]) -> dict[str, Any]:
        """One DataForSEO Labs (Google) live call, e.g. `competitors_domain`, `domain_rank_overview`,
        `domain_intersection`. Returns the task's first result (`items`, `total_count`); an empty
        result (a domain DataForSEO has no data for) comes back as `{"items": []}`."""
        data = await self._post(f"/dataforseo_labs/google/{endpoint}/live", [task])
        tasks = data.get("tasks") or []
        if not tasks:
            raise DataForSEOError("DataForSEO returned no task")
        t = tasks[0]
        code = int(t.get("status_code") or 0)
        if code != 20000:
            raise DataForSEOError(f"DataForSEO task status {code}: {t.get('status_message')}")
        results = t.get("result") or []
        result: dict[str, Any] = results[0] if results and results[0] else {"items": []}
        return result

    async def user_data(self) -> dict[str, Any]:
        async with httpx.AsyncClient(
            base_url=API, auth=self._auth, transport=self._transport, timeout=30
        ) as http:
            resp = await http.get("/appendix/user_data")
        if resp.status_code == 401:
            raise DataForSEOAuthError("DataForSEO rejected the login or password")
        if resp.status_code >= 400:
            raise DataForSEOError(f"DataForSEO HTTP {resp.status_code}")
        data: dict[str, Any] = resp.json()
        if int(data.get("status_code") or 0) in (40100, 40101):
            raise DataForSEOAuthError(str(data.get("status_message")))
        return data
