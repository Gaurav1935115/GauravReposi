"""Runs the rules for every active brand and stores the results in the Action Centre.

Idempotent: a candidate whose (brand, dedupe_key) exists updates the open recommendation's evidence
and leaves decided ones untouched; open recommendations not produced again for EXPIRE_AFTER are
expired. The only outside call is the optional AI explanation, made through the gateway for new
items; nothing here writes to an external system.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.ai_gateway.gateway import Gateway
from mos.metrics.warehouse import MartReader
from mos.models import Brand, Recommendation
from mos.recommendations import rules
from mos.recommendations.explain import explain

EXPIRE_AFTER = timedelta(days=7)
LOOKBACK_DAYS = 16  # two full weeks plus the reporting lag


def candidates_for(brand: Brand, reader: MartReader, today: date) -> list[rules.Candidate]:
    daily = reader.brand_daily([brand.slug], today - timedelta(days=LOOKBACK_DAYS), today)
    end = today - timedelta(days=3)
    queries = reader.search_queries(brand.slug, end - timedelta(days=27), end)
    lag2 = today - timedelta(days=2)
    terms = reader.search_terms(brand.slug, lag2 - timedelta(days=29), lag2)
    products = reader.product_traffic(brand.slug, lag2 - timedelta(days=13), lag2)
    return [
        *rules.roas_drop(brand.slug, daily, today),
        *rules.tracking_discrepancy(brand.slug, daily, today),
        *rules.low_ctr_queries(brand.slug, queries, today),
        *rules.wasted_search_terms(brand.slug, terms, today),
        *rules.products_without_sales(brand.slug, products, today),
    ]


async def run(
    db: AsyncSession, reader: MartReader, now: datetime | None = None, gateway: Gateway | None = None
) -> dict[str, Any]:
    """`gateway` is optional: without one, items are stored with no AI explanation."""
    now = now or datetime.now(UTC)
    brands = (await db.scalars(select(Brand).where(Brand.active))).all()
    created = updated = explained = 0
    for brand in brands:
        today = now.astimezone(ZoneInfo(brand.timezone or "UTC")).date()
        for c in candidates_for(brand, reader, today):
            existing = await db.scalar(
                select(Recommendation).where(
                    Recommendation.brand_id == brand.id, Recommendation.dedupe_key == c.dedupe_key
                )
            )
            if existing is None:
                rec = Recommendation(
                    brand_id=brand.id,
                    rule_key=c.rule_key,
                    dedupe_key=c.dedupe_key,
                    title=c.title,
                    summary=c.summary,
                    evidence=c.evidence,
                    risk=c.risk,
                    priority=c.priority,
                    status="open",
                    period_start=c.period_start,
                    period_end=c.period_end,
                    last_seen_at=now,
                )
                if gateway is not None and (written := await explain(gateway, c)) is not None:
                    rec.explanation, rec.explanation_model = written
                    explained += 1
                db.add(rec)
                await db.flush()
                audit.record(
                    db,
                    actor_type="system",
                    actor_id="recommendations",
                    action="recommendation.create",
                    object_type="recommendation",
                    object_id=str(rec.id),
                    brand_id=brand.id,
                    after={"rule": c.rule_key, "title": c.title},
                )
                created += 1
            elif existing.status == "open":
                existing.title, existing.summary, existing.evidence = c.title, c.summary, c.evidence
                existing.priority, existing.last_seen_at = c.priority, now
                # Items created before AI was switched on (or whose explanation failed) get one now.
                if existing.explanation is None and gateway is not None:
                    if (written := await explain(gateway, c)) is not None:
                        existing.explanation, existing.explanation_model = written
                        explained += 1
                updated += 1
    expired = await db.execute(
        update(Recommendation)
        .where(Recommendation.status == "open", Recommendation.last_seen_at < now - EXPIRE_AFTER)
        .values(status="expired")
    )
    await db.commit()
    out: dict[str, Any] = {"created": created, "updated": updated, "expired": expired.rowcount or 0}  # type: ignore[attr-defined]
    if gateway is not None:
        # Only reported when AI is on, so the result says whether explanations were written or why not.
        out["explained"] = explained
        if gateway.errors:
            out["ai_errors"] = len(gateway.errors)
            out["ai_error"] = max(set(gateway.errors), key=gateway.errors.count)
    return out
