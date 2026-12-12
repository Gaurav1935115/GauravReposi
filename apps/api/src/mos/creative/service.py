"""Runs one Creative Studio generation for one ad copy set (called by the worker).

Builds the context (Knowledge Base, product facts, the account's own labelled ad assets), calls the AI
gateway, keeps the candidates that fit Google's limits, runs the checks, and stores the result with a
version row and an audit entry. On failure the set keeps its previous copy and records a short reason.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.ai_gateway.gateway import Gateway
from mos.content.generate import relevant_facts
from mos.content.service import NoAI, allowed_for, approved_kb, safe_error
from mos.creative import checks, library
from mos.creative.generate import Context, write_copy
from mos.knowledge import products as pf
from mos.metrics.warehouse import MartReader
from mos.models import AdCopySet, AdCopyVersion, Brand

log = logging.getLogger(__name__)

JOB_TIMEOUT = timedelta(minutes=10)
LIBRARY_DAYS = 28


def job_running(s: AdCopySet, now: datetime) -> bool:
    return s.job is not None and s.job_started_at is not None and now - s.job_started_at < JOB_TIMEOUT


def library_window(today: date) -> tuple[date, date, date]:
    end = today - timedelta(days=1)  # the transfer loads D-1
    start = end - timedelta(days=LIBRARY_DAYS - 1)
    return start, end, start - timedelta(days=LIBRARY_DAYS)


def load_ads(reader: MartReader, brand: str, today: date) -> list[dict[str, Any]]:
    start, end, prev = library_window(today)
    return library.ads(reader.google_ads(brand, "ads", start, end, prev))


async def build_context(
    db: AsyncSession, reader: MartReader, brand: Brand, s: AdCopySet, today: date
) -> Context:
    try:
        examples = library.examples(load_ads(reader, brand.slug, today), s.keyword, s.final_url)
    except Exception as e:  # the ad library is optional context
        log.warning("creative: ad library unavailable: %s", type(e).__name__)
        examples = {}
    return Context(
        brand_name=brand.name,
        domain=brand.primary_domain,
        currency=brand.base_currency,
        keyword=s.keyword,
        final_url=s.final_url,
        facts=relevant_facts(pf.facts(reader.catalog(brand.slug)), s.keyword),
        kb=await approved_kb(db, brand.id),
        examples=examples,
    )


def snapshot(s: AdCopySet, event: str, user: uuid.UUID | None, note: str | None = None) -> AdCopyVersion:
    return AdCopyVersion(
        set_id=s.id,
        revision=s.revision,
        event=event,
        status=s.status,
        copy=s.copy,
        checks=s.checks,
        changed_by=user,
        note=note or None,
    )


async def run_job(
    db: AsyncSession, reader: MartReader, gateway: Gateway | None, set_id: uuid.UUID
) -> dict[str, Any]:
    s = await db.get(AdCopySet, set_id)
    if s is None:
        return {"skipped": "not found"}
    if s.job != "copy":
        return {"skipped": f"job is {s.job}"}
    brand = await db.get(Brand, s.brand_id)
    if brand is None:
        return {"skipped": "brand not found"}
    cost_before = sum((r.cost_usd for r in gateway.ledger), Decimal(0)) if gateway else Decimal(0)
    try:
        if gateway is None:
            raise NoAI("AI is not configured: add the Claude API key to Secret Manager.")
        ctx = await build_context(db, reader, brand, s, datetime.now(UTC).date())
        out = await write_copy(gateway, ctx, notes=s.notes, language=s.language)
        heads, dropped_h = checks.fit(out.headlines, checks.HEADLINE_MAX, checks.HEADLINES_MAX)
        descs, dropped_d = checks.fit(out.descriptions, checks.DESCRIPTION_MAX, checks.DESCRIPTIONS_MAX)
        s.copy = {
            "headlines": heads,
            "descriptions": descs,
            "path1": "".join(out.path1.split())[: checks.PATH_MAX],
            "path2": "".join(out.path2.split())[: checks.PATH_MAX],
        }
        s.sources = ctx.as_sources() | {"dropped": {"headlines": dropped_h, "descriptions": dropped_d}}
        s.checks = checks.run(s.copy, s.keyword, allowed_for(s.sources))
        s.status = "draft_ready"
        s.approved_by, s.approved_at = None, None
        s.revision += 1
        s.last_error = None
        event = "copy_generated"
        result: dict[str, Any] = {"status": s.status}
    except Exception as e:
        log.warning("creative %s failed: %s", set_id, type(e).__name__)
        s.last_error = safe_error(e).replace("this article", "this ad")
        event = "copy_failed"
        result = {"error": type(e).__name__}
    finally:
        cost = (
            sum((r.cost_usd for r in gateway.ledger), Decimal(0)) if gateway else Decimal(0)
        ) - cost_before
        s.ai_cost_usd = (s.ai_cost_usd or Decimal(0)) + cost
        s.job, s.job_started_at = None, None
    db.add(snapshot(s, event, None, s.last_error))
    audit.record(
        db,
        actor_type="system",
        actor_id="creative_studio",
        action=f"creative.{event}",
        object_type="ad_copy_set",
        object_id=str(s.id),
        brand_id=s.brand_id,
        after={"status": s.status, "revision": s.revision, "ai_cost_usd": str(cost)},
    )
    await db.commit()
    return result | {"ai_cost_usd": str(cost)}
