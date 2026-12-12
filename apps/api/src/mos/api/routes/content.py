"""Content Studio API: articles from keyword to approved draft.

People with content.edit create an article, ask the AI for a brief and then a draft (queued to the
worker), and edit both. Every draft is checked (facts and SEO); people with content.approve approve a
draft only when no fact check fails. Approval marks the article ready to publish by hand: nothing here
writes to Shopify or any other external system. Every change is audited and versioned.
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
from mos.content import checks
from mos.content.generate import Brief, Draft, query_window
from mos.content.service import allowed_for, job_running, snapshot
from mos.db import get_session
from mos.metrics import search_console as sc
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand, ContentPiece, ContentPieceVersion, User

router = APIRouter(prefix="/api/v1/content", tags=["content"])

Job = Literal["brief", "draft"]


def enqueue(task_name: str, *args: Any) -> None:
    """Indirection so tests can capture enqueues without a broker."""
    from mos.worker.celery_app import app

    app.send_task(task_name, args=list(args))


class PieceSummary(BaseModel):
    id: str
    brand_id: str
    title: str
    target_keyword: str
    language: str
    status: str
    job: str | None
    last_error: str | None
    revision: int
    errors: int
    warnings: int
    ai_cost_usd: Decimal
    created_by_email: str | None
    approved_by_email: str | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PieceOut(PieceSummary):
    notes: str | None
    brief: dict[str, Any] | None
    draft: dict[str, Any] | None
    checks: list[dict[str, Any]]
    sources: dict[str, Any] | None
    can_edit: bool
    can_approve: bool


class PieceList(BaseModel):
    pieces: list[PieceSummary]
    ai_configured: bool


class PieceIn(BaseModel):
    brand_id: uuid.UUID
    target_keyword: str = Field(min_length=2, max_length=200)
    title: str = Field(default="", max_length=300)
    notes: str = Field(default="", max_length=4000)


class GenerateIn(BaseModel):
    job: Job
    notes: str | None = Field(default=None, max_length=4000)


class BriefIn(BaseModel):
    brief: Brief


class DraftIn(BaseModel):
    draft: Draft


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "reopen"]
    note: str = Field(default="", max_length=2000)


class VersionOut(BaseModel):
    revision: int
    event: str
    status: str
    changed_by_email: str | None
    note: str | None
    created_at: datetime
    has_draft: bool


class Suggestion(BaseModel):
    query: str
    clicks: int
    impressions: int
    position: float | None
    top_page: str | None
    has_article: bool


class SuggestionsOut(BaseModel):
    suggestions: list[Suggestion]
    source: str
    window: str


async def _emails(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {i: e for i, e in await db.execute(select(User.id, User.email).where(User.id.in_(ids)))}


def _counts(p: ContentPiece) -> tuple[int, int]:
    cs = p.checks or []
    return sum(c["level"] == "error" for c in cs), sum(c["level"] == "warning" for c in cs)


def _summary(p: ContentPiece, emails: dict[uuid.UUID, str], now: datetime) -> dict[str, Any]:
    errors, warnings = _counts(p)
    return {
        "id": str(p.id),
        "brand_id": str(p.brand_id),
        "title": p.title,
        "target_keyword": p.target_keyword,
        "language": p.language,
        "status": p.status,
        "job": p.job if job_running(p, now) else None,
        "last_error": p.last_error,
        "revision": p.revision,
        "errors": errors,
        "warnings": warnings,
        "ai_cost_usd": p.ai_cost_usd,
        "created_by_email": emails.get(p.created_by),
        "approved_by_email": emails.get(p.approved_by) if p.approved_by else None,
        "approved_at": p.approved_at,
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


async def _out(db: AsyncSession, principal: Principal, p: ContentPiece) -> PieceOut:
    emails = await _emails(db, {u for u in (p.created_by, p.approved_by) if u})
    return PieceOut(
        **_summary(p, emails, datetime.now(UTC)),
        notes=p.notes,
        brief=p.brief,
        draft=p.draft,
        checks=p.checks or [],
        sources=p.sources,
        can_edit=principal.can("content.edit", p.brand_id),
        can_approve=principal.can("content.approve", p.brand_id),
    )


async def _get(db: AsyncSession, principal: Principal, pid: uuid.UUID) -> ContentPiece:
    p = await db.get(ContentPiece, pid)
    if p is None or p.brand_id not in principal.brands() or not principal.can("dashboard.view", p.brand_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Article not found")
    return p


def _audit(db: AsyncSession, principal: Principal, request: Request, p: ContentPiece, action: str,
           before: dict[str, Any] | None = None, after: dict[str, Any] | None = None) -> None:  # fmt: skip
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action=f"content.{action}",
        object_type="content_piece",
        object_id=str(p.id),
        brand_id=p.brand_id,
        before=before,
        after=after or {"status": p.status, "revision": p.revision},
        request_id=request.headers.get("X-Request-ID"),
    )


async def start_piece(
    db: AsyncSession,
    principal: Principal,
    request: Request,
    brand_id: uuid.UUID,
    keyword: str,
    title: str = "",
    notes: str = "",
) -> ContentPiece:
    """A new article for `keyword` with its brief queued (not committed). Callers check content.edit."""
    keyword = " ".join(keyword.split())
    p = ContentPiece(
        brand_id=brand_id,
        title=title.strip() or keyword[:1].upper() + keyword[1:],
        target_keyword=keyword,
        language="en",
        notes=notes.strip() or None,
        status="new",
        revision=0,
        ai_cost_usd=Decimal(0),
        created_by=principal.user_id,
        updated_by=principal.user_id,
    )
    db.add(p)
    await db.flush()
    _start(p, "brief")
    db.add(snapshot(p, "created", principal.user_id))
    _audit(db, principal, request, p, "create", after={"keyword": keyword, "status": p.status})
    return p


def _start(p: ContentPiece, job: Job) -> None:
    p.job, p.job_started_at, p.last_error = job, datetime.now(UTC), None
    enqueue("mos.worker.tasks.content_generate", str(p.id), job)


@router.get("/pieces", response_model=PieceList)
async def list_pieces(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> PieceList:
    require_brand_permission(principal, "dashboard.view", brand_id)
    rows = list(
        (
            await db.scalars(
                select(ContentPiece)
                .where(ContentPiece.brand_id == brand_id)
                .order_by(ContentPiece.updated_at.desc())
                .limit(500)
            )
        ).all()
    )
    emails = await _emails(db, {u for p in rows for u in (p.created_by, p.approved_by) if u})
    now = datetime.now(UTC)
    return PieceList(
        pieces=[PieceSummary(**_summary(p, emails, now)) for p in rows],
        ai_configured=bool(get_settings().anthropic_api_key_ref),
    )


@router.post("/pieces", response_model=PieceOut, status_code=status.HTTP_201_CREATED)
async def create_piece(
    body: PieceIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> PieceOut:
    """Creates the article and queues its brief."""
    require_brand_permission(principal, "content.edit", body.brand_id)
    p = await start_piece(db, principal, request, body.brand_id, body.target_keyword, body.title, body.notes)
    await db.commit()
    await db.refresh(p)
    return await _out(db, principal, p)


@router.get("/pieces/{pid}", response_model=PieceOut)
async def get_piece(
    pid: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> PieceOut:
    return await _out(db, principal, await _get(db, principal, pid))


@router.post("/pieces/{pid}/generate", response_model=PieceOut)
async def generate(
    pid: uuid.UUID,
    body: GenerateIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> PieceOut:
    p = await _get(db, principal, pid)
    require_brand_permission(principal, "content.edit", p.brand_id)
    if job_running(p, datetime.now(UTC)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"The {p.job} is still being written")
    if body.job == "draft" and p.brief is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Write the brief first")
    if body.notes is not None:
        p.notes = body.notes.strip() or None
    p.updated_by = principal.user_id
    _start(p, body.job)
    _audit(db, principal, request, p, f"generate_{body.job}")
    await db.commit()
    await db.refresh(p)
    return await _out(db, principal, p)


def _editable(p: ContentPiece) -> None:
    if job_running(p, datetime.now(UTC)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Wait until the {p.job} is written")


@router.put("/pieces/{pid}/brief", response_model=PieceOut)
async def edit_brief(
    pid: uuid.UUID,
    body: BriefIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> PieceOut:
    p = await _get(db, principal, pid)
    require_brand_permission(principal, "content.edit", p.brand_id)
    _editable(p)
    new = body.brief.model_dump()
    if new == p.brief:
        return await _out(db, principal, p)
    before = {"status": p.status, "revision": p.revision}
    p.brief = new
    p.revision += 1
    if p.status in ("new", "rejected") or p.draft is None:
        p.status = "brief_ready"
    elif p.status == "approved":
        p.status = "draft_ready"
    p.approved_by, p.approved_at = None, None
    p.updated_by = principal.user_id
    db.add(snapshot(p, "brief_edited", principal.user_id))
    _audit(db, principal, request, p, "edit_brief", before)
    await db.commit()
    await db.refresh(p)
    return await _out(db, principal, p)


@router.put("/pieces/{pid}/draft", response_model=PieceOut)
async def edit_draft(
    pid: uuid.UUID,
    body: DraftIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> PieceOut:
    p = await _get(db, principal, pid)
    require_brand_permission(principal, "content.edit", p.brand_id)
    _editable(p)
    if p.draft is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Generate a draft first")
    new = body.draft.model_dump()
    if new == p.draft:
        return await _out(db, principal, p)
    before = {"status": p.status, "revision": p.revision}
    p.draft = new
    p.checks = checks.run(new, p.target_keyword, allowed_for(p.sources))
    p.revision += 1
    # An edited draft needs a fresh approval.
    p.status, p.approved_by, p.approved_at = "draft_ready", None, None
    p.updated_by = principal.user_id
    db.add(snapshot(p, "draft_edited", principal.user_id))
    _audit(db, principal, request, p, "edit_draft", before)
    await db.commit()
    await db.refresh(p)
    return await _out(db, principal, p)


@router.post("/pieces/{pid}/decision", response_model=PieceOut)
async def decide(
    pid: uuid.UUID,
    body: DecisionIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> PieceOut:
    p = await _get(db, principal, pid)
    need = "content.edit" if body.decision == "reopen" else "content.approve"
    require_brand_permission(principal, need, p.brand_id)
    _editable(p)
    before = {"status": p.status, "revision": p.revision}
    if body.decision == "approve":
        if p.status != "draft_ready":
            raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot approve an article that is {p.status}")
        blocking = checks.blocking(p.checks or [])
        if blocking:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{len(blocking)} fact check(s) fail; fix the draft before approving",
            )
        p.status, p.approved_by, p.approved_at = "approved", principal.user_id, datetime.now(UTC)
    elif body.decision == "reject":
        if p.status == "rejected":
            raise HTTPException(status.HTTP_409_CONFLICT, "Already rejected")
        p.status, p.approved_by, p.approved_at = "rejected", None, None
    else:
        if p.status not in ("rejected", "approved"):
            raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot reopen an article that is {p.status}")
        p.status = "draft_ready" if p.draft else "brief_ready" if p.brief else "new"
        p.approved_by, p.approved_at = None, None
    p.updated_by = principal.user_id
    db.add(snapshot(p, body.decision, principal.user_id, body.note))
    _audit(db, principal, request, p, body.decision, before,
           {"status": p.status, "revision": p.revision, "note": body.note})  # fmt: skip
    await db.commit()
    await db.refresh(p)
    return await _out(db, principal, p)


@router.get("/pieces/{pid}/versions", response_model=list[VersionOut])
async def versions(
    pid: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[VersionOut]:
    p = await _get(db, principal, pid)
    rows = list(
        (
            await db.scalars(
                select(ContentPieceVersion)
                .where(ContentPieceVersion.piece_id == p.id)
                .order_by(ContentPieceVersion.created_at.desc())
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
            has_draft=r.draft is not None,
        )
        for r in rows
    ]


@router.get("/suggestions", response_model=SuggestionsOut)
async def suggestions(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> SuggestionsOut:
    """Search Console queries at positions 4-20 with real demand: candidates for a new article."""
    require_brand_permission(principal, "dashboard.view", brand_id)
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    start, end, prev = query_window(datetime.now(UTC).date())
    items = sc.stats(reader.search_breakdown(brand.slug, "query", start, end, prev))
    opps = sc.opportunities(items, sc.min_impressions(28), 30)
    existing = {
        k.lower()
        for k in (
            await db.scalars(select(ContentPiece.target_keyword).where(ContentPiece.brand_id == brand_id))
        ).all()
    }
    return SuggestionsOut(
        suggestions=[
            Suggestion(
                query=s.key,
                clicks=s.clicks,
                impressions=s.impressions,
                position=s.position,
                top_page=s.top_page,
                has_article=s.key.lower() in existing,
            )
            for s in opps
        ],
        source="search_console",
        window=f"{start.isoformat()} to {end.isoformat()}",
    )
