from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.oidc import Identity, IdTokenVerifier, InvalidToken
from mos.auth.sessions import create_session, destroy_session
from mos.config import get_settings
from mos.db import get_session
from mos.errors import must
from mos.models import Brand, Organization, Role, User, UserBrandRole

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class GoogleLogin(BaseModel):
    credential: str


class DevLogin(BaseModel):
    email: EmailStr
    name: str = ""


_verifier: IdTokenVerifier | None = None


def get_verifier() -> IdTokenVerifier:
    global _verifier
    if _verifier is None:
        s = get_settings()
        try:
            _verifier = IdTokenVerifier(
                client_id=s.oidc_client_id, jwks_url=s.oidc_jwks_url, allowed_domains=s.oidc_allowed_domains
            )
        except InvalidToken as e:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Sign-in is not configured") from e
    return _verifier


async def _resolve_user(db: AsyncSession, ident: Identity) -> User:
    """Only invited users may sign in. The configured bootstrap owner is the one exception,
    and only while no owner exists yet."""
    user = await db.scalar(select(User).where(User.sso_subject == ident.subject))
    if user is None:
        user = await db.scalar(select(User).where(User.email == ident.email))
        if user is not None:
            if user.sso_subject and user.sso_subject != ident.subject:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Account mismatch")
            user.sso_subject = ident.subject
    if user is None:
        user = await _bootstrap_owner(db, ident)
    if user is None or user.status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You have not been invited to Marketing OS")
    if ident.name and not user.name:
        user.name = ident.name
    return user


async def _bootstrap_owner(db: AsyncSession, ident: Identity) -> User | None:
    target = get_settings().bootstrap_owner_email.lower()
    if not target or ident.email != target:
        return None
    owner_role = must(await db.scalar(select(Role).where(Role.key == "owner")), "owner_role")
    if await db.scalar(select(UserBrandRole).where(UserBrandRole.role_id == owner_role.id).limit(1)):
        return None
    org = must(await db.scalar(select(Organization).limit(1)), "org")
    user = User(org_id=org.id, email=ident.email, name=ident.name, sso_subject=ident.subject)
    db.add(user)
    await db.flush()
    for brand in (await db.scalars(select(Brand))).all():
        db.add(UserBrandRole(user_id=user.id, brand_id=brand.id, role_id=owner_role.id))
    audit.record(
        db,
        actor_type="system",
        actor_id="bootstrap",
        action="user.bootstrap_owner",
        object_type="user",
        object_id=str(user.id),
        after={"email": ident.email},
    )
    return user


async def _login(
    db: AsyncSession, ident: Identity, request: Request, response: Response, method: str
) -> dict[str, str]:
    user = await _resolve_user(db, ident)
    user.last_login_at = datetime.now(UTC)
    await create_session(db, response, user, request)
    audit.record(
        db,
        actor_type="user",
        actor_id=str(user.id),
        action="auth.login",
        object_type="user",
        object_id=str(user.id),
        after={"method": method},
        ip=request.client.host if request.client else None,
    )
    await db.commit()
    return {"status": "ok"}


@router.post("/google")
async def google_login(
    body: GoogleLogin, request: Request, response: Response, db: AsyncSession = Depends(get_session)
) -> dict[str, str]:
    verifier = get_verifier()
    try:
        ident = verifier.verify(body.credential)
    except InvalidToken as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign-in failed") from e
    return await _login(db, ident, request, response, "google")


@router.post("/dev-login")
async def dev_login(
    body: DevLogin, request: Request, response: Response, db: AsyncSession = Depends(get_session)
) -> dict[str, str]:
    """Local development and tests only. Returns 404 in staging/prod."""
    if not get_settings().dev_login_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    email = str(body.email).lower()
    ident = Identity(subject=f"dev:{email}", email=email, name=body.name, hosted_domain=email.split("@")[1])
    return await _login(db, ident, request, response, "dev")


@router.post("/logout")
async def logout(
    request: Request, response: Response, db: AsyncSession = Depends(get_session)
) -> dict[str, str]:
    await destroy_session(db, request, response)
    await db.commit()
    return {"status": "ok"}
