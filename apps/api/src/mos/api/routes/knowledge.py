"""Knowledge Base API: product facts from Shopify and brand entries with an approval workflow.

Product facts are read-only: they come from the store and change when the store changes. Entries
(guidelines, policies, claims, glossary, competitor notes, learnings) are written by people with
content.edit and approved by people with content.approve. Every change is audited and versioned.
Nothing here writes to an external system.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.knowledge import products as pf
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand, KbEntry, KbEntryVersion, User

router = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])

EntryType = Literal["brand_guideline", "policy", "claim", "glossary", "competitor", "learning"]
EntryStatus = Literal["draft", "approved", "archived"]


# --- product facts -------------------------------------------------------------------------------


class ProductFactOut(BaseModel):
    product_id: str
    variant_id: str
    product_title: str
    variant_title: str
    handle: str | None
    status: str | None
    destination: str | None
    sim_type: str
    recharge: bool
    data: str | None
    data_mb: Decimal | None
    data_unlimited: bool
    validity: str | None
    validity_days: int | None
    calls: str | None
    price: Decimal | None
    sku: str | None
    readable: Literal["complete", "partial", "unreadable"]
    updated_at: datetime | None


class BrandFactsOut(BaseModel):
    brand_id: str
    brand: str
    name: str
    currency: str
    facts: list[ProductFactOut]
    source: str
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]


class ProductFactsOut(BaseModel):
    brands: list[BrandFactsOut]
    note: str


def _facts_status(fetched: datetime | None, now: datetime) -> Literal["live", "cached", "unavailable"]:
    if fetched is None:
        return "unavailable"
    return "live" if (now - fetched).total_seconds() <= 36 * 3600 else "cached"


async def _brands(
    db: AsyncSession, principal: Principal, permission: str, brand_id: uuid.UUID | None
) -> list[Brand]:
    ids = {b for b in principal.brands() if principal.can(permission, b)}
    if brand_id is not None:
        require_brand_permission(principal, permission, brand_id)
        ids = {brand_id}
    if not ids:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission {permission}")
    return list(
        (await db.scalars(select(Brand).where(Brand.id.in_(ids), Brand.active).order_by(Brand.name))).all()
    )


@router.get("/products", response_model=ProductFactsOut)
async def product_facts(
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> ProductFactsOut:
    now = datetime.now(UTC)
    out: list[BrandFactsOut] = []
    for b in await _brands(db, principal, "dashboard.view", brand_id):
        rows = reader.catalog(b.slug)
        fetched = max((r["fetched_at"] for r in rows if r.get("fetched_at")), default=None)
        out.append(
            BrandFactsOut(
                brand_id=str(b.id),
                brand=b.slug,
                name=b.name,
                currency=b.base_currency,
                facts=[ProductFactOut(**f) for f in pf.facts(rows)],
                source="shopify (product and variant titles)",
                fetched_at=fetched,
                data_status=_facts_status(fetched, now),
            )
        )
    return ProductFactsOut(
        brands=out,
        note=(
            "From your Shopify products, refreshed with each Shopify sync. Data, validity and calls are "
            "read from the variant title; anything the title doesn't state is left blank, never guessed. "
            "Prices are in the store's currency."
        ),
    )


# --- entries -------------------------------------------------------------------------------------


class EntryOut(BaseModel):
    id: str
    brand_id: str
    type: str
    title: str
    body: str
    source_url: str | None
    status: str
    version: int
    created_by_email: str | None
    updated_by_email: str | None
    approved_by_email: str | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    can_edit: bool
    can_approve: bool


class EntryIn(BaseModel):
    brand_id: uuid.UUID
    type: EntryType
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)
    source_url: HttpUrl | None = None


class EntryUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)
    source_url: HttpUrl | None = None


class DecisionIn(BaseModel):
    decision: Literal["approve", "archive", "restore"]
    note: str = Field(default="", max_length=2000)


class VersionOut(BaseModel):
    version: int
    status: str
    title: str
    body: str
    source_url: str | None
    changed_by_email: str | None
    note: str | None
    created_at: datetime


async def _emails(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {i: e for i, e in await db.execute(select(User.id, User.email).where(User.id.in_(ids)))}


async def _out(db: AsyncSession, principal: Principal, entries: list[KbEntry]) -> list[EntryOut]:
    emails = await _emails(
        db, {u for e in entries for u in (e.created_by, e.updated_by, e.approved_by) if u is not None}
    )
    return [
        EntryOut(
            id=str(e.id),
            brand_id=str(e.brand_id),
            type=e.type,
            title=e.title,
            body=e.body,
            source_url=e.source_url,
            status=e.status,
            version=e.version,
            created_by_email=emails.get(e.created_by),
            updated_by_email=emails.get(e.updated_by),
            approved_by_email=emails.get(e.approved_by) if e.approved_by else None,
            approved_at=e.approved_at,
            created_at=e.created_at,
            updated_at=e.updated_at,
            can_edit=principal.can("content.edit", e.brand_id),
            can_approve=principal.can("content.approve", e.brand_id),
        )
        for e in entries
    ]


def _snapshot(e: KbEntry, user: uuid.UUID, note: str | None = None) -> KbEntryVersion:
    return KbEntryVersion(
        entry_id=e.id,
        version=e.version,
        title=e.title,
        body=e.body,
        source_url=e.source_url,
        status=e.status,
        changed_by=user,
        note=note or None,
    )


async def _get(db: AsyncSession, principal: Principal, eid: uuid.UUID) -> KbEntry:
    e = await db.get(KbEntry, eid)
    if e is None or e.brand_id not in principal.brands() or not principal.can("dashboard.view", e.brand_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found")
    return e


@router.get("/entries", response_model=list[EntryOut])
async def list_entries(
    brand_id: uuid.UUID | None = None,
    type: EntryType | None = None,  # noqa: A002 - matches the API field name
    status_filter: Literal["draft", "approved", "archived", "current", "all"] = Query(
        "current", alias="status"
    ),
    q: str | None = Query(None, max_length=200),
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[EntryOut]:
    brands = [b.id for b in await _brands(db, principal, "dashboard.view", brand_id)]
    query = select(KbEntry).where(KbEntry.brand_id.in_(brands))
    if type is not None:
        query = query.where(KbEntry.type == type)
    if status_filter == "current":
        query = query.where(KbEntry.status != "archived")
    elif status_filter != "all":
        query = query.where(KbEntry.status == status_filter)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        query = query.where(or_(KbEntry.title.ilike(like), KbEntry.body.ilike(like)))
    query = query.order_by(KbEntry.type, KbEntry.title).limit(1000)
    return await _out(db, principal, list((await db.scalars(query)).all()))


@router.post("/entries", response_model=EntryOut, status_code=status.HTTP_201_CREATED)
async def create_entry(
    body: EntryIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> EntryOut:
    require_brand_permission(principal, "content.edit", body.brand_id)
    e = KbEntry(
        brand_id=body.brand_id,
        type=body.type,
        title=body.title.strip(),
        body=body.body.strip(),
        source_url=str(body.source_url) if body.source_url else None,
        status="draft",
        version=1,
        created_by=principal.user_id,
        updated_by=principal.user_id,
    )
    db.add(e)
    await db.flush()
    db.add(_snapshot(e, principal.user_id))
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="kb_entry.create",
        object_type="kb_entry",
        object_id=str(e.id),
        brand_id=e.brand_id,
        after={"type": e.type, "title": e.title, "status": e.status},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    await db.refresh(e)
    return (await _out(db, principal, [e]))[0]


@router.put("/entries/{eid}", response_model=EntryOut)
async def update_entry(
    eid: uuid.UUID,
    body: EntryUpdate,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> EntryOut:
    e = await _get(db, principal, eid)
    require_brand_permission(principal, "content.edit", e.brand_id)
    if e.status == "archived":
        raise HTTPException(status.HTTP_409_CONFLICT, "Restore the entry before editing it")
    new = (body.title.strip(), body.body.strip(), str(body.source_url) if body.source_url else None)
    if new == (e.title, e.body, e.source_url):
        return (await _out(db, principal, [e]))[0]
    before = {"title": e.title, "status": e.status, "version": e.version}
    e.title, e.body, e.source_url = new
    e.version += 1
    # A changed entry needs a fresh approval before AI features may use it.
    e.status, e.approved_by, e.approved_at = "draft", None, None
    e.updated_by = principal.user_id
    db.add(_snapshot(e, principal.user_id))
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="kb_entry.update",
        object_type="kb_entry",
        object_id=str(e.id),
        brand_id=e.brand_id,
        before=before,
        after={"title": e.title, "status": e.status, "version": e.version},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    await db.refresh(e)
    return (await _out(db, principal, [e]))[0]


@router.post("/entries/{eid}/decision", response_model=EntryOut)
async def decide_entry(
    eid: uuid.UUID,
    body: DecisionIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> EntryOut:
    e = await _get(db, principal, eid)
    allowed = {
        "approve": ({"draft"}, "approved"),
        "archive": ({"draft", "approved"}, "archived"),
        "restore": ({"archived"}, "draft"),
    }
    sources, target = allowed[body.decision]
    if e.status not in sources:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot {body.decision} an entry that is {e.status}")
    require_brand_permission(
        principal, "content.approve" if body.decision == "approve" else "content.edit", e.brand_id
    )
    before = {"status": e.status, "version": e.version}
    e.status = target
    if target == "approved":
        e.approved_by, e.approved_at = principal.user_id, datetime.now(UTC)
    else:
        e.approved_by, e.approved_at = None, None
    db.add(_snapshot(e, principal.user_id, body.note))
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action=f"kb_entry.{body.decision}",
        object_type="kb_entry",
        object_id=str(e.id),
        brand_id=e.brand_id,
        before=before,
        after={"status": e.status, "version": e.version, "note": body.note},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    await db.refresh(e)
    return (await _out(db, principal, [e]))[0]


@router.get("/entries/{eid}/versions", response_model=list[VersionOut])
async def entry_versions(
    eid: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[VersionOut]:
    e = await _get(db, principal, eid)
    rows = list(
        (
            await db.scalars(
                select(KbEntryVersion)
                .where(KbEntryVersion.entry_id == e.id)
                .order_by(KbEntryVersion.created_at.desc())
            )
        ).all()
    )
    emails = await _emails(db, {r.changed_by for r in rows})
    return [
        VersionOut(
            version=r.version,
            status=r.status,
            title=r.title,
            body=r.body,
            source_url=r.source_url,
            changed_by_email=emails.get(r.changed_by),
            note=r.note,
            created_at=r.created_at,
        )
        for r in rows
    ]
