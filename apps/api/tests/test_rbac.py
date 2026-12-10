import uuid

import pytest

from mos.auth.rbac import ROLE_PERMISSIONS, Forbidden, Principal, require

BRAND_A, BRAND_B = uuid.uuid4(), uuid.uuid4()


def principal(roles_a: set[str], roles_b: set[str] | None = None) -> Principal:
    br = {BRAND_A: frozenset(roles_a)}
    if roles_b is not None:
        br[BRAND_B] = frozenset(roles_b)
    return Principal(user_id=uuid.uuid4(), email="u@example.com", brand_roles=br)


@pytest.mark.parametrize("role", sorted(ROLE_PERMISSIONS))
def test_every_role_can_view_dashboard_on_own_brand(role: str) -> None:
    require(principal({role}), "dashboard.view", BRAND_A)


@pytest.mark.parametrize("role", sorted(ROLE_PERMISSIONS))
def test_no_role_leaks_to_other_brand(role: str) -> None:
    p = principal({role})
    for perm in ROLE_PERMISSIONS[role]:
        with pytest.raises(Forbidden):
            require(p, perm, BRAND_B)


def test_roles_are_per_brand() -> None:
    p = principal({"admin"}, {"viewer"})
    require(p, "integrations.manage", BRAND_A)
    with pytest.raises(Forbidden):
        require(p, "integrations.manage", BRAND_B)


def test_only_owner_controls_kill_switch() -> None:
    holders = [r for r, perms in ROLE_PERMISSIONS.items() if "system.kill_switch" in perms]
    assert holders == ["owner"]


def test_high_risk_approval_restricted() -> None:
    holders = {r for r, perms in ROLE_PERMISSIONS.items() if "actions.approve.high_risk" in perms}
    assert holders == {"executive", "owner"}
