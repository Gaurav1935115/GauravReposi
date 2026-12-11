"""Shopify connector: bulk-operation backfill, cursor-based incremental sync for orders and products."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from mos.connectors.base import (
    BaseConnector,
    Batch,
    ConnectionStatus,
    QuotaState,
    ValidationResult,
)
from mos.connectors.shopify import queries
from mos.connectors.shopify.bulk import assemble_orders_async
from mos.connectors.shopify.client import ShopifyAuthError, ShopifyClient, ShopifyError
from mos.connectors.shopify.transform import order_row, product_row, validate_order

BATCH_SIZE = 500
# Re-read a small overlap on every incremental run so orders updated in the same second aren't missed.
OVERLAP = timedelta(minutes=2)
# A brand-new connection's first incremental run only looks back this far. History is loaded by the bulk
# backfill ("Import history"); paging a whole store (~1M orders) through the normal API takes many hours.
INITIAL_LOOKBACK = timedelta(days=3)
# Incremental runs never reach back further than this, even with an old cursor (e.g. a run left over from
# before INITIAL_LOOKBACK existed, or a long outage). Older gaps are filled by "Import history".
MAX_CATCH_UP = timedelta(days=30)


def _fmt(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class ShopifyConnector(BaseConnector):
    key = "shopify"

    def __init__(
        self,
        client: ShopifyClient,
        *,
        pii_key: bytes,
        poll_seconds: float = 10.0,
        download_transport: httpx.AsyncBaseTransport | None = None,
        customer_ids: bool | None = False,
    ) -> None:
        self.client = client
        # Requires the read_customers scope. None = detect from the scopes the app was granted.
        self.customer_ids = customer_ids
        self.pii_key = pii_key
        self.poll_seconds = poll_seconds
        self.download_transport = download_transport

    async def test_connection(self) -> ConnectionStatus:
        try:
            await self.client.query(queries.SHOP_INFO)
        except ShopifyAuthError:
            return ConnectionStatus.ERROR
        except ShopifyError:
            return ConnectionStatus.DEGRADED
        return ConnectionStatus.CONNECTED

    async def _customer_ids(self) -> bool:
        if self.customer_ids is None:
            self.customer_ids = "read_customers" in await self.scopes_granted()
        return self.customer_ids

    async def scopes_granted(self) -> list[str]:
        data = await self.client.query("{ currentAppInstallation { accessScopes { handle } } }")
        return sorted(s["handle"] for s in data["currentAppInstallation"]["accessScopes"])

    # ---- backfill -----------------------------------------------------------------------
    async def backfill(self, start: datetime, end: datetime) -> AsyncIterator[Batch]:
        search = f"created_at:>='{_fmt(start)}' AND created_at:<'{_fmt(end)}'"
        inner = queries.orders_bulk_inner(search, customer_ids=await self._customer_ids())
        data = await self.client.query(queries.BULK_RUN, {"q": inner})
        result = data["bulkOperationRunQuery"]
        if result["userErrors"]:
            raise ShopifyError("; ".join(e["message"] for e in result["userErrors"]))
        op_id = result["bulkOperation"]["id"]
        url = await self._await_bulk(op_id)
        rows: list[dict[str, Any]] = []
        if url:
            async for node in assemble_orders_async(self._download_lines(url)):
                rows.append(order_row(node, pii_key=self.pii_key))
                if len(rows) >= BATCH_SIZE:
                    yield self.label(Batch("orders", rows, {"backfill_until": _fmt(end)}))
                    rows = []
        yield self.label(Batch("orders", rows, {"backfill_until": _fmt(end)}))

    async def _await_bulk(self, op_id: str) -> str | None:
        while True:
            op = (await self.client.query(queries.BULK_STATUS, {"id": op_id}))["bulkOperation"]
            status = op["status"]
            if status == "COMPLETED":
                url: str | None = op.get("url")  # None when the window has no orders
                return url
            if status in ("FAILED", "CANCELED", "EXPIRED"):
                raise ShopifyError(f"bulk operation {status}: {op.get('errorCode')}")
            await asyncio.sleep(self.poll_seconds)

    async def _download_lines(self, url: str) -> AsyncIterator[str]:
        # Large files stream for minutes; only a stalled read (no bytes for 5 min) is treated as a failure.
        timeout = httpx.Timeout(connect=30, read=300, write=30, pool=30)
        async with httpx.AsyncClient(transport=self.download_transport, timeout=timeout) as http:
            async with http.stream("GET", url) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    yield line

    # ---- incremental ----------------------------------------------------------------------
    async def incremental_sync(self, cursor: dict[str, Any] | None) -> AsyncIterator[Batch]:
        cursor = dict(cursor or {})
        async for batch in self._paged(
            "orders",
            queries.orders_page(customer_ids=await self._customer_ids()),
            cursor,
            "orders_updated_at",
            page=10,
        ):
            yield batch
        async for batch in self._paged(
            "products", queries.PRODUCTS_PAGE, cursor, "products_updated_at", page=25
        ):
            yield batch

    async def _paged(
        self, stream: str, doc: str, cursor: dict[str, Any], key: str, page: int
    ) -> AsyncIterator[Batch]:
        since_raw = cursor.get(key)
        now = datetime.now(UTC)
        if since_raw:
            since = max(datetime.fromisoformat(since_raw) - OVERLAP, now - MAX_CATCH_UP)
        else:
            since = now - INITIAL_LOOKBACK
        q = f"updated_at:>='{_fmt(since)}'"
        after: str | None = None
        high = since_raw
        rows: list[dict[str, Any]] = []
        while True:
            data = (await self.client.query(doc, {"first": page, "after": after, "q": q}))[stream]
            for node in data["nodes"]:
                row = order_row(node, pii_key=self.pii_key) if stream == "orders" else product_row(node)
                rows.append(row)
                if not high or row["updated_at"] > high:
                    high = row["updated_at"]
            if len(rows) >= BATCH_SIZE or not data["pageInfo"]["hasNextPage"]:
                if high:
                    cursor[key] = high.replace("Z", "+00:00")
                yield self.label(Batch(stream, rows, dict(cursor)))
                rows = []
            if not data["pageInfo"]["hasNextPage"]:
                break
            after = data["pageInfo"]["endCursor"]

    # ---- validation & quota ---------------------------------------------------------------
    def validate(self, batch: Batch) -> ValidationResult:
        valid: list[dict[str, Any]] = []
        rejected: list[tuple[dict[str, Any], str]] = []
        seen: set[str] = set()
        for row in batch.rows:
            reason = (
                validate_order(row) if batch.stream == "orders" else (None if row.get("id") else "missing id")
            )
            if reason is None and row["id"] in seen:
                reason = "duplicate id in batch"
            if reason:
                rejected.append((row, reason))
            else:
                seen.add(row["id"])
                valid.append(row)
        return ValidationResult(valid, rejected)

    async def quota_state(self) -> QuotaState:
        return QuotaState(unit="points", used=self.client.usage.points, limit=None)
