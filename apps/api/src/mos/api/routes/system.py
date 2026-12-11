from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.deps import require_any_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.models import SystemFlag

router = APIRouter(prefix="/api/v1/system", tags=["system"])


class KillSwitchIn(BaseModel):
    enabled: bool


async def kill_switch_on(db: AsyncSession) -> bool:
    flag = await db.scalar(select(SystemFlag).where(SystemFlag.key == "kill_switch"))
    # Fail closed: if the flag row is missing, external actions are treated as suspended.
    return True if flag is None else flag.value


@router.get("/kill-switch")
async def kill_switch_state(
    _: Principal = Depends(current_principal), db: AsyncSession = Depends(get_session)
) -> dict[str, bool]:
    return {"kill_switch": await kill_switch_on(db)}


@router.post("/kill-switch")
async def set_kill_switch(
    body: KillSwitchIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    require_any_brand_permission(principal, "system.kill_switch")
    flag = await db.scalar(select(SystemFlag).where(SystemFlag.key == "kill_switch").with_for_update())
    before = None if flag is None else flag.value
    if flag is None:
        flag = SystemFlag(key="kill_switch")
        db.add(flag)
    flag.value = body.enabled
    flag.changed_by = str(principal.user_id)
    flag.changed_at = datetime.now(UTC)
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="system.kill_switch.set",
        object_type="system_flag",
        object_id="kill_switch",
        before={"value": before},
        after={"value": body.enabled},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return {"kill_switch": body.enabled}
