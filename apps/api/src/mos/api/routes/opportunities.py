"""Opportunity queue API. Read-only toward the outside world: nothing here contacts a site or posts.

- GET  /api/v1/opportunities?brand_id            the queue (all statuses; the page filters), per-source
                                                 notes from the latest refresh, the estimate's assumptions.
- POST /api/v1/opportunities/refresh             rebuild the queue now from stored data (no paid API calls).
- POST /api/v1/opportunities/{id}/status         open | snoozed (days) | dismissed | done (actions.propose
                                                 or content.edit).
- POST /api/v1/opportunities/{id}/brief          create a Content Studio article for it (content.edit).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.api.routes.content import start_piece
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.competitors import analysis as ca
from mos.db import get_session
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand, ContentPiece, Opportunity, OpportunityRefresh
from mos.opportunities import analysis as oa
from mos.opportunities.service import is_new, refresh

router = APIRouter(prefix="/api/v1/opportunities", tags=["opportunities"])
MIN_REFRESH_GAP = timedelta(minutes=2)


class OpportunityOut(BaseModel):
    id: str
    kind: str
    kind_label: str
    market: str  # "" = all markets
    title: str
    action: str
    est_visits: float | None  # ESTIMATE
    demand: int | None
    position: float | None
    ranking_page: str | None  # the brand's page ranking today (Search Console top page / DataForSEO URL)
    effort: str
    priority: str
    evidence: dict[str, Any]
    source: str
    status: str
    snoozed_until: datetime | None
    content_piece_id: str | None
    content_status: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    is_new: bool


class SourceOut(BaseModel):
    kind: str
    label: str
    count: int
    as_of: str | None
    note: str | None


class OpportunitiesOut(BaseModel):
    brand_id: str
    name: str
    opportunities: list[OpportunityOut]
    sources: list[SourceOut]
    refreshed_at: datetime | None
    can_triage: bool
    can_brief: bool
    assumptions: dict[str, Any]
    data_status: str
    note: str


class StatusIn(BaseModel):
    status: Literal["open", "snoozed", "dismissed", "done"]
    days: int = Field(default=14, ge=1, le=180)  # for snoozed


class RefreshIn(BaseModel):
    brand_id: uuid.UUID


async def _brand(db: AsyncSession, principal: Principal, permission: str, brand_id: uuid.UUID) -> Brand:
    require_brand_permission(principal, permission, brand_id)
    b = await db.get(Brand, brand_id)
    if b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    return b


async def _get(db: AsyncSession, principal: Principal, oid: uuid.UUID, permission: str) -> Opportunity:
    o = await db.get(Opportunity, oid)
    if o is None or not principal.can("dashboard.view", o.brand_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Opportunity not found")
    require_brand_permission(principal, permission, o.brand_id)
    return o


def _can_triage(principal: Principal, brand_id: uuid.UUID) -> bool:
    """Snooze, dismiss, done: people who propose actions or edit content (not read-only viewers)."""
    return principal.can("actions.propose", brand_id) or principal.can("content.edit", brand_id)


def _page(o: Opportunity) -> str | None:
    ev = o.evidence or {}
    page = ev.get("top_page") if o.kind == "search_near_miss" else ev.get("our_url")
    return str(page) if page else None


def _out(o: Opportunity, now: datetime, content: dict[uuid.UUID, str]) -> OpportunityOut:
    snoozed = o.status == "snoozed" and o.snoozed_until is not None and o.snoozed_until > now
    shown = "open" if o.status == "snoozed" and not snoozed else o.status
    return OpportunityOut(
        id=str(o.id),
        kind=o.kind,
        kind_label=oa.KIND_LABELS.get(o.kind, o.kind),
        market=ca_label(o.market),
        title=o.title,
        action=o.action,
        est_visits=o.est_visits,
        demand=o.demand,
        position=o.position,
        ranking_page=_page(o),
        effort=o.effort,
        priority=o.priority,
        evidence=o.evidence or {},
        source=o.source,
        status=shown,
        snoozed_until=o.snoozed_until if snoozed else None,
        content_piece_id=str(o.content_piece_id) if o.content_piece_id else None,
        content_status=content.get(o.content_piece_id) if o.content_piece_id else None,
        first_seen_at=o.first_seen_at,
        last_seen_at=o.last_seen_at,
        is_new=is_new(o, now),
    )


def ca_label(market: str) -> str:
    """ "Switzerland|fr" -> "Switzerland (French)"; AI country codes and "" stay as they are."""
    if not market or len(market) == 2:
        return market
    return ca.target_label(market)


@router.get("", response_model=OpportunitiesOut)
async def opportunities(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> OpportunitiesOut:
    b = await _brand(db, principal, "dashboard.view", brand_id)
    now = datetime.now(UTC)
    rows = list((await db.scalars(select(Opportunity).where(Opportunity.brand_id == b.id))).all())
    pieces = {o.content_piece_id for o in rows if o.content_piece_id}
    content: dict[uuid.UUID, str] = {}
    if pieces:
        content = {
            p.id: p.status
            for p in (await db.scalars(select(ContentPiece).where(ContentPiece.id.in_(pieces)))).all()
        }
    out = sorted((_out(o, now, content) for o in rows), key=lambda x: oa.order(x.model_dump()))
    last = await db.scalar(
        select(OpportunityRefresh)
        .where(OpportunityRefresh.brand_id == b.id, OpportunityRefresh.finished_at.is_not(None))
        .order_by(OpportunityRefresh.started_at.desc())
        .limit(1)
    )
    src = (last.sources if last else {}) or {}
    return OpportunitiesOut(
        brand_id=str(b.id),
        name=b.name,
        opportunities=out,
        sources=[
            SourceOut(
                kind=k,
                label=oa.KIND_LABELS[k],
                count=int((src.get(k) or {}).get("count") or 0),
                as_of=(src.get(k) or {}).get("as_of"),
                note=(src.get(k) or {}).get("note") if last else "Not refreshed yet.",
            )
            for k in oa.KINDS
        ],
        refreshed_at=last.finished_at if last else None,
        can_triage=_can_triage(principal, b.id),
        can_brief=principal.can("content.edit", b.id),
        assumptions={
            "ctr_by_position": oa.CTR_CURVE,
            "ctr_page_two": oa.CTR_PAGE_TWO,
            "near_miss_target_position": oa.TARGET_POSITION,
            "gap_target_position": oa.GAP_TARGET_POSITION,
        },
        data_status="cached" if last else "unavailable",
        note=(
            "Built daily from data already stored: Search Console (last 28 complete days), the latest "
            "competitor, AI answers and backlink checks. Extra visits are an ESTIMATE: monthly demand times "
            "an assumed click-through rate at a better position minus today's. AI-answer and link "
            "opportunities are not estimated in visits. Nothing here contacts any site."
        ),
    )


@router.post("/refresh", response_model=OpportunitiesOut)
async def refresh_now(
    body: RefreshIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> OpportunitiesOut:
    b = await _brand(db, principal, "dashboard.view", body.brand_id)
    last = await db.scalar(
        select(OpportunityRefresh.started_at)
        .where(OpportunityRefresh.brand_id == b.id)
        .order_by(OpportunityRefresh.started_at.desc())
        .limit(1)
    )
    if last is None or datetime.now(UTC) - last >= MIN_REFRESH_GAP:
        await refresh(db, b, reader, "manual", principal.user_id)
    return await opportunities(b.id, principal, db)


@router.post("/{oid}/status", response_model=OpportunityOut)
async def set_status(
    oid: uuid.UUID,
    body: StatusIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> OpportunityOut:
    o = await _get(db, principal, oid, "dashboard.view")
    if not _can_triage(principal, o.brand_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing permission to change opportunities")
    now = datetime.now(UTC)
    before = {"status": o.status}
    o.status = body.status
    o.snoozed_until = now + timedelta(days=body.days) if body.status == "snoozed" else None
    o.updated_by = principal.user_id
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="opportunities.status",
        object_type="opportunity",
        object_id=str(o.id),
        brand_id=o.brand_id,
        before=before,
        after={"status": o.status, "until": o.snoozed_until.isoformat() if o.snoozed_until else None},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return _out(o, now, {})


@router.post("/{oid}/brief", response_model=OpportunityOut)
async def create_brief(
    oid: uuid.UUID,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> OpportunityOut:
    o = await _get(db, principal, oid, "content.edit")
    if o.kind == "link_gap":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A link prospect has no article to write")
    if o.content_piece_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A brief already exists for this opportunity")
    ev = o.evidence or {}
    lines = [f"From the opportunity queue ({oa.KIND_LABELS.get(o.kind, o.kind)}): {o.action}"]
    if o.kind == "search_near_miss" and ev.get("top_page"):
        lines.append(f"Page ranking today: {ev['top_page']} (improve it, or write a better-matching page).")
    if ev.get("competitors"):
        names = [c.get("name") if isinstance(c, dict) else str(c) for c in ev["competitors"]]
        lines.append("Competitors here: " + ", ".join(str(n) for n in names if n))
    if o.market:
        lines.append(f"Market: {ca_label(o.market)}")
    p = await start_piece(db, principal, request, o.brand_id, o.title[:200], notes="\n".join(lines)[:4000])
    o.content_piece_id = p.id
    o.updated_by = principal.user_id
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="opportunities.brief",
        object_type="opportunity",
        object_id=str(o.id),
        brand_id=o.brand_id,
        after={"content_piece_id": str(p.id)},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return _out(o, datetime.now(UTC), {p.id: p.status})
