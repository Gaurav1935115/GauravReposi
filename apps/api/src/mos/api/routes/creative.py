"""Creative Studio API: the Google Ads ad library and responsive search ad copy from brief to approval.

Read-only towards Google Ads. People with content.edit create an ad copy set (a keyword, a landing page,
optionally an existing ad group), ask the AI for copy (queued to the worker) and edit it. Every change is
checked; people with content.approve approve copy only when no check fails. Approved copy is exported
as a file for a person to upload as a paused ad: nothing here writes to Google Ads.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.config import get_settings
from mos.content.service import allowed_for
from mos.creative import checks, library
from mos.creative.service import job_running, library_window, snapshot
from mos.db import get_session
from mos.metrics.rankings import data_status
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import AdCopySet, AdCopyVersion, Brand, User

router = APIRouter(prefix="/api/v1/creative", tags=["creative"])
ADS_SHOWN = 1000
ASSETS_SHOWN = 1000


def enqueue(task_name: str, *args: Any) -> None:
    """Indirection so tests can capture enqueues without a broker."""
    from mos.worker.celery_app import app

    app.send_task(task_name, args=list(args))


class AssetOut(BaseModel):
    text: str
    label: str
    pinned: str | None


class AdOut(BaseModel):
    ad_id: str
    ad_group_id: str
    ad_group: str | None
    campaign: str | None
    status: str | None
    ad_strength: str | None
    approval_status: str | None
    final_url: str | None
    domain: str | None
    path1: str | None
    path2: str | None
    headlines: list[AssetOut]
    descriptions: list[AssetOut]
    cost: float
    clicks: int
    impressions: int
    ctr: float | None
    conversions: float
    conversions_value: float
    cpa: float | None
    roas: float | None


class AssetStatOut(BaseModel):
    text: str
    verdict: str
    ads: int
    enabled_ads: int
    best: int
    good: int
    low: int
    learning: int
    cost: float
    impressions: int
    clicks: int
    conversions: float


class LibraryOut(BaseModel):
    ads: list[AdOut]
    total_ads: int
    headlines: list[AssetStatOut]
    descriptions: list[AssetStatOut]
    window: str
    currency: str | None
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]
    note: str


class CopyIn(BaseModel):
    headlines: list[str] = Field(max_length=15)
    descriptions: list[str] = Field(max_length=4)
    path1: str = Field(default="", max_length=60)
    path2: str = Field(default="", max_length=60)


class SetIn(BaseModel):
    brand_id: uuid.UUID
    keyword: str = Field(min_length=2, max_length=200)
    name: str = Field(default="", max_length=300)
    final_url: str = Field(default="", max_length=2048)
    campaign_name: str = Field(default="", max_length=300)
    ad_group_id: str = Field(default="", max_length=32)
    ad_group_name: str = Field(default="", max_length=300)
    language: str = Field(default="en", pattern=r"^[a-z]{2}$")
    notes: str = Field(default="", max_length=4000)


class GenerateIn(BaseModel):
    notes: str | None = Field(default=None, max_length=4000)


class EditIn(BaseModel):
    ad: CopyIn
    final_url: str | None = Field(default=None, max_length=2048)


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "reopen"]
    note: str = Field(default="", max_length=2000)


class SetSummary(BaseModel):
    id: str
    brand_id: str
    name: str
    keyword: str
    final_url: str | None
    campaign_name: str | None
    ad_group_id: str | None
    ad_group_name: str | None
    language: str
    status: str
    job: str | None
    last_error: str | None
    revision: int
    errors: int
    warnings: int
    headlines: int
    descriptions: int
    ai_cost_usd: Decimal
    created_by_email: str | None
    approved_by_email: str | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SetOut(SetSummary):
    notes: str | None
    ad: dict[str, Any] | None
    checks: list[dict[str, Any]]
    sources: dict[str, Any] | None
    can_edit: bool
    can_approve: bool


class SetList(BaseModel):
    sets: list[SetSummary]
    ai_configured: bool


class VersionOut(BaseModel):
    revision: int
    event: str
    status: str
    changed_by_email: str | None
    note: str | None
    created_at: datetime


def _stat(s: library.AssetStat) -> AssetStatOut:
    return AssetStatOut(
        text=s.text,
        verdict=s.verdict,
        ads=s.ads,
        enabled_ads=s.enabled_ads,
        best=s.labels["BEST"],
        good=s.labels["GOOD"],
        low=s.labels["LOW"],
        learning=s.labels["LEARNING"] + s.labels["PENDING"],
        cost=round(s.cost, 2),
        impressions=s.impressions,
        clicks=s.clicks,
        conversions=round(s.conversions, 2),
    )


@router.get("/library", response_model=LibraryOut)
async def ad_library(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> LibraryOut:
    """Responsive search ads with 28-day performance and Google's label for every headline and description."""
    require_brand_permission(principal, "dashboard.view", brand_id)
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    now = datetime.now(UTC)
    start, end, prev = library_window(now.date())
    rows = reader.google_ads(brand.slug, "ads", start, end, prev)
    ads = library.ads(rows)
    fetched = max((r["fetched_at"] for r in rows if r.get("fetched_at")), default=None)
    currency = next(
        (
            d["currency"]
            for d in reader.google_ads(brand.slug, "daily", start, end, prev)
            if d.get("currency")
        ),
        None,
    )
    return LibraryOut(
        ads=[AdOut(**a) for a in ads[:ADS_SHOWN]],
        total_ads=len(ads),
        headlines=[_stat(s) for s in library.asset_stats(ads, "headline")[:ASSETS_SHOWN]],
        descriptions=[_stat(s) for s in library.asset_stats(ads, "description")[:ASSETS_SHOWN]],
        window=f"{start.isoformat()} to {end.isoformat()}",
        currency=currency,
        fetched_at=fetched,
        data_status=data_status(fetched, now),
        note=(
            "Google Ads, from its daily BigQuery Data Transfer, in the account currency. Labels (Best, Good, "
            "Low, Learning) are Google's per-asset ratings. Spend and conversions are for whole ads: an "
            "asset's figures are those of the ads that carry it, not its own."
        ),
    )


async def _emails(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {i: e for i, e in await db.execute(select(User.id, User.email).where(User.id.in_(ids)))}


def _summary(s: AdCopySet, emails: dict[uuid.UUID, str], now: datetime) -> dict[str, Any]:
    cs = s.checks or []
    copy = s.copy or {}
    return {
        "id": str(s.id),
        "brand_id": str(s.brand_id),
        "name": s.name,
        "keyword": s.keyword,
        "final_url": s.final_url,
        "campaign_name": s.campaign_name,
        "ad_group_id": s.ad_group_id,
        "ad_group_name": s.ad_group_name,
        "language": s.language,
        "status": s.status,
        "job": s.job if job_running(s, now) else None,
        "last_error": s.last_error,
        "revision": s.revision,
        "errors": sum(c["level"] == "error" for c in cs),
        "warnings": sum(c["level"] == "warning" for c in cs),
        "headlines": len(copy.get("headlines") or []),
        "descriptions": len(copy.get("descriptions") or []),
        "ai_cost_usd": s.ai_cost_usd,
        "created_by_email": emails.get(s.created_by),
        "approved_by_email": emails.get(s.approved_by) if s.approved_by else None,
        "approved_at": s.approved_at,
        "created_at": s.created_at,
        "updated_at": s.updated_at,
    }


async def _out(db: AsyncSession, principal: Principal, s: AdCopySet) -> SetOut:
    emails = await _emails(db, {u for u in (s.created_by, s.approved_by) if u})
    return SetOut(
        **_summary(s, emails, datetime.now(UTC)),
        notes=s.notes,
        ad=s.copy,
        checks=s.checks or [],
        sources=s.sources,
        can_edit=principal.can("content.edit", s.brand_id),
        can_approve=principal.can("content.approve", s.brand_id),
    )


async def _get(db: AsyncSession, principal: Principal, sid: uuid.UUID) -> AdCopySet:
    s = await db.get(AdCopySet, sid)
    if s is None or s.brand_id not in principal.brands() or not principal.can("dashboard.view", s.brand_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ad copy not found")
    return s


def _audit(db: AsyncSession, principal: Principal, request: Request, s: AdCopySet, action: str,
           before: dict[str, Any] | None = None, after: dict[str, Any] | None = None) -> None:  # fmt: skip
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action=f"creative.{action}",
        object_type="ad_copy_set",
        object_id=str(s.id),
        brand_id=s.brand_id,
        before=before,
        after=after or {"status": s.status, "revision": s.revision},
        request_id=request.headers.get("X-Request-ID"),
    )


def _start(s: AdCopySet) -> None:
    s.job, s.job_started_at, s.last_error = "copy", datetime.now(UTC), None
    enqueue("mos.worker.tasks.creative_generate", str(s.id))


def _url(raw: str) -> str | None:
    raw = raw.strip()
    if not raw:
        return None
    if not raw.startswith(("https://", "http://")):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Landing page must start with https://")
    return raw


@router.get("/sets", response_model=SetList)
async def list_sets(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SetList:
    require_brand_permission(principal, "dashboard.view", brand_id)
    rows = list(
        (
            await db.scalars(
                select(AdCopySet)
                .where(AdCopySet.brand_id == brand_id)
                .order_by(AdCopySet.updated_at.desc())
                .limit(500)
            )
        ).all()
    )
    emails = await _emails(db, {u for s in rows for u in (s.created_by, s.approved_by) if u})
    now = datetime.now(UTC)
    return SetList(
        sets=[SetSummary(**_summary(s, emails, now)) for s in rows],
        ai_configured=bool(get_settings().anthropic_api_key_ref),
    )


@router.post("/sets", response_model=SetOut, status_code=status.HTTP_201_CREATED)
async def create_set(
    body: SetIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SetOut:
    """Creates the ad copy set and queues its copy."""
    require_brand_permission(principal, "content.edit", body.brand_id)
    keyword = " ".join(body.keyword.split())
    s = AdCopySet(
        brand_id=body.brand_id,
        name=body.name.strip() or keyword[:1].upper() + keyword[1:],
        keyword=keyword,
        final_url=_url(body.final_url),
        campaign_name=body.campaign_name.strip() or None,
        ad_group_id=body.ad_group_id.strip() or None,
        ad_group_name=body.ad_group_name.strip() or None,
        language=body.language,
        notes=body.notes.strip() or None,
        status="new",
        revision=0,
        ai_cost_usd=Decimal(0),
        created_by=principal.user_id,
        updated_by=principal.user_id,
    )
    db.add(s)
    await db.flush()
    _start(s)
    db.add(snapshot(s, "created", principal.user_id))
    _audit(db, principal, request, s, "create", after={"keyword": keyword, "status": s.status})
    await db.commit()
    await db.refresh(s)
    return await _out(db, principal, s)


@router.get("/sets/{sid}", response_model=SetOut)
async def get_set(
    sid: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SetOut:
    return await _out(db, principal, await _get(db, principal, sid))


@router.post("/sets/{sid}/generate", response_model=SetOut)
async def generate(
    sid: uuid.UUID,
    body: GenerateIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SetOut:
    s = await _get(db, principal, sid)
    require_brand_permission(principal, "content.edit", s.brand_id)
    if job_running(s, datetime.now(UTC)):
        raise HTTPException(status.HTTP_409_CONFLICT, "The copy is still being written")
    if body.notes is not None:
        s.notes = body.notes.strip() or None
    s.updated_by = principal.user_id
    _start(s)
    _audit(db, principal, request, s, "generate")
    await db.commit()
    await db.refresh(s)
    return await _out(db, principal, s)


@router.put("/sets/{sid}/copy", response_model=SetOut)
async def edit_copy(
    sid: uuid.UUID,
    body: EditIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SetOut:
    s = await _get(db, principal, sid)
    require_brand_permission(principal, "content.edit", s.brand_id)
    if job_running(s, datetime.now(UTC)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Wait until the copy is written")
    new = {
        "headlines": [" ".join(h.split()) for h in body.ad.headlines],
        "descriptions": [" ".join(d.split()) for d in body.ad.descriptions],
        "path1": body.ad.path1.strip(),
        "path2": body.ad.path2.strip(),
    }
    url = _url(body.final_url) if body.final_url is not None else s.final_url
    if new == s.copy and url == s.final_url:
        return await _out(db, principal, s)
    before = {"status": s.status, "revision": s.revision}
    s.copy, s.final_url = new, url
    s.checks = checks.run(new, s.keyword, allowed_for(s.sources))
    s.revision += 1
    s.status, s.approved_by, s.approved_at = "draft_ready", None, None  # edited copy needs a fresh approval
    s.updated_by = principal.user_id
    db.add(snapshot(s, "copy_edited", principal.user_id))
    _audit(db, principal, request, s, "edit", before)
    await db.commit()
    await db.refresh(s)
    return await _out(db, principal, s)


@router.post("/sets/{sid}/decision", response_model=SetOut)
async def decide(
    sid: uuid.UUID,
    body: DecisionIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SetOut:
    s = await _get(db, principal, sid)
    need = "content.edit" if body.decision == "reopen" else "content.approve"
    require_brand_permission(principal, need, s.brand_id)
    if job_running(s, datetime.now(UTC)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Wait until the copy is written")
    before = {"status": s.status, "revision": s.revision}
    if body.decision == "approve":
        if s.status != "draft_ready":
            raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot approve copy that is {s.status}")
        if not s.final_url:
            raise HTTPException(status.HTTP_409_CONFLICT, "Set the landing page before approving")
        blocking = checks.blocking(s.checks or [])
        if blocking:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"{len(blocking)} check(s) fail; fix the copy before approving"
            )
        s.status, s.approved_by, s.approved_at = "approved", principal.user_id, datetime.now(UTC)
    elif body.decision == "reject":
        if s.status == "rejected":
            raise HTTPException(status.HTTP_409_CONFLICT, "Already rejected")
        s.status, s.approved_by, s.approved_at = "rejected", None, None
    else:
        if s.status not in ("rejected", "approved"):
            raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot reopen copy that is {s.status}")
        s.status = "draft_ready" if s.copy else "new"
        s.approved_by, s.approved_at = None, None
    s.updated_by = principal.user_id
    db.add(snapshot(s, body.decision, principal.user_id, body.note))
    _audit(db, principal, request, s, body.decision, before,
           {"status": s.status, "revision": s.revision, "note": body.note})  # fmt: skip
    await db.commit()
    await db.refresh(s)
    return await _out(db, principal, s)


@router.get("/sets/{sid}/versions", response_model=list[VersionOut])
async def versions(
    sid: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[VersionOut]:
    s = await _get(db, principal, sid)
    rows = list(
        (
            await db.scalars(
                select(AdCopyVersion)
                .where(AdCopyVersion.set_id == s.id)
                .order_by(AdCopyVersion.created_at.desc())
            )
        ).all()
    )
    emails = await _emails(db, {r.changed_by for r in rows if r.changed_by})
    return [
        VersionOut(
            revision=r.revision,
            event=r.event,
            status=r.status,
            changed_by_email=emails.get(r.changed_by) if r.changed_by else None,
            note=r.note,
            created_at=r.created_at,
        )
        for r in rows
    ]
