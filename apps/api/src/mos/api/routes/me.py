from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.errors import must
from mos.models import Brand, User

router = APIRouter(prefix="/api/v1", tags=["me"])


class BrandOut(BaseModel):
    id: str
    slug: str
    name: str
    base_currency: str
    reporting_currency: str
    timezone: str
    roles: list[str]
    permissions: list[str]


class MeOut(BaseModel):
    id: str
    email: str
    name: str
    brands: list[BrandOut]


async def visible_brands(db: AsyncSession, principal: Principal) -> list[BrandOut]:
    ids = principal.brands()
    if not ids:
        return []
    rows = (await db.scalars(select(Brand).where(Brand.id.in_(ids), Brand.active).order_by(Brand.name))).all()
    return [
        BrandOut(
            id=str(b.id),
            slug=b.slug,
            name=b.name,
            base_currency=b.base_currency,
            reporting_currency=b.reporting_currency,
            timezone=b.timezone,
            roles=sorted(principal.brand_roles[b.id]),
            permissions=sorted(principal.permissions_for(b.id)),
        )
        for b in rows
    ]


@router.get("/me", response_model=MeOut)
async def me(
    principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_session)
) -> MeOut:
    user = must(await db.get(User, principal.user_id), "user")
    return MeOut(
        id=str(user.id), email=user.email, name=user.name, brands=await visible_brands(db, principal)
    )


@router.get("/brands", response_model=list[BrandOut])
async def brands(
    principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_session)
) -> list[BrandOut]:
    return await visible_brands(db, principal)
