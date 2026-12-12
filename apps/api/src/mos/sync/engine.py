"""Runs one sync for one connection: validate → sink → checkpoint → record usage and data quality.

Every run is recorded in `sync_runs`; rejected rows go to `sync_errors` (redacted); the connection's
status, last success/error and cursor are updated so the Integrations page reflects reality.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mos.connectors.base import BaseConnector, Batch
from mos.connectors.dataforseo.client import DataForSEOAuthError
from mos.connectors.search_console.client import SearchConsoleAuthError
from mos.connectors.shopify.client import ShopifyAuthError
from mos.errors import must
from mos.models import ApiUsage, Brand, DataQualityCheck, IntegrationConnection, SyncError, SyncRun
from mos.secrets import SecretNotFound
from mos.security.redaction import redact_text
from mos.sinks import Sink

MAX_ERRORS_STORED = 100
LEASE_MINUTES = 180


class SyncSkipped(Exception):
    """Another run holds the lock for this connection."""


async def run_sync(
    db: AsyncSession,
    connection_id: uuid.UUID,
    *,
    kind: str,
    connector_factory: Callable[[IntegrationConnection], BaseConnector],
    sink: Sink,
    window: tuple[datetime, datetime] | None = None,
) -> SyncRun:
    leased = await db.scalar(
        text(
            "update integration_connections set sync_lock_until = now() + make_interval(mins => :m) "
            "where id = :id and (sync_lock_until is null or sync_lock_until < now()) returning id"
        ),
        {"id": connection_id, "m": LEASE_MINUTES},
    )
    await db.commit()
    if leased is None:
        raise SyncSkipped(str(connection_id))
    conn = must(await db.get(IntegrationConnection, connection_id), "connection")
    brand = must(await db.get(Brand, conn.brand_id), "brand")
    now = datetime.now(UTC)
    run = SyncRun(
        connection_id=conn.id,
        kind=kind,
        cursor_before=dict(conn.cursor or {}),
        window_start=window[0] if window else None,
        window_end=window[1] if window else None,
    )
    db.add(run)
    conn.last_sync_started_at = now
    await db.commit()

    errors_stored = 0
    truncated = 0
    connector: BaseConnector | None = None
    try:
        connector = connector_factory(conn)

        progress_lock = asyncio.Lock()  # connectors may report from concurrent tasks; one commit at a time

        async def progress(done: int, total: int) -> None:
            async with progress_lock:
                run.progress_done, run.progress_total = done, total
                await db.commit()

        connector.progress_hook = progress
        if hasattr(connector, "month_spent_usd"):
            # Budget-capped connectors start from what this connection already spent this month.
            connector.month_spent_usd = await month_spend(db, conn.id, now.date())
        batches: AsyncIterator[Batch] = (
            connector.backfill(*window)
            if kind == "backfill" and window
            else connector.incremental_sync(conn.cursor)
        )
        async for batch in batches:
            result = connector.validate(batch)
            run.rows_in += len(batch.rows)
            run.rows_valid += len(result.valid_rows)
            run.rows_rejected += len(result.rejected)
            truncated += sum(1 for r in result.valid_rows if r.get("line_items_truncated"))
            sink.write(
                brand_slug=brand.slug,
                source=conn.integration_key,
                stream=batch.stream,
                rows=result.valid_rows,
                sync_run_id=str(run.id),
            )
            for row, reason in result.rejected:
                if errors_stored < MAX_ERRORS_STORED:
                    db.add(
                        SyncError(
                            sync_run_id=run.id,
                            error_class="validation",
                            message=reason,
                            record_ref=str(row.get("id")),
                        )
                    )
                    errors_stored += 1
            # Checkpoint only after the rows are safely in the sink.
            if kind != "backfill":
                conn.cursor = {**(conn.cursor or {}), **batch.cursor}
            run.cursor_after = dict(conn.cursor or {})
            await db.commit()  # checkpoint: progress survives a crash mid-run
        run.status = "partial" if run.rows_rejected else "succeeded"
        conn.status = "connected"
        conn.last_success_at = datetime.now(UTC)
        conn.last_error_message = None
    except (ShopifyAuthError, SearchConsoleAuthError, DataForSEOAuthError, SecretNotFound) as e:
        _fail(run, conn, e, connection_status="error")
    except Exception as e:  # noqa: BLE001 - every failure must be recorded, then surfaced
        _fail(run, conn, e, connection_status="degraded")
    run.finished_at = datetime.now(UTC)
    _quality_checks(db, conn, run, truncated)
    if connector is not None:
        await _record_usage(db, conn, connector)
    conn.sync_lock_until = None
    await db.commit()
    return run


def _fail(run: SyncRun, conn: IntegrationConnection, e: Exception, *, connection_status: str) -> None:
    msg = redact_text(f"{type(e).__name__}: {e}")[:2000]
    run.status = "failed"
    run.error = msg
    conn.status = connection_status
    conn.last_error_at = datetime.now(UTC)
    conn.last_error_message = msg


def _quality_checks(db: AsyncSession, conn: IntegrationConnection, run: SyncRun, truncated: int) -> None:
    rate = (run.rows_rejected / run.rows_in) if run.rows_in else 0.0
    status = "pass" if rate == 0 else ("warn" if rate <= 0.01 else "fail")
    db.add(
        DataQualityCheck(
            connection_id=conn.id,
            sync_run_id=run.id,
            check_key="rejection_rate",
            status=status,
            observed=f"{rate:.4%}",
            expected="0%",
        )
    )
    stopped = (conn.cursor or {}).get("budget_stopped")
    if stopped and run.cursor_after and run.cursor_after.get("budget_stopped") == stopped:
        db.add(
            DataQualityCheck(
                connection_id=conn.id,
                sync_run_id=run.id,
                check_key="budget_stopped",
                status="warn",
                observed=f"{stopped.get('checked')} of {stopped.get('of')} checked",
                expected="all within the monthly budget",
            )
        )
    if truncated:
        db.add(
            DataQualityCheck(
                connection_id=conn.id,
                sync_run_id=run.id,
                check_key="line_items_truncated",
                status="warn",
                observed=str(truncated),
                expected="0",
            )
        )


async def month_spend(db: AsyncSession, connection_id: uuid.UUID, today: date) -> Decimal:
    total = await db.scalar(
        select(func.coalesce(func.sum(ApiUsage.cost_usd), 0)).where(
            ApiUsage.connection_id == connection_id, ApiUsage.day >= today.replace(day=1)
        )
    )
    return Decimal(str(total or 0))


async def _record_usage(db: AsyncSession, conn: IntegrationConnection, connector: BaseConnector) -> None:
    usage: Any = getattr(getattr(connector, "client", None), "usage", None)
    if usage is None:
        return
    unit = (await connector.quota_state()).unit
    stmt = insert(ApiUsage).values(
        id=uuid.uuid4(),
        connection_id=conn.id,
        day=date.today(),
        unit=unit,
        calls=usage.calls,
        units=Decimal(str(usage.points)),
        cost_usd=Decimal(str(getattr(usage, "cost_usd", 0))),
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["connection_id", "day", "unit"],
        set_={
            "calls": ApiUsage.calls + stmt.excluded.calls,
            "units": ApiUsage.units + stmt.excluded.units,
            "cost_usd": ApiUsage.cost_usd + stmt.excluded.cost_usd,
        },
    )
    await db.execute(stmt)


async def due_connections(db: AsyncSession) -> list[uuid.UUID]:
    """Connections whose next incremental sync is due."""
    rows = await db.execute(
        select(IntegrationConnection.id).where(
            IntegrationConnection.status != "disconnected",
            text(
                "coalesce(last_sync_started_at, 'epoch'::timestamptz) "
                "+ make_interval(mins => sync_frequency_minutes) <= now()"
            ),
        )
    )
    return [r for (r,) in rows]
