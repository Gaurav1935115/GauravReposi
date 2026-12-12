"""State of the Action Centre rules run, shared by the API ("Run now") and the worker, in Redis.

One run at a time: `try_start` takes a lock that expires after LOCK_SECONDS in case a worker dies.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Protocol, cast

KEY = "mos:recommendations:run"
LOCK_SECONDS = 30 * 60
KEEP_SECONDS = 7 * 24 * 3600


class Store(Protocol):
    async def get(self, key: str) -> Any: ...
    async def set(self, key: str, value: str, *, ex: int | None = None) -> Any: ...


def redis_store() -> Store:  # pragma: no cover - needs Redis
    import redis.asyncio as aioredis

    from mos.config import get_settings

    return cast(Store, aioredis.from_url(get_settings().redis_url))


def _now() -> str:
    return datetime.now(UTC).isoformat()


async def get(store: Store) -> dict[str, Any] | None:
    raw = await store.get(KEY)
    return json.loads(raw) if raw else None


async def try_start(store: Store, trigger: str) -> bool:
    """Mark a run as started unless one is already running. Returns False if one is."""
    state = await get(store)
    if state and state.get("status") in ("queued", "running"):
        started = datetime.fromisoformat(state["started_at"])
        if (datetime.now(UTC) - started).total_seconds() < LOCK_SECONDS:
            return False
    value = json.dumps({"status": "queued", "trigger": trigger, "started_at": _now()})
    await store.set(KEY, value, ex=KEEP_SECONDS)
    return True


async def mark(store: Store, status: str, result: dict[str, Any] | None = None) -> None:
    state = await get(store) or {"trigger": "schedule", "started_at": _now()}
    state["status"] = status
    if status in ("done", "failed"):
        state["finished_at"] = _now()
    if result is not None:
        state["result"] = result
    await store.set(KEY, json.dumps(state), ex=KEEP_SECONDS)
