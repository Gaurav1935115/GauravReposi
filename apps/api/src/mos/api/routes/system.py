from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos.db import get_session
from mos.models import SystemFlag

router = APIRouter(prefix="/api/v1/system", tags=["system"])


@router.get("/kill-switch")
async def kill_switch_state(session: AsyncSession = Depends(get_session)) -> dict[str, bool]:
    flag = await session.scalar(select(SystemFlag).where(SystemFlag.key == "kill_switch"))
    # Fail closed: if the flag row is missing, external actions are treated as suspended.
    return {"kill_switch": True if flag is None else flag.value}
