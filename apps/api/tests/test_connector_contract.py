from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from mos.connectors.base import (
    BaseConnector,
    Batch,
    ConnectionStatus,
    DataStatus,
    QuotaState,
    ValidationResult,
)


class MockShopify(BaseConnector):
    key = "shopify"
    is_mock = True

    async def test_connection(self) -> ConnectionStatus:
        return ConnectionStatus.CONNECTED

    async def scopes_granted(self) -> list[str]:
        return ["read_orders"]

    async def backfill(self, start: datetime, end: datetime) -> AsyncIterator[Batch]:  # type: ignore[override]
        yield self.label(Batch("orders", [{"id": 1}], {"until": end.isoformat()}))

    async def incremental_sync(self, cursor: dict[str, Any] | None) -> AsyncIterator[Batch]:  # type: ignore[override]
        yield self.label(Batch("orders", [], cursor or {}))

    def validate(self, batch: Batch) -> ValidationResult:
        return ValidationResult(
            [r for r in batch.rows if "id" in r], [(r, "missing id") for r in batch.rows if "id" not in r]
        )

    async def quota_state(self) -> QuotaState:
        return QuotaState("points", 0, 20000)


async def test_mock_connector_always_labels_mock() -> None:
    c = MockShopify()
    batches = [b async for b in c.backfill(datetime(2026, 1, 1), datetime(2026, 1, 2))]
    assert batches and all(b.data_status is DataStatus.MOCK for b in batches)
