"""Rebuilds one brand's opportunity queue from stored data and keeps each opportunity's status.

Sources: Search Console queries from the warehouse (last 28 complete days), and the latest finished
competitor check per tracked market and language, AI answers check and backlink check from Postgres. A
refresh calls no paid API. An opportunity that is no longer in its source's data becomes "resolved"
(only when that source was read successfully); snoozed ones reopen when their snooze ends; dismissed and
done ones keep their status.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.competitors import analysis as ca
from mos.competitors.service import markets_of, runs_of
from mos.competitors.service import settings_for as competitor_settings
from mos.content.generate import query_window
from mos.metrics import search_console as sc
from mos.metrics.warehouse import MartReader
from mos.models import (
    AiAnswer,
    AiAnswerRun,
    AiVisibilitySettings,
    BacklinkGap,
    BacklinkRun,
    Brand,
    CompetitorKeyword,
    CompetitorRun,
    Opportunity,
    OpportunityRefresh,
)
from mos.opportunities import analysis as oa

log = logging.getLogger(__name__)
FINISHED = ("done", "stopped")
OPEN_STATES = ("open", "snoozed", "resolved")


def _dicts(rows: list[Any], cols: list[str]) -> list[dict[str, Any]]:
    return [{c: getattr(r, c) for c in cols} for r in rows]


async def _search(brand: Brand, reader: MartReader, today: Any) -> tuple[list[oa.Candidate], dict[str, Any]]:
    start, end, prev = query_window(today)
    rows = reader.search_breakdown(brand.slug, "query", start, end, prev)
    days = (end - start).days + 1
    found = oa.near_misses(rows, days, sc.min_impressions(days))
    note = None if rows else "No Search Console data for these days."
    return found, {"as_of": end.isoformat(), "note": note}


async def _competitors(db: AsyncSession, brand: Brand) -> tuple[list[oa.Candidate], dict[str, Any], set[str]]:
    cfg = await competitor_settings(db, brand)
    out: list[oa.Candidate] = []
    checked: set[str] = set()
    as_of: datetime | None = None
    for key in markets_of(cfg):
        run = await db.scalar(
            select(CompetitorRun)
            .where(CompetitorRun.brand_id == brand.id, runs_of(key), CompetitorRun.status.in_(FINISHED))
            .order_by(CompetitorRun.started_at.desc())
            .limit(1)
        )
        if run is None:
            continue
        rows = (await db.scalars(select(CompetitorKeyword).where(CompetitorKeyword.run_id == run.id))).all()
        cols = ["kind", "keyword", "search_volume", "cpc", "difficulty", "intent", "our_position", "our_url",
                "competitors", "best_position"]  # fmt: skip
        market, language = ca.parse_target(key)
        out += oa.competitor_keywords(_dicts(list(rows), cols), key, ca.target_label(key), language)
        checked.add(key)
        when = run.finished_at or run.started_at
        as_of = max(as_of, when) if as_of else when
    note = None if checked else "No competitor check has finished yet."
    return out, {"as_of": as_of.isoformat() if as_of else None, "note": note}, checked


async def _ai(db: AsyncSession, brand: Brand) -> tuple[list[oa.Candidate], dict[str, Any], bool]:
    run = await db.scalar(
        select(AiAnswerRun)
        .where(AiAnswerRun.brand_id == brand.id, AiAnswerRun.status.in_(FINISHED))
        .order_by(AiAnswerRun.started_at.desc())
        .limit(1)
    )
    if run is None:
        return [], {"as_of": None, "note": "No AI answers check has finished yet."}, False
    cfg = await db.scalar(select(AiVisibilitySettings).where(AiVisibilitySettings.brand_id == brand.id))
    rows = (await db.scalars(select(AiAnswer).where(AiAnswer.run_id == run.id))).all()
    cols = ["prompt_text", "engine", "mentioned", "brands_in_order", "error"]
    found = oa.ai_gaps(_dicts(list(rows), cols), brand.name, cfg.country if cfg else None)
    return found, {"as_of": (run.finished_at or run.started_at).isoformat(), "note": None}, True


async def _links(db: AsyncSession, brand: Brand) -> tuple[list[oa.Candidate], dict[str, Any], bool]:
    run = await db.scalar(
        select(BacklinkRun)
        .where(BacklinkRun.brand_id == brand.id, BacklinkRun.status.in_(FINISHED))
        .order_by(BacklinkRun.started_at.desc())
        .limit(1)
    )
    if run is None:
        return [], {"as_of": None, "note": "No backlink check has finished yet."}, False
    rows = (await db.scalars(select(BacklinkGap).where(BacklinkGap.run_id == run.id))).all()
    cols = ["domain", "competitors", "competitor_count", "domain_rank", "spam_score", "backlinks", "nofollow"]
    found = oa.link_gaps(_dicts(list(rows), cols))
    return found, {"as_of": (run.finished_at or run.started_at).isoformat(), "note": None}, True


async def refresh(
    db: AsyncSession,
    brand: Brand,
    reader: MartReader,
    trigger: str,
    user: uuid.UUID | None,
    now: datetime | None = None,
) -> OpportunityRefresh:
    now = now or datetime.now(UTC)
    rec = OpportunityRefresh(brand_id=brand.id, trigger=trigger, started_at=now, started_by=user, sources={})
    db.add(rec)
    found: list[oa.Candidate] = []
    sources: dict[str, Any] = {}
    # Which (kind, market) groups were read successfully: only those can resolve missing opportunities.
    read_ok: set[tuple[str, str | None]] = set()
    whole_kind_ok: set[str] = set()
    try:
        items, info = await _search(brand, reader, now.date())
        found += items
        whole_kind_ok.add("search_near_miss")
        sources["search_near_miss"] = info
    except Exception as e:  # noqa: BLE001 - warehouse unreachable: note it, keep the old items
        log.warning("opportunities search console failed: %s", e)
        sources["search_near_miss"] = {"as_of": None, "note": "Search Console data could not be read."}
    items, info, checked = await _competitors(db, brand)
    found += items
    read_ok |= {("competitor_gap", k) for k in checked}
    sources["competitor_gap"] = info
    items, info, ok = await _ai(db, brand)
    found += items
    if ok:
        whole_kind_ok.add("ai_answer_gap")
    sources["ai_answer_gap"] = info
    items, info, ok = await _links(db, brand)
    found += items
    if ok:
        whole_kind_ok.add("link_gap")
    sources["link_gap"] = info

    existing = {
        (o.kind, o.market, o.key): o
        for o in (await db.scalars(select(Opportunity).where(Opportunity.brand_id == brand.id))).all()
    }
    seen: set[tuple[str, str, str]] = set()
    counts: dict[str, int] = {k: 0 for k in oa.KINDS}
    for c in found:
        ident = (c.kind, c.market or "", c.key[:500])
        if ident in seen:
            continue
        seen.add(ident)
        counts[c.kind] += 1
        o = existing.get(ident)
        if o is None:
            o = Opportunity(
                brand_id=brand.id,
                kind=c.kind,
                market=c.market or "",
                key=c.key[:500],
                status="open",
                first_seen_at=now,
            )
            db.add(o)
        elif o.status == "resolved" or (o.status == "snoozed" and (o.snoozed_until or now) <= now):
            o.status, o.snoozed_until = "open", None
        o.title, o.action, o.est_visits, o.demand = c.title, c.action, c.est_visits, c.demand
        o.position, o.effort, o.priority, o.score = c.position, c.effort, c.priority, c.score
        o.evidence, o.source, o.last_seen_at = c.evidence, c.source, now
    for ident, o in existing.items():
        if ident in seen or o.status not in ("open", "snoozed"):
            continue
        if o.kind in whole_kind_ok or (o.kind, o.market) in read_ok:
            o.status, o.snoozed_until = "resolved", None
    for k in oa.KINDS:
        sources.setdefault(k, {})["count"] = counts[k]
    rec.sources = sources
    rec.finished_at = datetime.now(UTC)
    audit.record(
        db,
        actor_type="user" if user else "system",
        actor_id=str(user) if user else "opportunities",
        action="opportunities.refresh",
        object_type="brand",
        object_id=str(brand.id),
        brand_id=brand.id,
        after={"counts": counts, "trigger": trigger},
    )
    await db.commit()
    return rec


def is_new(o: Opportunity, now: datetime) -> bool:
    return now - o.first_seen_at < timedelta(days=oa.NEW_DAYS)
