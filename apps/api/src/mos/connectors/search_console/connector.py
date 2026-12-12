"""Google Search Console connector: daily search performance through the Search Analytics API.

Two streams land in `raw_search_console`:
- `site_daily`: clicks, impressions, CTR and position per day x country x device (property totals).
- `page_query_daily`: the top MAX_PAGE_QUERY_ROWS page x query pairs per day, by clicks.

The API keeps 16 months, so the first run loads that much; later runs re-read OVERLAP days because
recent days are revised. dbt keeps, per brand and day, only the rows of the newest run. Search Console
reports in Pacific time and hides anonymised queries, so page x query rows never add up to site totals.
"""

from __future__ import annotations

import math
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

from mos.connectors.base import BaseConnector, Batch, ConnectionStatus, QuotaState, ValidationResult
from mos.connectors.search_console.client import (
    SearchConsoleAuthError,
    SearchConsoleClient,
    SearchConsoleError,
)

HISTORY_DAYS = 486  # ~16 months, the API's retention
OVERLAP = timedelta(days=3)
PAGE_SIZE = 25_000  # API maximum rows per request
MAX_PAGE_QUERY_ROWS = 5_000  # per day; the long tail is noise for reporting and costly to store
BATCH_ROWS = 20_000


def _ts(day: date) -> str:
    return datetime(day.year, day.month, day.day, tzinfo=UTC).isoformat()


def _metrics(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "clicks": r.get("clicks"),
        "impressions": r.get("impressions"),
        "ctr": r.get("ctr"),
        "position": r.get("position"),
    }


def site_row(site: str, r: dict[str, Any]) -> dict[str, Any]:
    day, country, device = r["keys"]
    return {
        "id": f"{day}:{country}:{device}",
        "updated_at": _ts(date.fromisoformat(day)),
        "site_url": site,
        "date": day,
        "country": country,
        "device": device,
        **_metrics(r),
    }


def page_query_row(site: str, day: date, rank: int, r: dict[str, Any]) -> dict[str, Any]:
    page, query = r["keys"]
    return {
        "id": f"{day.isoformat()}:{rank}",
        "updated_at": _ts(day),
        "site_url": site,
        "date": day.isoformat(),
        "rank": rank,
        "page": page,
        "query": query,
        **_metrics(r),
    }


def validate_row(row: dict[str, Any]) -> str | None:
    try:
        date.fromisoformat(str(row.get("date")))
    except ValueError:
        return "invalid date"
    for k in ("clicks", "impressions"):
        v = row.get(k)
        if not isinstance(v, (int, float)) or v < 0 or not math.isfinite(v):
            return f"invalid {k}"
    for k in ("ctr", "position"):
        v = row.get(k)
        if v is not None and (not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0):
            return f"invalid {k}"
    return None


class SearchConsoleConnector(BaseConnector):
    key = "search_console"

    def __init__(self, client: SearchConsoleClient, *, today: date | None = None) -> None:
        self.client = client
        self._today = today

    def today(self) -> date:
        return self._today or datetime.now(UTC).date()

    async def test_connection(self) -> ConnectionStatus:
        try:
            info = await self.client.site()
        except SearchConsoleAuthError:
            return ConnectionStatus.ERROR
        except SearchConsoleError:
            return ConnectionStatus.DEGRADED
        if info.get("permissionLevel") in (None, "siteUnverifiedUser"):
            return ConnectionStatus.ERROR
        return ConnectionStatus.CONNECTED

    async def scopes_granted(self) -> list[str]:
        info = await self.client.site()
        level = info.get("permissionLevel")
        return [str(level)] if level else []

    # ---- reads ------------------------------------------------------------------------------
    async def _site_rows(self, start: date, end: date) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        start_row = 0
        while True:
            page = await self.client.search_analytics(
                {
                    "startDate": start.isoformat(),
                    "endDate": end.isoformat(),
                    "dimensions": ["date", "country", "device"],
                    "type": "web",
                    "dataState": "all",
                    "rowLimit": PAGE_SIZE,
                    "startRow": start_row,
                }
            )
            rows.extend(site_row(self.client.site_url, r) for r in page)
            if len(page) < PAGE_SIZE:
                return rows
            start_row += PAGE_SIZE

    async def _page_query_rows(self, day: date) -> list[dict[str, Any]]:
        page = await self.client.search_analytics(
            {
                "startDate": day.isoformat(),
                "endDate": day.isoformat(),
                "dimensions": ["page", "query"],
                "type": "web",
                "dataState": "all",
                "rowLimit": MAX_PAGE_QUERY_ROWS,
            }
        )
        return [page_query_row(self.client.site_url, day, i + 1, r) for i, r in enumerate(page)]

    async def _window(self, start: date, end: date, cursor: dict[str, Any]) -> AsyncIterator[Batch]:
        if start > end:
            return
        # Site totals: one paged request per 90 days keeps responses small.
        chunk = start
        while chunk <= end:
            chunk_end = min(chunk + timedelta(days=89), end)
            yield self.label(Batch("site_daily", await self._site_rows(chunk, chunk_end), dict(cursor)))
            chunk = chunk_end + timedelta(days=1)
        rows: list[dict[str, Any]] = []
        total = (end - start).days + 1
        await self.report_progress(0, total)
        day = start
        while day <= end:
            rows.extend(await self._page_query_rows(day))
            await self.report_progress((day - start).days + 1, total)
            if len(rows) >= BATCH_ROWS:
                yield self.label(Batch("page_query_daily", rows, dict(cursor)))
                rows = []
            day += timedelta(days=1)
        # The cursor only moves once the whole window is in the sink.
        yield self.label(Batch("page_query_daily", rows, {**cursor, "loaded_through": end.isoformat()}))

    async def backfill(self, start: datetime, end: datetime) -> AsyncIterator[Batch]:
        earliest = self.today() - timedelta(days=HISTORY_DAYS)
        last = min(end.date() - timedelta(days=1), self.today() - timedelta(days=1))
        async for batch in self._window(max(start.date(), earliest), last, {}):
            batch.cursor = {}
            yield batch

    async def incremental_sync(self, cursor: dict[str, Any] | None) -> AsyncIterator[Batch]:
        cursor = dict(cursor or {})
        end = self.today() - timedelta(days=1)
        earliest = self.today() - timedelta(days=HISTORY_DAYS)
        through = cursor.get("loaded_through")
        start = max(date.fromisoformat(through) - OVERLAP, earliest) if through else earliest
        async for batch in self._window(start, end, cursor):
            yield batch

    def validate(self, batch: Batch) -> ValidationResult:
        valid: list[dict[str, Any]] = []
        rejected: list[tuple[dict[str, Any], str]] = []
        seen: set[str] = set()
        for row in batch.rows:
            reason = validate_row(row)
            if reason is None and row["id"] in seen:
                reason = "duplicate id in batch"
            if reason:
                rejected.append((row, reason))
            else:
                seen.add(row["id"])
                valid.append(row)
        return ValidationResult(valid, rejected)

    async def quota_state(self) -> QuotaState:
        return QuotaState(unit="requests", used=self.client.usage.points, limit=None)
