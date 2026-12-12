import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from mos.worker.celery_app import app


@app.task(name="mos.worker.tasks.heartbeat")
def heartbeat() -> str:
    """Lets monitoring confirm beat + workers are alive."""
    return datetime.now(UTC).isoformat()


@app.task(name="mos.worker.tasks.sync_connection", bind=True, max_retries=3, default_retry_delay=60)
def sync_connection(self: Any, connection_id: str, kind: str = "incremental") -> dict[str, Any]:
    from mos.sync.engine import SyncSkipped

    try:
        return asyncio.run(_sync(uuid.UUID(connection_id), kind))
    except SyncSkipped:
        return {"skipped": True}


@app.task(name="mos.worker.tasks.backfill_connection")
def backfill_connection(connection_id: str, start_iso: str) -> dict[str, Any]:
    """Backfill month by month; progress is stored in cursor['backfill_until'] so it resumes after a crash."""
    return asyncio.run(_backfill(uuid.UUID(connection_id), datetime.fromisoformat(start_iso)))


@app.task(name="mos.worker.tasks.schedule_due_syncs")
def schedule_due_syncs() -> int:
    ids = asyncio.run(_due())
    for cid in ids:
        sync_connection.delay(str(cid), "incremental")
    return len(ids)


@app.task(name="mos.worker.tasks.fx_refresh", bind=True, max_retries=3, default_retry_delay=600)
def fx_refresh(self: Any) -> dict[str, Any]:
    """Daily ECB reference rates into raw_fx.ecb_rates (warehouse-only: skipped without the BigQuery sink)."""
    try:
        return asyncio.run(_fx_refresh())
    except Exception as e:  # noqa: BLE001 - network/HTTP errors: retry later
        raise self.retry(exc=e) from e


async def _fx_refresh() -> dict[str, Any]:
    import httpx

    from mos.fx import ecb
    from mos.sinks import BigQuerySink
    from mos.sync.factory import build_sink

    sink = build_sink()
    if not isinstance(sink, BigQuerySink):
        return {"skipped": "no warehouse sink configured"}

    async def last_loaded() -> date | None:
        ts = sink.latest_updated_at("fx", "ecb_rates")
        return ts.date() if ts else None

    async with httpx.AsyncClient() as client:
        return await ecb.refresh(
            sink=sink,
            client=client,
            last_loaded=last_loaded,
            today=datetime.now(UTC).date(),
            run_id=f"fx-{uuid.uuid4()}",
        )


@app.task(name="mos.worker.tasks.run_recommendations")
def run_recommendations(trigger: str = "schedule") -> dict[str, Any]:
    """Evaluate the deterministic rules over the warehouse marts into the Action Centre.

    Daily at 07:45 IST, or on demand from Action Centre ("Run now", trigger="manual").
    """
    return asyncio.run(_run_recommendations(trigger))


async def _run_recommendations(trigger: str = "schedule") -> dict[str, Any]:
    from mos.ai_gateway.factory import build_gateway
    from mos.db import SessionLocal
    from mos.metrics.warehouse import get_mart_reader
    from mos.recommendations import run_state
    from mos.recommendations.engine import run

    store = run_state.redis_store()
    # A scheduled run skips if a manual one is still going; a manual run was already marked by the API.
    if trigger == "schedule" and not await run_state.try_start(store, "schedule"):
        return {"skipped": "already running"}
    await run_state.mark(store, "running")
    gateway = build_gateway()
    try:
        async with SessionLocal() as db:
            result = await run(db, get_mart_reader(), gateway=gateway)
    except Exception as e:
        await run_state.mark(store, "failed", {"error": type(e).__name__, "detail": _safe_detail(e)})
        raise
    result["ai"] = "on" if gateway is not None else "off"
    await run_state.mark(store, "done", result)
    return result


def _safe_detail(e: Exception) -> str | None:
    """A short reason for Google API errors (e.g. a BigQuery query error), which name tables and
    columns but carry no credentials. Other errors report their class name only."""
    try:
        from google.api_core.exceptions import GoogleAPICallError
    except ImportError:  # pragma: no cover
        return None
    if isinstance(e, GoogleAPICallError):
        return str(e.message)[:300]
    return None


async def _sync(cid: uuid.UUID, kind: str, window: tuple[datetime, datetime] | None = None) -> dict[str, Any]:
    from mos.db import SessionLocal
    from mos.sync.engine import run_sync
    from mos.sync.factory import build_connector, build_sink

    async with SessionLocal() as db:
        run = await run_sync(
            db, cid, kind=kind, connector_factory=build_connector, sink=build_sink(), window=window
        )
        return {"run_id": str(run.id), "status": run.status, "rows_valid": run.rows_valid}


async def _backfill(cid: uuid.UUID, start: datetime) -> dict[str, Any]:
    from mos.db import SessionLocal
    from mos.models import IntegrationConnection

    end_all = datetime.now(UTC)
    async with SessionLocal() as db:
        conn = await db.get(IntegrationConnection, cid)
        done = (conn.cursor or {}).get("backfill_until") if conn else None
    cursor = max(start, datetime.fromisoformat(done)) if done else start
    windows = 0
    while cursor < end_all:
        nxt = min(cursor + timedelta(days=31), end_all)
        result = await _sync(cid, "backfill", (cursor, nxt))
        if result["status"] == "failed":
            return {"stopped_at": cursor.isoformat(), "windows": windows}
        async with SessionLocal() as db:
            conn = await db.get(IntegrationConnection, cid)
            if conn is not None:
                conn.cursor = {**(conn.cursor or {}), "backfill_until": nxt.isoformat()}
                if nxt >= end_all:
                    conn.backfill_completed_at = datetime.now(UTC)
                await db.commit()
        cursor = nxt
        windows += 1
    return {"completed": True, "windows": windows}


async def _due() -> list[uuid.UUID]:
    from mos.db import SessionLocal
    from mos.sync.engine import due_connections

    async with SessionLocal() as db:
        return await due_connections(db)


@app.task(name="mos.worker.tasks.content_generate")
def content_generate(piece_id: str, job: str) -> dict[str, Any]:
    """Content Studio: write the brief or the draft for one article (queued from the Content page)."""
    return asyncio.run(_content_generate(uuid.UUID(piece_id), job))


async def _content_generate(piece_id: uuid.UUID, job: str) -> dict[str, Any]:
    from mos.ai_gateway.factory import build_gateway
    from mos.config import get_settings
    from mos.content.service import run_job
    from mos.db import SessionLocal
    from mos.metrics.warehouse import get_mart_reader

    settings = get_settings()
    # Drafts are long: more output tokens and effort than the Action Centre's one-paragraph explanations.
    gateway = build_gateway(
        max_tokens=4000 if job == "brief" else 14000,
        effort="low" if job == "brief" else "medium",
        budget_usd=settings.content_budget_usd,
    )
    async with SessionLocal() as db:
        return await run_job(db, get_mart_reader(), gateway, piece_id, job)


@app.task(name="mos.worker.tasks.creative_generate")
def creative_generate(set_id: str) -> dict[str, Any]:
    """Creative Studio: write responsive search ad copy for one set (queued from the Creative page)."""
    return asyncio.run(_creative_generate(uuid.UUID(set_id)))


async def _creative_generate(set_id: uuid.UUID) -> dict[str, Any]:
    from mos.ai_gateway.factory import build_gateway
    from mos.config import get_settings
    from mos.creative.service import run_job
    from mos.db import SessionLocal
    from mos.metrics.warehouse import get_mart_reader

    gateway = build_gateway(max_tokens=4000, effort="low", budget_usd=get_settings().content_budget_usd)
    async with SessionLocal() as db:
        return await run_job(db, get_mart_reader(), gateway, set_id)


@app.task(name="mos.worker.tasks.ai_answers_run")
def ai_answers_run(run_id: str) -> dict[str, Any]:
    """AI Visibility: ask every tracked prompt on every enabled assistant for one brand."""
    return asyncio.run(_ai_answers_run(uuid.UUID(run_id)))


async def _ai_answers_run(run_id: uuid.UUID) -> dict[str, Any]:
    from mos.ai_visibility.service import NoCredentials, dataforseo_client, run_answers
    from mos.db import SessionLocal
    from mos.models import AiAnswerRun, Brand

    async with SessionLocal() as db:
        run = await db.get(AiAnswerRun, run_id)
        brand = await db.get(Brand, run.brand_id) if run else None
        if run is None or brand is None:
            return {"skipped": "not found"}
        try:
            client = await dataforseo_client(db, brand)
            return await run_answers(db, client, run_id)
        except NoCredentials as e:
            run.status, run.message, run.finished_at = "failed", str(e), datetime.now(UTC)
            await db.commit()
            return {"error": "no credentials"}
        except Exception as e:
            await db.rollback()
            run = await db.get(AiAnswerRun, run_id)
            if run is not None:
                run.status, run.finished_at = "failed", datetime.now(UTC)
                run.message = f"Run failed ({type(e).__name__})."
                await db.commit()
            raise


@app.task(name="mos.worker.tasks.ai_answers_weekly")
def ai_answers_weekly() -> dict[str, Any]:
    """Weekly AI answers check for every brand with tracked prompts and the weekly schedule on."""
    return asyncio.run(_ai_answers_weekly())


async def _ai_answers_weekly() -> dict[str, Any]:
    from sqlalchemy import select

    from mos.ai_visibility.service import settings_for, start_run
    from mos.db import SessionLocal
    from mos.models import AiPrompt, Brand

    started = []
    async with SessionLocal() as db:
        brands = (await db.scalars(select(Brand).where(Brand.active))).all()
        for b in brands:
            if not (await settings_for(db, b)).weekly:
                continue
            if not await db.scalar(
                select(AiPrompt.id).where(AiPrompt.brand_id == b.id, AiPrompt.active).limit(1)
            ):
                continue
            run = await start_run(db, b, "schedule", None, datetime.now(UTC))
            if run is not None:
                await db.commit()
                app.send_task("mos.worker.tasks.ai_answers_run", args=[str(run.id)])
                started.append(b.slug)
    return {"started": started}


@app.task(name="mos.worker.tasks.backlinks_run")
def backlinks_run(run_id: str) -> dict[str, Any]:
    """Backlink Intelligence: one backlink check for one brand."""
    return asyncio.run(_backlinks_run(uuid.UUID(run_id)))


async def _backlinks_run(run_id: uuid.UUID) -> dict[str, Any]:
    from mos.ai_visibility.service import NoCredentials, dataforseo_client
    from mos.backlinks.service import run_backlinks
    from mos.db import SessionLocal
    from mos.models import BacklinkRun, Brand

    async with SessionLocal() as db:
        run = await db.get(BacklinkRun, run_id)
        brand = await db.get(Brand, run.brand_id) if run else None
        if run is None or brand is None:
            return {"skipped": "not found"}
        try:
            client = await dataforseo_client(db, brand)
            return await run_backlinks(db, client, run_id)
        except NoCredentials as e:
            run.status, run.message, run.finished_at = "failed", str(e), datetime.now(UTC)
            await db.commit()
            return {"error": "no credentials"}
        except Exception as e:
            await db.rollback()
            run = await db.get(BacklinkRun, run_id)
            if run is not None:
                run.status, run.finished_at = "failed", datetime.now(UTC)
                run.message = f"Check failed ({type(e).__name__})."
                await db.commit()
            raise


@app.task(name="mos.worker.tasks.backlinks_weekly")
def backlinks_weekly() -> dict[str, Any]:
    """Weekly backlink check for every active brand with the weekly schedule on."""
    return asyncio.run(_backlinks_weekly())


async def _backlinks_weekly() -> dict[str, Any]:
    from sqlalchemy import select

    from mos.backlinks.service import settings_for, start_run
    from mos.db import SessionLocal
    from mos.models import Brand, IntegrationConnection

    started = []
    async with SessionLocal() as db:
        if not await db.scalar(
            select(IntegrationConnection.id)
            .where(IntegrationConnection.integration_key == "dataforseo")
            .limit(1)
        ):
            return {"started": [], "skipped": "DataForSEO not connected"}
        for b in (await db.scalars(select(Brand).where(Brand.active))).all():
            if not (await settings_for(db, b)).weekly:
                continue
            run = await start_run(db, b, "schedule", None, datetime.now(UTC))
            if run is not None:
                await db.commit()
                app.send_task("mos.worker.tasks.backlinks_run", args=[str(run.id)])
                started.append(b.slug)
    return {"started": started}


@app.task(name="mos.worker.tasks.competitors_run")
def competitors_run(run_id: str) -> dict[str, Any]:
    """Competitor Intelligence: one competitor check for one brand."""
    return asyncio.run(_competitors_run(uuid.UUID(run_id)))


async def _competitors_run(run_id: uuid.UUID) -> dict[str, Any]:
    from mos.ai_visibility.service import NoCredentials, dataforseo_client
    from mos.competitors.service import run_competitors
    from mos.db import SessionLocal
    from mos.models import Brand, CompetitorRun

    async with SessionLocal() as db:
        run = await db.get(CompetitorRun, run_id)
        brand = await db.get(Brand, run.brand_id) if run else None
        if run is None or brand is None:
            return {"skipped": "not found"}
        try:
            client = await dataforseo_client(db, brand)
            return await run_competitors(db, client, run_id)
        except NoCredentials as e:
            run.status, run.message, run.finished_at = "failed", str(e), datetime.now(UTC)
            await db.commit()
            return {"error": "no credentials"}
        except Exception as e:
            await db.rollback()
            run = await db.get(CompetitorRun, run_id)
            if run is not None:
                run.status, run.finished_at = "failed", datetime.now(UTC)
                run.message = f"Check failed ({type(e).__name__})."
                await db.commit()
            raise


@app.task(name="mos.worker.tasks.competitors_weekly")
def competitors_weekly() -> dict[str, Any]:
    """Weekly competitor check for every active brand with the weekly schedule on."""
    return asyncio.run(_competitors_weekly())


async def _competitors_weekly() -> dict[str, Any]:
    from sqlalchemy import select

    from mos.competitors.service import markets_of, settings_for, start_run
    from mos.db import SessionLocal
    from mos.models import Brand, IntegrationConnection

    started = []
    async with SessionLocal() as db:
        if not await db.scalar(
            select(IntegrationConnection.id)
            .where(IntegrationConnection.integration_key == "dataforseo")
            .limit(1)
        ):
            return {"started": [], "skipped": "DataForSEO not connected"}
        for b in (await db.scalars(select(Brand).where(Brand.active))).all():
            cfg = await settings_for(db, b)
            if not cfg.weekly:
                continue
            for market in markets_of(cfg):
                run = await start_run(db, b, market, "schedule", None, datetime.now(UTC))
                if run is not None:
                    await db.commit()
                    app.send_task("mos.worker.tasks.competitors_run", args=[str(run.id)])
                    started.append(f"{b.slug}:{market}")
    return {"started": started}


@app.task(name="mos.worker.tasks.opportunities_daily")
def opportunities_daily() -> dict[str, Any]:
    """Rebuild every active brand's opportunity queue from stored data (no paid API calls). Runs after
    the Monday competitor, backlink and AI checks have usually finished."""
    return asyncio.run(_opportunities_daily())


async def _opportunities_daily() -> dict[str, Any]:
    from sqlalchemy import select

    from mos.db import SessionLocal
    from mos.metrics.warehouse import get_mart_reader
    from mos.models import Brand
    from mos.opportunities.service import refresh

    done: dict[str, Any] = {}
    reader = get_mart_reader()
    async with SessionLocal() as db:
        for b in (await db.scalars(select(Brand).where(Brand.active))).all():
            rec = await refresh(db, b, reader, "schedule", None)
            done[b.slug] = {k: v.get("count") for k, v in (rec.sources or {}).items()}
    return done
