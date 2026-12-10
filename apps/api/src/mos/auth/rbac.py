"""Role → permission matrix and brand-scoped authorisation.

Permissions are evaluated per brand: a user may be admin on one brand and viewer on
another. The static matrix below seeds the DB and is the reference for permission tests.
"""

from dataclasses import dataclass, field
from uuid import UUID

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "viewer": frozenset({"dashboard.view"}),
    "analyst": frozenset({"dashboard.view", "reports.export", "integrations.view"}),
    "editor": frozenset({"dashboard.view", "content.edit"}),
    "specialist": frozenset(
        {"dashboard.view", "reports.export", "integrations.view", "actions.view", "actions.propose"}
    ),
    "marketing_manager": frozenset(
        {
            "dashboard.view",
            "reports.export",
            "integrations.view",
            "actions.view",
            "actions.propose",
            "actions.approve.standard",
            "content.edit",
            "content.approve",
        }
    ),
    "executive": frozenset(
        {
            "dashboard.view",
            "reports.export",
            "actions.view",
            "actions.approve.standard",
            "actions.approve.high_risk",
        }
    ),
    "admin": frozenset(
        {
            "dashboard.view",
            "reports.export",
            "integrations.view",
            "integrations.manage",
            "actions.view",
            "actions.propose",
            "actions.approve.standard",
            "users.manage",
            "automation.configure",
            "content.edit",
            "content.approve",
        }
    ),
}
# Owner = everything, including the kill switch and high-risk approvals.
ROLE_PERMISSIONS["owner"] = frozenset().union(*ROLE_PERMISSIONS.values()) | {"system.kill_switch"}


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    email: str
    brand_roles: dict[UUID, frozenset[str]] = field(default_factory=dict)  # brand_id -> role keys

    def brands(self) -> frozenset[UUID]:
        return frozenset(self.brand_roles)

    def permissions_for(self, brand_id: UUID) -> frozenset[str]:
        roles = self.brand_roles.get(brand_id, frozenset())
        perms: set[str] = set()
        for r in roles:
            perms |= ROLE_PERMISSIONS.get(r, frozenset())
        return frozenset(perms)

    def can(self, permission: str, brand_id: UUID) -> bool:
        return permission in self.permissions_for(brand_id)


class Forbidden(Exception):
    pass


def require(principal: Principal, permission: str, brand_id: UUID) -> None:
    """Raise Forbidden unless the principal holds `permission` on `brand_id`.
    A brand the principal has no role on is indistinguishable from a missing brand."""
    if not principal.can(permission, brand_id):
        raise Forbidden(f"{permission} on brand denied")
