"""Competitor Intelligence API (read-only toward the web: nothing is posted, no site is contacted).

- GET  /api/v1/competitors?brand_id       latest check: search footprints (brand + competitors) with the
                                          change since the previous check and history, suggested
                                          competitors, keyword gap, outranked keywords.
- PUT  /api/v1/competitors/settings       competitors, market, topic words, monthly budget, weekly.
- POST /api/v1/competitors/runs           run a check now.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.competitors import analysis as ca
from mos.competitors.service import month_spend, running, settings_for, start_run
from mos.db import get_session
from mos.models import (
    Brand,
    CompetitorKeyword,
    CompetitorRun,
    CompetitorSettings,
    CompetitorSnapshot,
    CompetitorSuggestion,
)

router = APIRouter(prefix="/api/v1/competitors", tags=["competitors"])
KEYWORDS_SHOWN = 1000


def enqueue(task_name: str, *args: Any) -> None:
    """Indirection so tests can capture enqueues without a broker."""
    from mos.worker.celery_app import app

    app.send_task(task_name, args=list(args))


class Competitor(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    domain: str = Field(min_length=3, max_length=200)


class SettingsOut(BaseModel):
    competitors: list[Competitor]
    location_name: str
    topic_words: list[str]
    monthly_budget_usd: Decimal
    weekly: bool


class SettingsIn(BaseModel):
    brand_id: uuid.UUID
    competitors: list[Competitor] = Field(default_factory=list, max_length=ca.MAX_COMPETITORS)
    location_name: str
    topic_words: list[str] = Field(default_factory=list, max_length=ca.MAX_TOPIC_WORDS)
    monthly_budget_usd: Decimal = Field(ge=0, le=500)
    weekly: bool = True


class SnapshotOut(BaseModel):
    name: str
    domain: str
    is_brand: bool
    keywords: int | None
    etv: float | None
    top3: int | None
    top10: int | None
    pos_11_20: int | None
    traffic_value: float | None
    is_new: int | None
    is_lost: int | None
    error: str | None
    prev_keywords: int | None  # previous check, for the change
    prev_etv: float | None
    prev_top10: int | None


class HistoryPoint(BaseModel):
    checked_at: datetime
    values: dict[str, float | None]  # name -> estimated monthly visits


class SuggestionOut(BaseModel):
    domain: str
    shared_keywords: int
    avg_position: float | None
    keywords: int
    etv: float


class KeywordOut(BaseModel):
    keyword: str
    search_volume: int | None
    cpc: float | None
    difficulty: int | None
    intent: str | None
    our_position: int | None
    our_url: str | None
    competitors: list[dict[str, Any]]
    competitor_count: int
    best_position: int | None
    is_new: bool  # not in the previous check's list


class RunOut(BaseModel):
    id: str
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    planned: int
    done: int
    errors: int
    cost_usd: Decimal
    message: str | None


class CompetitorsOut(BaseModel):
    brand_id: str
    name: str
    domain: str
    settings: SettingsOut
    locations: list[str]
    checked_at: datetime | None
    location_name: str | None  # market of the latest check
    previous_checked_at: datetime | None
    snapshots: list[SnapshotOut]
    history: list[HistoryPoint]
    suggestions: list[SuggestionOut]
    gap: list[KeywordOut]
    gap_total: int
    gap_new: int
    behind: list[KeywordOut]
    behind_total: int
    behind_new: int
    runs: list[RunOut]
    running: bool
    month_spend_usd: Decimal
    can_manage: bool
    source: str
    data_status: str
    note: str


async def _brand(db: AsyncSession, principal: Principal, permission: str, brand_id: uuid.UUID) -> Brand:
    require_brand_permission(principal, permission, brand_id)
    b = await db.get(Brand, brand_id)
    if b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    return b


def _settings_out(s: CompetitorSettings) -> SettingsOut:
    return SettingsOut(
        competitors=[Competitor(name=c["name"], domain=c["domain"]) for c in s.competitors or []],
        location_name=s.location_name,
        topic_words=list(s.topic_words or []),
        monthly_budget_usd=Decimal(str(s.monthly_budget_usd)),
        weekly=bool(s.weekly),
    )


def _run_out(r: CompetitorRun, now: datetime) -> RunOut:
    stale = r.status == "running" and not running(r, now)
    return RunOut(
        id=str(r.id),
        trigger=r.trigger,
        status="failed" if stale else r.status,
        started_at=r.started_at,
        finished_at=r.finished_at,
        planned=r.planned,
        done=r.done,
        errors=r.errors,
        cost_usd=Decimal(str(r.cost_usd)),
        message="The check stopped responding." if stale else r.message,
    )


async def _keywords(
    db: AsyncSession, run_id: uuid.UUID, prev_id: uuid.UUID | None, kind: str
) -> tuple[list[KeywordOut], int, int]:
    rows = (
        await db.scalars(
            select(CompetitorKeyword).where(
                CompetitorKeyword.run_id == run_id, CompetitorKeyword.kind == kind
            )
        )
    ).all()
    previous: list[str] | None = None
    if prev_id is not None:
        previous = list(
            (
                await db.scalars(
                    select(CompetitorKeyword.keyword).where(
                        CompetitorKeyword.run_id == prev_id, CompetitorKeyword.kind == kind
                    )
                )
            ).all()
        )
    new = ca.new_keywords([k.keyword for k in rows], previous)
    out = sorted(
        (
            KeywordOut(
                keyword=k.keyword,
                search_volume=k.search_volume,
                cpc=k.cpc,
                difficulty=k.difficulty,
                intent=k.intent,
                our_position=k.our_position,
                our_url=k.our_url,
                competitors=sorted(
                    k.competitors or [], key=lambda c: (c.get("position") or 999, str(c.get("name")))
                ),
                competitor_count=k.competitor_count,
                best_position=k.best_position,
                is_new=k.keyword.lower() in new,
            )
            for k in rows
        ),
        key=lambda k: ca.keyword_order(k.model_dump()),
    )
    return out[:KEYWORDS_SHOWN], len(out), len(new)


@router.get("", response_model=CompetitorsOut)
async def competitors(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> CompetitorsOut:
    b = await _brand(db, principal, "dashboard.view", brand_id)
    cfg = await settings_for(db, b)
    now = datetime.now(UTC)
    runs = list(
        (
            await db.scalars(
                select(CompetitorRun)
                .where(CompetitorRun.brand_id == b.id)
                .order_by(CompetitorRun.started_at.desc())
                .limit(12)
            )
        ).all()
    )
    done = [r for r in runs if r.status in ("done", "stopped")]
    last = done[0] if done else None
    # Compare with the previous check in the same market only.
    prev = next((r for r in done[1:] if last and r.location_name == last.location_name), None)
    snapshots: list[SnapshotOut] = []
    history: list[HistoryPoint] = []
    suggestions: list[SuggestionOut] = []
    gap: list[KeywordOut] = []
    behind: list[KeywordOut] = []
    gap_total = gap_new = behind_total = behind_new = 0
    if last is not None:
        same = [r.id for r in done if r.location_name == last.location_name]
        snaps = list(
            (
                await db.scalars(
                    select(CompetitorSnapshot)
                    .where(CompetitorSnapshot.brand_id == b.id, CompetitorSnapshot.run_id.in_(same))
                    .order_by(CompetitorSnapshot.checked_at)
                )
            ).all()
        )
        by_run: dict[uuid.UUID, list[CompetitorSnapshot]] = {}
        for s in snaps:
            by_run.setdefault(s.run_id, []).append(s)
        before = {s.domain: s for s in by_run.get(prev.id, [])} if prev else {}
        for s in sorted(by_run.get(last.id, []), key=lambda s: (not s.is_brand, -(s.etv or 0))):
            q = before.get(s.domain)
            snapshots.append(
                SnapshotOut(
                    name=s.name,
                    domain=s.domain,
                    is_brand=s.is_brand,
                    keywords=s.keywords,
                    etv=s.etv,
                    top3=s.top3,
                    top10=s.top10,
                    pos_11_20=s.pos_11_20,
                    traffic_value=s.traffic_value,
                    is_new=s.is_new,
                    is_lost=s.is_lost,
                    error=s.error,
                    prev_keywords=q.keywords if q and not q.error else None,
                    prev_etv=q.etv if q and not q.error else None,
                    prev_top10=q.top10 if q and not q.error else None,
                )
            )
        for rid in reversed(same):
            ps = by_run.get(rid)
            if ps:
                history.append(
                    HistoryPoint(
                        checked_at=ps[0].checked_at, values={p.name: p.etv for p in ps if not p.error}
                    )
                )
        suggestions = [
            SuggestionOut(
                domain=s.domain,
                shared_keywords=s.shared_keywords,
                avg_position=s.avg_position,
                keywords=s.keywords,
                etv=s.etv,
            )
            for s in (
                await db.scalars(
                    select(CompetitorSuggestion)
                    .where(CompetitorSuggestion.run_id == last.id)
                    .order_by(CompetitorSuggestion.shared_keywords.desc())
                )
            ).all()
        ]
        gap, gap_total, gap_new = await _keywords(db, last.id, prev.id if prev else None, "gap")
        behind, behind_total, behind_new = await _keywords(db, last.id, prev.id if prev else None, "behind")
    return CompetitorsOut(
        brand_id=str(b.id),
        name=b.name,
        domain=ca.clean_domain(b.primary_domain),
        settings=_settings_out(cfg),
        locations=ca.LOCATIONS,
        checked_at=(last.finished_at or last.started_at) if last else None,
        location_name=last.location_name if last else None,
        previous_checked_at=(prev.finished_at or prev.started_at) if prev else None,
        snapshots=snapshots,
        history=history,
        suggestions=suggestions,
        gap=gap,
        gap_total=gap_total,
        gap_new=gap_new,
        behind=behind,
        behind_total=behind_total,
        behind_new=behind_new,
        runs=[_run_out(r, now) for r in runs],
        running=running(runs[0] if runs else None, now),
        month_spend_usd=await month_spend(db, b.id, now),
        can_manage=principal.can("integrations.manage", b.id),
        source="dataforseo labs (live)",
        data_status="cached" if last else "unavailable",
        note=(
            "From DataForSEO Labs' Google keyword database for the market shown, checked weekly. Visits "
            "and traffic value are DataForSEO's estimates from search volume and position, not the "
            "competitors' own analytics; use them to compare and spot trends. Keyword lists keep only "
            "keywords containing your topic words and drop branded ones (any tracked brand's name). "
            f"Gap: a competitor is in Google's top {ca.TOP_POSITION} and you don't rank in the top 100. "
            "Nothing here contacts any site."
        ),
    )


@router.put("/settings", response_model=SettingsOut)
async def put_settings(
    body: SettingsIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SettingsOut:
    b = await _brand(db, principal, "integrations.manage", body.brand_id)
    if body.location_name not in ca.LOCATIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown market")
    s = await db.scalar(select(CompetitorSettings).where(CompetitorSettings.brand_id == b.id))
    if s is None:
        s = CompetitorSettings(brand_id=b.id, language_code="en")
        db.add(s)
    before = {
        "competitors": s.competitors,
        "location": s.location_name,
        "topic_words": s.topic_words,
        "budget": str(s.monthly_budget_usd),
        "weekly": s.weekly,
    }
    own = ca.clean_domain(b.primary_domain)
    comps: list[dict[str, Any]] = []
    for c in body.competitors:
        d = ca.clean_domain(c.domain)
        if "." not in d or d == own or any(x["domain"] == d for x in comps):
            continue
        comps.append({"name": c.name.strip(), "domain": d})
    s.competitors = comps
    s.location_name = body.location_name
    s.topic_words = ca.clean_words(body.topic_words)
    s.monthly_budget_usd = body.monthly_budget_usd
    s.weekly = body.weekly
    s.updated_by = principal.user_id
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="competitors.settings",
        object_type="brand",
        object_id=str(b.id),
        brand_id=b.id,
        before=before,
        after={
            "competitors": comps,
            "location": s.location_name,
            "topic_words": s.topic_words,
            "budget": str(s.monthly_budget_usd),
            "weekly": s.weekly,
        },
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return _settings_out(s)


class RunIn(BaseModel):
    brand_id: uuid.UUID


@router.post("/runs", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
async def run_now(
    body: RunIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> RunOut:
    b = await _brand(db, principal, "integrations.manage", body.brand_id)
    now = datetime.now(UTC)
    cfg = await settings_for(db, b)
    if await month_spend(db, b.id, now) + ca.estimate(1) > Decimal(str(cfg.monthly_budget_usd)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This month's competitor budget is used up")
    run = await start_run(db, b, "manual", principal.user_id, now)
    if run is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A check is already running")
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="competitors.run_now",
        object_type="competitor_run",
        object_id=str(run.id),
        brand_id=b.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    enqueue("mos.worker.tasks.competitors_run", str(run.id))
    return _run_out(run, now)
