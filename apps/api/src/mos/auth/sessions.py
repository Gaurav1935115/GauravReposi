"""Server-side sessions, CSRF and the request Principal."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from mos.auth.rbac import Principal
from mos.config import get_settings
from mos.db import get_session
from mos.models import Role, Session, User, UserBrandRole

SESSION_COOKIE = "mos_session"
CSRF_COOKIE = "mos_csrf"  # readable by JS; echoed in X-CSRF-Token (double submit + server check)
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create_session(db: AsyncSession, response: Response, user: User, request: Request) -> None:
    settings = get_settings()
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)
    db.add(
        Session(
            token_hash=_hash(token),
            user_id=user.id,
            csrf_token=csrf,
            expires_at=expires,
            ip=request.client.host if request.client else None,
            user_agent=(request.headers.get("user-agent") or "")[:512],
        )
    )
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        max_age=max_age,
        httponly=False,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


async def destroy_session(db: AsyncSession, request: Request, response: Response) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await db.execute(delete(Session).where(Session.token_hash == _hash(token)))
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


async def load_principal(db: AsyncSession, user: User) -> Principal:
    rows = await db.execute(
        select(UserBrandRole.brand_id, Role.key)
        .join(Role, Role.id == UserBrandRole.role_id)
        .where(UserBrandRole.user_id == user.id)
    )
    brand_roles: dict[uuid.UUID, set[str]] = {}
    for brand_id, role_key in rows:
        brand_roles.setdefault(brand_id, set()).add(role_key)
    return Principal(
        user_id=user.id, email=user.email, brand_roles={b: frozenset(r) for b, r in brand_roles.items()}
    )


async def current_principal(request: Request, db: AsyncSession = Depends(get_session)) -> Principal:
    unauthorised = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise unauthorised
    sess = await db.scalar(select(Session).where(Session.token_hash == _hash(token)))
    if sess is None or sess.expires_at <= datetime.now(UTC):
        raise unauthorised
    if request.method not in SAFE_METHODS:
        header = request.headers.get(CSRF_HEADER, "")
        if not header or not secrets.compare_digest(header, sess.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF check failed")
    user = await db.get(User, sess.user_id)
    if user is None or user.status != "active":
        raise unauthorised
    return await load_principal(db, user)
