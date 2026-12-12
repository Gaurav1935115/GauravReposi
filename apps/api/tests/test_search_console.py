import json
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from mos.connectors.base import Batch, ConnectionStatus
from mos.connectors.search_console import connector as gsc
from mos.connectors.search_console.client import SearchConsoleAuthError, SearchConsoleClient

TODAY = date(2026, 12, 11)


async def token() -> str:
    return "t"


def make(handler: Any, **kw: Any) -> gsc.SearchConsoleConnector:
    client = SearchConsoleClient(
        "sc-domain:matrix.in", token, transport=httpx.MockTransport(handler), backoff_seconds=0, **kw
    )
    return gsc.SearchConsoleConnector(client, today=TODAY)


def analytics_handler(seen: list[dict[str, Any]]) -> Any:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["Authorization"] == "Bearer t"
        assert "sites/sc-domain%3Amatrix.in/" in str(req.url)
        body = json.loads(req.content)
        seen.append(body)
        if body["dimensions"] == ["date", "country", "device"]:
            if body["startRow"] > 0:
                return httpx.Response(200, json={})
            return httpx.Response(
                200,
                json={
                    "rows": [
                        {
                            "keys": [body["startDate"], "ind", "MOBILE"],
                            "clicks": 10,
                            "impressions": 200,
                            "ctr": 0.05,
                            "position": 7.5,
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "rows": [
                    {
                        "keys": ["https://matrix.in/a", "usa esim"],
                        "clicks": 3,
                        "impressions": 40,
                        "ctr": 0.075,
                        "position": 4.0,
                    },
                    {
                        "keys": ["https://matrix.in/b", "roaming"],
                        "clicks": 1,
                        "impressions": 9,
                        "ctr": 0.11,
                        "position": 9.0,
                    },
                ]
            },
        )

    return handler


async def collect(it: Any) -> list[Batch]:
    return [b async for b in it]


async def test_first_sync_loads_16_months_and_sets_cursor_last() -> None:
    seen: list[dict[str, Any]] = []
    batches = await collect(make(analytics_handler(seen)).incremental_sync(None))
    site = [b for b in batches if b.stream == "site_daily"]
    assert seen[0]["startDate"] == "2025-08-12"  # TODAY - 486 days
    assert seen[0]["dataState"] == "all"
    assert len(site) == 6  # 486 days in 90-day chunks
    days = [s for s in seen if s["dimensions"] == ["page", "query"]]
    assert len(days) == 486 and days[-1]["endDate"] == "2026-12-10"
    assert all(b.cursor.get("loaded_through") is None for b in batches[:-1])
    assert batches[-1].cursor["loaded_through"] == "2026-12-10"
    row = site[0].rows[0]
    assert row["id"] == "2025-08-12:ind:MOBILE" and row["clicks"] == 10


async def test_later_sync_rereads_overlap_only() -> None:
    seen: list[dict[str, Any]] = []
    conn = make(analytics_handler(seen))
    batches = await collect(conn.incremental_sync({"loaded_through": "2026-12-09"}))
    assert seen[0]["startDate"] == "2026-12-06" and seen[0]["endDate"] == "2026-12-10"
    pq = [r for b in batches if b.stream == "page_query_daily" for r in b.rows]
    assert len(pq) == 10  # 5 days x 2 rows
    assert pq[0]["id"] == "2026-12-06:1" and pq[0]["query"] == "usa esim" and pq[1]["rank"] == 2
    assert batches[-1].cursor == {"loaded_through": "2026-12-10"}


async def test_reports_days_loaded_as_progress() -> None:
    progress: list[tuple[int, int]] = []

    async def hook(done: int, total: int) -> None:
        progress.append((done, total))

    conn = make(analytics_handler([]))
    conn.progress_hook = hook
    await collect(conn.incremental_sync({"loaded_through": "2026-12-09"}))
    assert progress == [(0, 5), (1, 5), (2, 5), (3, 5), (4, 5), (5, 5)]


async def test_caught_up_cursor_still_rereads_recent_days() -> None:
    seen: list[dict[str, Any]] = []
    await collect(make(analytics_handler(seen)).incremental_sync({"loaded_through": "2026-12-10"}))
    assert seen[0]["startDate"] == "2026-12-07"


async def test_backfill_window_is_clamped_and_leaves_cursor_alone() -> None:
    seen: list[dict[str, Any]] = []
    start = datetime(2020, 1, 1, tzinfo=UTC)
    end = datetime(2025, 9, 1, tzinfo=UTC)
    batches = await collect(make(analytics_handler(seen)).backfill(start, end))
    assert seen[0]["startDate"] == "2025-08-12" and seen[0]["endDate"] == "2025-08-31"
    assert all(b.cursor == {} for b in batches)


def test_validate_rejects_bad_metrics_and_duplicates() -> None:
    conn = make(analytics_handler([]))
    good = gsc.site_row(
        "p",
        {
            "keys": ["2026-12-01", "usa", "DESKTOP"],
            "clicks": 1,
            "impressions": 2,
            "ctr": 0.5,
            "position": 1.0,
        },
    )
    neg = {**good, "id": "x", "clicks": -1}
    nan = {**good, "id": "y", "position": float("nan")}
    baddate = {**good, "id": "z", "date": "yesterday"}
    res = conn.validate(Batch("site_daily", [good, good, neg, nan, baddate], {}))
    assert res.valid_rows == [good]
    assert [r for _, r in res.rejected] == [
        "duplicate id in batch",
        "invalid clicks",
        "invalid position",
        "invalid date",
    ]


async def test_connection_status_from_permission_level() -> None:
    def site(level: str | None, status: int = 200) -> Any:
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(status, json={"permissionLevel": level} if level else {})

        return handler

    assert await make(site("siteRestrictedUser")).test_connection() == ConnectionStatus.CONNECTED
    assert await make(site("siteRestrictedUser")).scopes_granted() == ["siteRestrictedUser"]
    assert await make(site("siteUnverifiedUser")).test_connection() == ConnectionStatus.ERROR
    assert await make(site(None, 403)).test_connection() == ConnectionStatus.ERROR
    assert await make(site(None, 500), max_retries=0).test_connection() == ConnectionStatus.DEGRADED


async def test_retries_rate_limits_then_fails_on_auth() -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429) if calls["n"] < 3 else httpx.Response(200, json={"rows": []})

    conn = make(handler)
    assert await conn.client.search_analytics({}) == []
    assert calls["n"] == 3 and conn.client.usage.calls == 3

    with pytest.raises(SearchConsoleAuthError):
        await make(lambda r: httpx.Response(403)).client.site()
