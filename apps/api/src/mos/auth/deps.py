"""FastAPI helpers that turn RBAC failures into 403/404 consistently."""

import uuid

from fastapi import HTTPException, status

from mos.auth.rbac import Principal


def require_brand_permission(principal: Principal, permission: str, brand_id: uuid.UUID) -> None:
    # A brand the user has no role on is reported as not found, so brand existence doesn't leak.
    if brand_id not in principal.brands():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    if not principal.can(permission, brand_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission {permission}")


def require_any_brand_permission(principal: Principal, permission: str) -> None:
    if not any(principal.can(permission, b) for b in principal.brands()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission {permission}")
