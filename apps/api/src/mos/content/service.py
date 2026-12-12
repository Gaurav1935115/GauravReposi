"""Runs one Content Studio generation job (brief or draft) for one article.

Called by the worker. Builds the context, calls the AI gateway, runs the checks, stores the result
with a version row and an audit entry. On failure the article keeps its previous brief and draft and
records a short, safe reason.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.ai_gateway.gateway import BudgetExceeded, Gateway, OutputInvalid
from mos.content import checks
from mos.content.generate import (
    Context,
    query_window,
    relevant_facts,
    relevant_queries,
    trim_kb,
    write_brief,
    write_draft,
)
from mos.knowledge import products as pf
from mos.metrics.warehouse import MartReader
from mos.models import Brand, ContentPiece, ContentPieceVersion, KbEntry

log = logging.getLogger(__name__)

JOB_TIMEOUT = timedelta(minutes=15)


def job_running(piece: ContentPiece, now: datetime) -> bool:
    """A job older than JOB_TIMEOUT is treated as lost (worker restarted) so it can be retried."""
    return (
        piece.job is not None
        and piece.job_started_at is not None
        and now - piece.job_started_at < JOB_TIMEOUT
    )


async def approved_kb(db: AsyncSession, brand_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        await db.scalars(
            select(KbEntry)
            .where(KbEntry.brand_id == brand_id, KbEntry.status == "approved")
            .order_by(KbEntry.type, KbEntry.title)
        )
    ).all()
    return trim_kb(
        [
            {"id": str(e.id), "type": e.type, "title": e.title, "version": e.version, "body": e.body}
            for e in rows
        ]
    )


async def build_context(
    db: AsyncSession, reader: MartReader, brand: Brand, keyword: str, today: date
) -> Context:
    facts = relevant_facts(pf.facts(reader.catalog(brand.slug)), keyword)
    start, end, prev = query_window(today)
    try:
        queries = relevant_queries(reader.search_breakdown(brand.slug, "query", start, end, prev), keyword)
    except Exception as e:  # Search Console is optional context; the article can be written without it
        log.warning("content: search queries unavailable: %s", type(e).__name__)
        queries = []
    return Context(
        brand_name=brand.name,
        domain=brand.primary_domain,
        currency=brand.base_currency,
        keyword=keyword,
        facts=facts,
        kb=await approved_kb(db, brand.id),
        queries=queries,
    )


def allowed_for(sources: dict[str, Any] | None) -> checks.Allowed:
    sources = sources or {}
    return checks.allowed_from(sources.get("facts") or [], [k["body"] for k in sources.get("kb") or []])


def snapshot(
    p: ContentPiece, event: str, user: uuid.UUID | None, note: str | None = None
) -> ContentPieceVersion:
    return ContentPieceVersion(
        piece_id=p.id,
        revision=p.revision,
        event=event,
        status=p.status,
        brief=p.brief,
        draft=p.draft,
        checks=p.checks,
        changed_by=user,
        note=note or None,
    )


def safe_error(e: Exception) -> str:
    """Our own errors carry no input text; provider errors are reported by class name only."""
    if isinstance(e, BudgetExceeded):
        return "AI budget for this article was used up. Try again, or shorten the brief."
    if isinstance(e, OutputInvalid):
        return "The AI answer didn't match the expected format after retries. Try again."
    if isinstance(e, NoAI):
        return str(e)
    return f"Generation failed ({type(e).__name__}). Try again."


class NoAI(Exception):
    pass


async def run_job(
    db: AsyncSession, reader: MartReader, gateway: Gateway | None, piece_id: uuid.UUID, job: str
) -> dict[str, Any]:
    p = await db.get(ContentPiece, piece_id)
    if p is None:
        return {"skipped": "not found"}
    if p.job != job:
        return {"skipped": f"job is {p.job}"}
    brand = await db.get(Brand, p.brand_id)
    if brand is None:
        return {"skipped": "brand not found"}
    cost_before = sum((r.cost_usd for r in gateway.ledger), Decimal(0)) if gateway else Decimal(0)
    try:
        if gateway is None:
            raise NoAI("AI is not configured: add the Claude API key to Secret Manager.")
        if job == "brief":
            ctx = await build_context(db, reader, brand, p.target_keyword, datetime.now(UTC).date())
            brief = await write_brief(gateway, ctx, title=p.title, notes=p.notes, language=p.language)
            p.brief = brief.model_dump()
            p.sources = ctx.as_sources()
            p.draft, p.checks = None, None
            p.status = "brief_ready"
        else:
            if p.brief is None:
                raise NoAI("Write the brief first.")
            ctx = await build_context(db, reader, brand, p.target_keyword, datetime.now(UTC).date())
            draft = await write_draft(gateway, ctx, brief=p.brief, notes=p.notes, language=p.language)
            p.draft = draft.model_dump()
            p.sources = ctx.as_sources()
            p.checks = checks.run(p.draft, p.target_keyword, allowed_for(p.sources))
            p.status = "draft_ready"
        p.approved_by, p.approved_at = None, None
        p.revision += 1
        p.last_error = None
        event = f"{job}_generated"
        result: dict[str, Any] = {"status": p.status}
    except Exception as e:
        log.warning("content %s %s failed: %s", piece_id, job, type(e).__name__)
        p.last_error = safe_error(e)
        event = f"{job}_failed"
        result = {"error": type(e).__name__}
    finally:
        cost = (
            sum((r.cost_usd for r in gateway.ledger), Decimal(0)) if gateway else Decimal(0)
        ) - cost_before
        p.ai_cost_usd = (p.ai_cost_usd or Decimal(0)) + cost
        p.job, p.job_started_at = None, None
    db.add(snapshot(p, event, None, p.last_error))
    audit.record(
        db,
        actor_type="system",
        actor_id="content_studio",
        action=f"content.{event}",
        object_type="content_piece",
        object_id=str(p.id),
        brand_id=p.brand_id,
        after={"status": p.status, "revision": p.revision, "ai_cost_usd": str(cost)},
    )
    await db.commit()
    return result | {"ai_cost_usd": str(cost)}
