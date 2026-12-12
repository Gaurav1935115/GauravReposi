"""Action Centre API: recommendations per brand, decisions, owners and comments.

Approving records a decision only. Phase 1 has no executors, so nothing changes in an ad account or
store; any future executor must still pass `mos.actions.gate.check`. Every change is audited.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.deps import require_any_brand_permission, require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.models import Recommendation, RecommendationComment, User, UserBrandRole
from mos.recommendations import run_state

router = APIRouter(prefix="/api/v1/actions", tags=["actions"])


def enqueue(task_name: str, *args: Any) -> None:
    """Indirection so tests can capture enqueues without a broker."""
    from mos.worker.celery_app import app

    app.send_task(task_name, args=list(args))


def state_store() -> run_state.Store:
    return run_state.redis_store()


# Which permission approves or rejects a recommendation of each risk.
APPROVE_PERMISSION = {
    "low": "actions.approve.standard",
    "medium": "actions.approve.standard",
    "high": "actions.approve.high_risk",
}


class RecommendationOut(BaseModel):
    id: str
    brand_id: str
    rule_key: str
    title: str
    summary: str
    explanation: str | None
    evidence: dict[str, Any]
    risk: str
    priority: int
    status: str
    period_start: date
    period_end: date
    owner_user_id: str | None
    owner_email: str | None
    decided_by_email: str | None
    decided_at: datetime | None
    decision_note: str | None
    created_at: datetime
    updated_at: datetime
    can_decide: bool


class CommentOut(BaseModel):
    id: str
    user_email: str
    body: str
    created_at: datetime


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "done", "reopen"]
    note: str = Field(default="", max_length=2000)


class OwnerIn(BaseModel):
    owner_user_id: uuid.UUID | None


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


async def _emails(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = await db.execute(select(User.id, User.email).where(User.id.in_(ids)))
    return {i: e for i, e in rows}


async def _out(db: AsyncSession, principal: Principal, recs: list[Recommendation]) -> list[RecommendationOut]:
    emails = await _emails(db, {u for r in recs for u in (r.owner_user_id, r.decided_by) if u is not None})
    return [
        RecommendationOut(
            id=str(r.id),
            brand_id=str(r.brand_id),
            rule_key=r.rule_key,
            title=r.title,
            summary=r.summary,
            explanation=r.explanation,
            evidence=r.evidence or {},
            risk=r.risk,
            priority=r.priority,
            status=r.status,
            period_start=r.period_start,
            period_end=r.period_end,
            owner_user_id=str(r.owner_user_id) if r.owner_user_id else None,
            owner_email=emails.get(r.owner_user_id) if r.owner_user_id else None,
            decided_by_email=emails.get(r.decided_by) if r.decided_by else None,
            decided_at=r.decided_at,
            decision_note=r.decision_note,
            created_at=r.created_at,
            updated_at=r.updated_at,
            can_decide=principal.can(APPROVE_PERMISSION.get(r.risk, "actions.approve.high_risk"), r.brand_id),
        )
        for r in recs
    ]


async def _get(db: AsyncSession, principal: Principal, rid: uuid.UUID, perm: str) -> Recommendation:
    rec = await db.get(Recommendation, rid)
    if rec is None or rec.brand_id not in principal.brands():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recommendation not found")
    require_brand_permission(principal, perm, rec.brand_id)
    return rec


class RunStateOut(BaseModel):
    status: Literal["never", "queued", "running", "done", "failed"]
    trigger: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result: dict[str, Any] | None = None


@router.get("/run", response_model=RunStateOut)
async def run_status(
    principal: Principal = Depends(current_principal), store: run_state.Store = Depends(state_store)
) -> RunStateOut:
    require_any_brand_permission(principal, "actions.view")
    state = await run_state.get(store)
    return RunStateOut(**state) if state else RunStateOut(status="never")


@router.post("/run", response_model=RunStateOut, status_code=status.HTTP_202_ACCEPTED)
async def run_now(
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    store: run_state.Store = Depends(state_store),
) -> RunStateOut:
    """Run the rules now instead of waiting for 07:45 IST. Creates Action Centre items only;
    nothing outside the platform changes."""
    require_any_brand_permission(principal, "actions.approve.standard")
    if not await run_state.try_start(store, "manual"):
        raise HTTPException(status.HTTP_409_CONFLICT, "A run is already in progress")
    enqueue("mos.worker.tasks.run_recommendations", "manual")
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="recommendations.run",
        object_type="recommendations",
        object_id="all",
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    state = await run_state.get(store)
    return RunStateOut(**(state or {"status": "queued"}))


@router.get("", response_model=list[RecommendationOut])
async def list_recommendations(
    brand_id: uuid.UUID | None = None,
    status_filter: Literal["open", "approved", "rejected", "done", "expired", "all"] = "open",
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[RecommendationOut]:
    brands = {b for b in principal.brands() if principal.can("actions.view", b)}
    if brand_id is not None:
        require_brand_permission(principal, "actions.view", brand_id)
        brands = {brand_id}
    if not brands:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing permission actions.view")
    q = select(Recommendation).where(Recommendation.brand_id.in_(brands))
    if status_filter != "all":
        q = q.where(Recommendation.status == status_filter)
    q = q.order_by(Recommendation.priority, Recommendation.created_at.desc()).limit(200)
    return await _out(db, principal, list((await db.scalars(q)).all()))


@router.post("/{rid}/decision", response_model=RecommendationOut)
async def decide(
    rid: uuid.UUID,
    body: DecisionIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> RecommendationOut:
    rec = await _get(db, principal, rid, "actions.view")
    before = {"status": rec.status}
    allowed = {
        "approve": ({"open"}, "approved"),
        "reject": ({"open"}, "rejected"),
        "done": ({"approved"}, "done"),
        "reopen": ({"approved", "rejected", "expired"}, "open"),
    }
    sources, target = allowed[body.decision]
    if rec.status not in sources:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Cannot {body.decision} a recommendation that is {rec.status}"
        )
    if body.decision in ("approve", "reject", "reopen"):
        require_brand_permission(
            principal, APPROVE_PERMISSION.get(rec.risk, "actions.approve.high_risk"), rec.brand_id
        )
    elif rec.owner_user_id != principal.user_id:
        # Marking work done: the owner, or anyone who could approve it.
        require_brand_permission(
            principal, APPROVE_PERMISSION.get(rec.risk, "actions.approve.high_risk"), rec.brand_id
        )
    rec.status = target
    if body.decision == "reopen":
        rec.decided_by, rec.decided_at, rec.decision_note = None, None, None
    elif body.decision in ("approve", "reject"):
        rec.decided_by, rec.decided_at, rec.decision_note = (
            principal.user_id,
            datetime.now(UTC),
            body.note or None,
        )
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action=f"recommendation.{body.decision}",
        object_type="recommendation",
        object_id=str(rec.id),
        brand_id=rec.brand_id,
        before=before,
        after={"status": target, "note": body.note},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    await db.refresh(rec)
    return (await _out(db, principal, [rec]))[0]


@router.put("/{rid}/owner", response_model=RecommendationOut)
async def set_owner(
    rid: uuid.UUID,
    body: OwnerIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> RecommendationOut:
    rec = await _get(db, principal, rid, "actions.propose")
    if body.owner_user_id is not None:
        # The owner must have access to this brand's Action Centre.
        has_role = await db.scalar(
            select(UserBrandRole.user_id)
            .where(UserBrandRole.user_id == body.owner_user_id, UserBrandRole.brand_id == rec.brand_id)
            .limit(1)
        )
        if has_role is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "That user has no access to this brand"
            )
    before = {"owner": str(rec.owner_user_id) if rec.owner_user_id else None}
    rec.owner_user_id = body.owner_user_id
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="recommendation.assign",
        object_type="recommendation",
        object_id=str(rec.id),
        brand_id=rec.brand_id,
        before=before,
        after={"owner": str(body.owner_user_id) if body.owner_user_id else None},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    await db.refresh(rec)
    return (await _out(db, principal, [rec]))[0]


@router.get("/{rid}/comments", response_model=list[CommentOut])
async def comments(
    rid: uuid.UUID, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_session)
) -> list[CommentOut]:
    rec = await _get(db, principal, rid, "actions.view")
    rows = (
        await db.scalars(
            select(RecommendationComment)
            .where(RecommendationComment.recommendation_id == rec.id)
            .order_by(RecommendationComment.created_at)
        )
    ).all()
    emails = await _emails(db, {c.user_id for c in rows})
    return [
        CommentOut(id=str(c.id), user_email=emails.get(c.user_id, ""), body=c.body, created_at=c.created_at)
        for c in rows
    ]


@router.post("/{rid}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
async def add_comment(
    rid: uuid.UUID,
    body: CommentIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> CommentOut:
    rec = await _get(db, principal, rid, "actions.view")
    c = RecommendationComment(recommendation_id=rec.id, user_id=principal.user_id, body=body.body.strip())
    db.add(c)
    await db.flush()
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="recommendation.comment",
        object_type="recommendation",
        object_id=str(rec.id),
        brand_id=rec.brand_id,
        after={"comment_id": str(c.id)},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    await db.refresh(c)
    emails = await _emails(db, {principal.user_id})
    return CommentOut(
        id=str(c.id), user_email=emails.get(principal.user_id, ""), body=c.body, created_at=c.created_at
    )
