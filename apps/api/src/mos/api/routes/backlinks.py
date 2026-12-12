"""Backlink Intelligence API (read-only toward the web: nothing is posted, no site is contacted).

- GET  /api/v1/backlinks?brand_id         latest check: profiles (brand + competitors) with history,
                                          linking sites, new and lost in 30 days, anchors, link gap.
- PUT  /api/v1/backlinks/settings         competitors, monthly budget, weekly schedule.
- POST /api/v1/backlinks/runs             run a check now.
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
from mos.backlinks import analysis as bl
from mos.backlinks.service import latest_done_run, month_spend, running, settings_for, start_run
from mos.db import get_session
from mos.models import (
    BacklinkAnchor,
    BacklinkDomain,
    BacklinkGap,
    BacklinkProfile,
    BacklinkRun,
    BacklinkSettings,
    Brand,
)

router = APIRouter(prefix="/api/v1/backlinks", tags=["backlinks"])
GAPS_SHOWN = 1000


def enqueue(task_name: str, *args: Any) -> None:
    """Indirection so tests can capture enqueues without a broker."""
    from mos.worker.celery_app import app

    app.send_task(task_name, args=list(args))


class Competitor(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    domain: str = Field(min_length=3, max_length=200)


class SettingsOut(BaseModel):
    competitors: list[Competitor]
    monthly_budget_usd: Decimal
    weekly: bool


class SettingsIn(BaseModel):
    brand_id: uuid.UUID
    competitors: list[Competitor] = Field(default_factory=list, max_length=bl.MAX_COMPETITORS)
    monthly_budget_usd: Decimal = Field(ge=0, le=500)
    weekly: bool = True


class ProfileOut(BaseModel):
    name: str
    target: str
    is_brand: bool
    rank: int | None
    backlinks: int | None
    referring_domains: int | None
    referring_domains_nofollow: int | None
    referring_main_domains: int | None
    broken_backlinks: int | None
    spam_score: int | None
    error: str | None
    prev_rank: int | None  # previous check, for the change
    prev_referring_domains: int | None


class HistoryPoint(BaseModel):
    checked_at: datetime
    values: dict[str, int | None]  # name -> referring domains


class DomainOut(BaseModel):
    domain: str
    status: str
    rank: int | None
    backlinks: int | None
    nofollow: int | None
    sponsored: int | None
    spam_score: int | None
    likely_spam: bool
    first_seen: datetime | None
    lost_date: datetime | None


class AnchorOut(BaseModel):
    anchor: str
    backlinks: int | None
    referring_domains: int | None
    nofollow: int | None
    first_seen: datetime | None


class GapOut(BaseModel):
    domain: str
    competitors: list[str]
    competitor_count: int
    domain_rank: int | None
    spam_score: int | None
    likely_spam: bool
    backlinks: int
    nofollow: int
    sponsored: int
    first_seen: datetime | None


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


class BacklinksOut(BaseModel):
    brand_id: str
    name: str
    domain: str
    settings: SettingsOut
    checked_at: datetime | None
    profiles: list[ProfileOut]
    history: list[HistoryPoint]
    domains: list[DomainOut]
    new_domains: list[DomainOut]
    lost_domains: list[DomainOut]
    anchors: list[AnchorOut]
    gaps: list[GapOut]
    gaps_total: int
    runs: list[RunOut]
    running: bool
    month_spend_usd: Decimal
    can_manage: bool
    recent_days: int
    spam_flag: int
    source: str
    data_status: str
    note: str


async def _brand(db: AsyncSession, principal: Principal, permission: str, brand_id: uuid.UUID) -> Brand:
    require_brand_permission(principal, permission, brand_id)
    b = await db.get(Brand, brand_id)
    if b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    return b


def _settings_out(s: BacklinkSettings) -> SettingsOut:
    return SettingsOut(
        competitors=[Competitor(name=c["name"], domain=c["domain"]) for c in s.competitors or []],
        monthly_budget_usd=Decimal(str(s.monthly_budget_usd)),
        weekly=bool(s.weekly),
    )


def _domain(d: BacklinkDomain | dict[str, Any]) -> DomainOut:
    x = d if isinstance(d, dict) else {c: getattr(d, c) for c in DomainOut.model_fields if hasattr(d, c)}
    return DomainOut(**{k: x.get(k) for k in DomainOut.model_fields if k != "likely_spam"},
                     likely_spam=bl.likely_spam(x.get("spam_score")))  # fmt: skip


def _run_out(r: BacklinkRun, now: datetime) -> RunOut:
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


@router.get("", response_model=BacklinksOut)
async def backlinks(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> BacklinksOut:
    b = await _brand(db, principal, "dashboard.view", brand_id)
    cfg = await settings_for(db, b)
    now = datetime.now(UTC)
    runs = list(
        (
            await db.scalars(
                select(BacklinkRun)
                .where(BacklinkRun.brand_id == b.id)
                .order_by(BacklinkRun.started_at.desc())
                .limit(12)
            )
        ).all()
    )
    last = await latest_done_run(db, b.id)
    profiles: list[ProfileOut] = []
    history: list[HistoryPoint] = []
    domains: list[DomainOut] = []
    anchors: list[AnchorOut] = []
    gaps: list[GapOut] = []
    gaps_total = 0
    if last is not None:
        done_ids = [r.id for r in runs if r.status in ("done", "stopped")]
        all_profiles = list(
            (
                await db.scalars(
                    select(BacklinkProfile)
                    .where(BacklinkProfile.brand_id == b.id, BacklinkProfile.run_id.in_(done_ids))
                    .order_by(BacklinkProfile.checked_at)
                )
            ).all()
        )
        by_run: dict[uuid.UUID, list[BacklinkProfile]] = {}
        for p in all_profiles:
            by_run.setdefault(p.run_id, []).append(p)
        prev_id = next((i for i in done_ids if i != last.id and i in by_run), None)
        prev = {p.target: p for p in by_run.get(prev_id, [])} if prev_id else {}
        for p in sorted(by_run.get(last.id, []), key=lambda p: (not p.is_brand, -(p.referring_domains or 0))):
            q = prev.get(p.target)
            profiles.append(
                ProfileOut(
                    name=p.name,
                    target=p.target,
                    is_brand=p.is_brand,
                    rank=p.rank,
                    backlinks=p.backlinks,
                    referring_domains=p.referring_domains,
                    referring_domains_nofollow=p.referring_domains_nofollow,
                    referring_main_domains=p.referring_main_domains,
                    broken_backlinks=p.broken_backlinks,
                    spam_score=p.spam_score,
                    error=p.error,
                    prev_rank=q.rank if q else None,
                    prev_referring_domains=q.referring_domains if q else None,
                )
            )
        for rid in reversed(done_ids):
            ps = by_run.get(rid)
            if ps:
                history.append(
                    HistoryPoint(
                        checked_at=ps[0].checked_at, values={p.name: p.referring_domains for p in ps}
                    )
                )
        rows = (await db.scalars(select(BacklinkDomain).where(BacklinkDomain.run_id == last.id))).all()
        domains = sorted(
            (_domain(d) for d in rows), key=lambda d: (d.status != "live", -(d.rank or 0), d.domain)
        )
        anchors = [
            AnchorOut(
                anchor=a.anchor,
                backlinks=a.backlinks,
                referring_domains=a.referring_domains,
                nofollow=a.nofollow,
                first_seen=a.first_seen,
            )  # fmt: skip
            for a in (
                await db.scalars(
                    select(BacklinkAnchor)
                    .where(BacklinkAnchor.run_id == last.id)
                    .order_by(BacklinkAnchor.referring_domains.desc().nulls_last())
                )
            ).all()
        ]
        g_rows = sorted(
            (await db.scalars(select(BacklinkGap).where(BacklinkGap.run_id == last.id))).all(),
            key=lambda g: bl.gap_order(
                {
                    "domain": g.domain,
                    "spam_score": g.spam_score,
                    "competitor_count": g.competitor_count,
                    "domain_rank": g.domain_rank,
                }  # fmt: skip
            ),
        )
        gaps_total = len(g_rows)
        gaps = [
            GapOut(
                domain=g.domain,
                competitors=list(g.competitors or []),
                competitor_count=g.competitor_count,
                domain_rank=g.domain_rank,
                spam_score=g.spam_score,
                likely_spam=bl.likely_spam(g.spam_score),
                backlinks=g.backlinks,
                nofollow=g.nofollow,
                sponsored=g.sponsored,
                first_seen=g.first_seen,
            )
            for g in g_rows[:GAPS_SHOWN]
        ]
    recent = bl.recent([d.model_dump() for d in domains], now)
    checked_at = (last.finished_at or last.started_at) if last else None
    return BacklinksOut(
        brand_id=str(b.id),
        name=b.name,
        domain=bl.clean_domain(b.primary_domain),
        settings=_settings_out(cfg),
        checked_at=checked_at,
        profiles=profiles,
        history=history,
        domains=domains,
        new_domains=[_domain(d) for d in recent["new"]],
        lost_domains=[_domain(d) for d in recent["lost"]],
        anchors=anchors,
        gaps=gaps,
        gaps_total=gaps_total,
        runs=[_run_out(r, now) for r in runs],
        running=running(runs[0] if runs else None, now),
        month_spend_usd=await month_spend(db, b.id, now),
        can_manage=principal.can("integrations.manage", b.id),
        recent_days=bl.RECENT_DAYS,
        spam_flag=bl.SPAM_FLAG,
        source="dataforseo backlinks (live)",
        data_status="cached" if last else "unavailable",
        note=(
            "From DataForSEO's backlink index, checked weekly. Rank is DataForSEO's 0-1,000 score based on "
            "linking sites; spam score is theirs (0-100), flagged from "
            f"{bl.SPAM_FLAG}. Linking sites are the strongest 1,000; lost sites are the most recent 200. "
            "The link gap lists sites that link to a competitor but not to you, best prospects first: "
            "not flagged as spam, linking to more competitors, higher rank. Sponsored or nofollow links "
            "are often paid or affiliate placements. Nothing here contacts any site."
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
    s = await db.scalar(select(BacklinkSettings).where(BacklinkSettings.brand_id == b.id))
    if s is None:
        s = BacklinkSettings(brand_id=b.id)
        db.add(s)
    before = {"competitors": s.competitors, "budget": str(s.monthly_budget_usd), "weekly": s.weekly}
    own = bl.clean_domain(b.primary_domain)
    comps: list[dict[str, Any]] = []
    for c in body.competitors:
        d = bl.clean_domain(c.domain)
        if "." not in d or d == own or any(x["domain"] == d for x in comps):
            continue
        comps.append({"name": c.name.strip(), "domain": d})
    s.competitors = comps
    s.monthly_budget_usd = body.monthly_budget_usd
    s.weekly = body.weekly
    s.updated_by = principal.user_id
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="backlinks.settings",
        object_type="brand",
        object_id=str(b.id),
        brand_id=b.id,
        before=before,
        after={"competitors": comps, "budget": str(s.monthly_budget_usd), "weekly": s.weekly},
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
    if await month_spend(db, b.id, now) + bl.estimate(1) > Decimal(str(cfg.monthly_budget_usd)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This month's backlinks budget is used up")
    run = await start_run(db, b, "manual", principal.user_id, now)
    if run is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A check is already running")
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="backlinks.run_now",
        object_type="backlink_run",
        object_id=str(run.id),
        brand_id=b.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    enqueue("mos.worker.tasks.backlinks_run", str(run.id))
    return _run_out(run, now)
