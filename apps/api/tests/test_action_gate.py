from decimal import Decimal

import pytest

from mos.actions.gate import ActionRequest, AutomationLevel, GateDenied, Policy, RiskClass, check

L3 = Policy(connection_level=AutomationLevel.APPROVAL, financial_limit=Decimal("1000"))


def req(**kw: object) -> ActionRequest:
    base: dict[str, object] = dict(
        action_type="google_ads.add_negative_keyword",
        risk=RiskClass.LOW,
        financial_delta=Decimal("0"),
        approved=True,
        approvals_count=1,
    )
    base.update(kw)
    return ActionRequest(**base)  # type: ignore[arg-type]


def denied(r: ActionRequest, p: Policy, kill: bool = False) -> str:
    with pytest.raises(GateDenied) as e:
        check(r, p, kill_switch_on=kill)
    return e.value.reason


def test_approved_low_risk_passes() -> None:
    check(req(), L3, kill_switch_on=False)


def test_kill_switch_blocks_everything() -> None:
    assert denied(req(), L3, kill=True) == "kill_switch"


@pytest.mark.parametrize("level", [AutomationLevel.OBSERVE, AutomationLevel.RECOMMEND])
def test_observe_and_recommend_never_write(level: AutomationLevel) -> None:
    assert denied(req(), Policy(level, Decimal("1e9"))) == "connection_not_enabled_for_writes"


def test_unapproved_blocked_at_l3() -> None:
    assert denied(req(approved=False, approvals_count=0), L3) == "approval_required"


def test_financial_limit() -> None:
    assert denied(req(financial_delta=Decimal("1000.01")), L3) == "over_financial_limit"


def test_high_risk_needs_two_approvals() -> None:
    assert denied(req(risk=RiskClass.HIGH), L3) == "insufficient_approvals"
    check(req(risk=RiskClass.HIGH, approvals_count=2), L3, kill_switch_on=False)


def test_l4_autonomous_only_for_low_risk_matched_rule() -> None:
    l4 = Policy(AutomationLevel.AUTONOMOUS, Decimal("100"), autonomous_rule_matched=True)
    check(req(approved=False, approvals_count=0), l4, kill_switch_on=False)
    assert denied(req(approved=False, approvals_count=0, risk=RiskClass.MEDIUM), l4) == "approval_required"
    no_rule = Policy(AutomationLevel.AUTONOMOUS, Decimal("100"), autonomous_rule_matched=False)
    assert denied(req(approved=False, approvals_count=0), no_rule) == "approval_required"
