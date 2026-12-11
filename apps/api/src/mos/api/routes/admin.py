"""User and role administration. Every change is audited."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.deps import require_any_brand_permission, require_brand_permission
from mos.auth.rbac import ROLE_PERMISSIONS, Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.errors import must
from mos.models import Role, User, UserBrandRole

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    status: str
    roles_by_brand: dict[str, list[str]]


class InviteIn(BaseModel):
    email: EmailStr
    name: str = ""


class RolesIn(BaseModel):
    roles: list[str]


def _managed_brands(principal: Principal) -> set[uuid.UUID]:
    return {b for b in principal.brands() if principal.can("users.manage", b)}


@router.get("/users", response_model=list[UserOut])
async def list_users(
    principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_session)
) -> list[UserOut]:
    require_any_brand_permission(principal, "users.manage")
    managed = _managed_brands(principal)
    me = must(await db.get(User, principal.user_id), "me")
    users = (await db.scalars(select(User).where(User.org_id == me.org_id).order_by(User.email))).all()
    rows = await db.execute(
        select(UserBrandRole.user_id, UserBrandRole.brand_id, Role.key)
        .join(Role, Role.id == UserBrandRole.role_id)
        .where(UserBrandRole.brand_id.in_(managed))
    )
    roles: dict[uuid.UUID, dict[str, list[str]]] = {}
    for uid, bid, key in rows:
        roles.setdefault(uid, {}).setdefault(str(bid), []).append(key)
    return [
        UserOut(
            id=str(u.id),
            email=u.email,
            name=u.name,
            status=u.status,
            roles_by_brand={b: sorted(r) for b, r in roles.get(u.id, {}).items()},
        )
        for u in users
    ]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def invite_user(
    body: InviteIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> UserOut:
    require_any_brand_permission(principal, "users.manage")
    email = str(body.email).lower()
    if await db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "User already exists")
    me = must(await db.get(User, principal.user_id), "me")
    user = User(org_id=me.org_id, email=email, name=body.name)
    db.add(user)
    await db.flush()
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="user.invite",
        object_type="user",
        object_id=str(user.id),
        after={"email": email},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return UserOut(id=str(user.id), email=user.email, name=user.name, status=user.status, roles_by_brand={})


@router.put("/users/{user_id}/brands/{brand_id}/roles", response_model=list[str])
async def set_roles(
    user_id: uuid.UUID,
    brand_id: uuid.UUID,
    body: RolesIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[str]:
    require_brand_permission(principal, "users.manage", brand_id)
    if user_id == principal.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot change your own roles")
    wanted = set(body.roles)
    unknown = wanted - set(ROLE_PERMISSIONS)
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown roles: {sorted(unknown)}")
    actor_roles = principal.brand_roles.get(brand_id, frozenset())
    # No privilege escalation: only an owner may grant or revoke owner; nobody grants permissions they lack.
    actor_perms = principal.permissions_for(brand_id)
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    current_rows = await db.execute(
        select(Role.key)
        .join(UserBrandRole, UserBrandRole.role_id == Role.id)
        .where(UserBrandRole.user_id == user_id, UserBrandRole.brand_id == brand_id)
    )
    current = {r for (r,) in current_rows}
    touched = wanted ^ current
    if "owner" in touched and "owner" not in actor_roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can grant or revoke owner")
    for role in touched:
        if not ROLE_PERMISSIONS[role] <= actor_perms:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"You cannot grant or revoke role {role}")
    await db.execute(
        delete(UserBrandRole).where(UserBrandRole.user_id == user_id, UserBrandRole.brand_id == brand_id)
    )
    role_ids = {r.key: r.id for r in (await db.scalars(select(Role).where(Role.key.in_(wanted)))).all()}
    for key in wanted:
        db.add(UserBrandRole(user_id=user_id, brand_id=brand_id, role_id=role_ids[key]))
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="user.roles.set",
        object_type="user",
        object_id=str(user_id),
        brand_id=brand_id,
        before={"roles": sorted(current)},
        after={"roles": sorted(wanted)},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return sorted(wanted)
