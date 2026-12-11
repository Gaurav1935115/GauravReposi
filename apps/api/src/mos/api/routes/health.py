from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from mos import __version__
from mos.db import get_session

router = APIRouter(tags=["health"])

# Cloud Run's front end reserves some paths ending in "z" (it answers /healthz itself with a 404), so the
# public checks use /health and /ready; the *z forms stay for local tooling and in-container probes.


@router.get("/health")
@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@router.get("/ready")
@router.get("/readyz")
async def readyz(session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    await session.execute(text("select 1"))
    return {"status": "ready"}
