"""Write-only helper for the append-only audit log."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mos.models import AuditLog
from mos.security.redaction import redact


def record(
    session: AsyncSession,
    *,
    actor_type: str,
    actor_id: str,
    action: str,
    object_type: str,
    object_id: str,
    brand_id: uuid.UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip: str | None = None,
    request_id: str | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            object_type=object_type,
            object_id=object_id,
            brand_id=brand_id,
            before=redact(before) if before else None,
            after=redact(after) if after else None,
            ip=ip,
            request_id=request_id,
        )
    )
