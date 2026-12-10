"""The single gate every external write passes through (CLAUDE.md rule 2).

No executor may call an external API that changes state without `check()` returning.
Phase 0 ships the gate and its tests; executors arrive in later phases.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import IntEnum


class AutomationLevel(IntEnum):
    OBSERVE = 1
    RECOMMEND = 2
    APPROVAL = 3
    AUTONOMOUS = 4


class RiskClass(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3  # budget increases, bulk messaging, publishing, material price changes


class GateDenied(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ActionRequest:
    action_type: str
    risk: RiskClass
    financial_delta: Decimal  # positive = more spend / less revenue
    approved: bool
    approvals_count: int = 0


@dataclass(frozen=True)
class Policy:
    connection_level: AutomationLevel
    financial_limit: Decimal
    approvers_required: int = 1
    autonomous_rule_matched: bool = False


def check(req: ActionRequest, policy: Policy, *, kill_switch_on: bool) -> None:
    """Raise GateDenied unless the action may execute now."""
    if kill_switch_on:
        raise GateDenied("kill_switch")
    if policy.connection_level <= AutomationLevel.RECOMMEND:
        raise GateDenied("connection_not_enabled_for_writes")
    if req.financial_delta > policy.financial_limit:
        raise GateDenied("over_financial_limit")
    autonomous_ok = (
        policy.connection_level == AutomationLevel.AUTONOMOUS
        and policy.autonomous_rule_matched
        and req.risk == RiskClass.LOW
    )
    if autonomous_ok:
        return
    if not req.approved:
        raise GateDenied("approval_required")
    required = max(policy.approvers_required, 2 if req.risk == RiskClass.HIGH else 1)
    if req.approvals_count < required:
        raise GateDenied("insufficient_approvals")
