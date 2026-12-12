"""Integration hub tables (docs/DATABASE_SCHEMA.md §1 'Integration hub')."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin


class IntegrationConnection(IdMixin, TimestampMixin, Base):
    __tablename__ = "integration_connections"
    __table_args__ = (UniqueConstraint("brand_id", "integration_key", "external_account_id"),)
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    integration_key: Mapped[str] = mapped_column(String(64))  # shopify, google_ads, ga4, ...
    external_account_id: Mapped[str] = mapped_column(String(255))  # e.g. shop domain, Ads customer id
    display_name: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(16), default="disconnected")
    automation_level: Mapped[int] = mapped_column(Integer, default=1)  # read-only until raised deliberately
    secret_ref: Mapped[str] = mapped_column(String(512))  # pointer into the secret store, never the secret
    scopes_granted: Mapped[list[str]] = mapped_column(ARRAY(String(128)), default=list)
    sync_frequency_minutes: Mapped[int] = mapped_column(Integer, default=15)
    cursor: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    backfill_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Lease held by the worker running a sync; expired leases can be taken over.
    sync_lock_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_message: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class SyncRun(IdMixin, Base):
    __tablename__ = "sync_runs"
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))  # backfill | incremental | manual
    status: Mapped[str] = mapped_column(
        String(16), default="running"
    )  # running | succeeded | partial | failed
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rows_in: Mapped[int] = mapped_column(BigInteger, default=0)
    rows_valid: Mapped[int] = mapped_column(BigInteger, default=0)
    rows_rejected: Mapped[int] = mapped_column(BigInteger, default=0)
    # Progress the connector reports while it runs (e.g. keywords checked of total); null if it doesn't.
    progress_done: Mapped[int | None] = mapped_column(Integer)
    progress_total: Mapped[int | None] = mapped_column(Integer)
    cursor_before: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    cursor_after: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SyncError(IdMixin, Base):
    __tablename__ = "sync_errors"
    sync_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sync_runs.id", ondelete="CASCADE"), index=True)
    error_class: Mapped[str] = mapped_column(String(64))  # validation | api | sink | internal
    message: Mapped[str] = mapped_column(Text)  # always redacted
    record_ref: Mapped[str | None] = mapped_column(String(255))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ApiUsage(IdMixin, Base):
    __tablename__ = "api_usage"
    __table_args__ = (UniqueConstraint("connection_id", "day", "unit"),)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date)
    unit: Mapped[str] = mapped_column(String(32))  # points | operations | tokens | requests
    calls: Mapped[int] = mapped_column(BigInteger, default=0)
    units: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=0)


class DataQualityCheck(IdMixin, Base):
    __tablename__ = "data_quality_checks"
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True
    )
    sync_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sync_runs.id", ondelete="SET NULL"))
    check_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(8))  # pass | warn | fail
    observed: Mapped[str] = mapped_column(String(255), default="")
    expected: Mapped[str] = mapped_column(String(255), default="")
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookEvent(Base):
    """Idempotency ledger for inbound webhooks."""

    __tablename__ = "webhook_events"
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("integration_connections.id", ondelete="CASCADE"), index=True
    )
    topic: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str | None] = mapped_column(String(128))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
