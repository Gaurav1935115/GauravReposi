"""Contract every integration implements (docs/API_INTEGRATIONS.md §3)."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class DataStatus(StrEnum):
    LIVE = "live"
    CACHED = "cached"
    ESTIMATED = "estimated"
    THIRD_PARTY_ESTIMATE = "third_party_estimate"
    UNAVAILABLE = "unavailable"
    MOCK = "mock"


class ConnectionStatus(StrEnum):
    CONNECTED = "connected"
    DEGRADED = "degraded"
    ERROR = "error"
    DISCONNECTED = "disconnected"


@dataclass
class Batch:
    stream: str
    rows: list[dict[str, Any]]
    cursor: dict[str, Any]
    data_status: DataStatus = DataStatus.LIVE
    fetched_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class ValidationResult:
    valid_rows: list[dict[str, Any]]
    rejected: list[tuple[dict[str, Any], str]]

    @property
    def ok(self) -> bool:
        return not self.rejected


@dataclass
class QuotaState:
    unit: str  # "points", "operations", "tokens", "usd"
    used: float
    limit: float | None
    resets_at: datetime | None = None


class BaseConnector(ABC):
    key: str
    is_mock: bool = False
    # Set by the sync engine; long-running connectors call `report_progress` so the UI can show it.
    progress_hook: Callable[[int, int], Awaitable[None]] | None = None

    async def report_progress(self, done: int, total: int) -> None:
        if self.progress_hook is not None:
            await self.progress_hook(done, total)

    @abstractmethod
    async def test_connection(self) -> ConnectionStatus: ...

    @abstractmethod
    async def scopes_granted(self) -> list[str]: ...

    @abstractmethod
    def backfill(self, start: datetime, end: datetime) -> AsyncIterator[Batch]: ...

    @abstractmethod
    def incremental_sync(self, cursor: dict[str, Any] | None) -> AsyncIterator[Batch]: ...

    @abstractmethod
    def validate(self, batch: Batch) -> ValidationResult: ...

    @abstractmethod
    async def quota_state(self) -> QuotaState: ...

    def label(self, batch: Batch) -> Batch:
        """Mock connectors can never emit anything but MOCK data (CLAUDE.md rule 6)."""
        if self.is_mock:
            batch.data_status = DataStatus.MOCK
        return batch
