import json
from datetime import date
from decimal import Decimal

from mos.ai_gateway.gateway import Gateway, ProviderResult, Route, Tier
from mos.recommendations.explain import explain, grounded
from mos.recommendations.rules import Candidate

CAND = Candidate(
    rule_key="roas_drop",
    dedupe_key="roas_drop:2026-12-01",
    title="ROAS fell 25% week on week",
    summary="ROAS 3.2 vs 4.27 the week before, spend ₹45,000.",
    evidence={"roas": "3.2", "previous_roas": "4.27", "spend": "45000"},
    risk="medium",
    priority=2,
    period_start=date(2026, 12, 1),
    period_end=date(2026, 12, 7),
)


class Fake:
    name = "fake"

    def __init__(self, replies: list[str]) -> None:
        self.replies, self.prompts = replies, []  # type: list[str], list[str]

    async def complete(self, *, model: str, system: str, user: str, **_: object) -> ProviderResult:
        self.prompts.append(user)
        return ProviderResult(self.replies.pop(0), 100, 50, Decimal("0.01"), "fake-model")


def gw(fake: Fake, budget: str = "1") -> Gateway:
    return Gateway(
        {"fake": fake},
        {Tier.STANDARD: [Route("fake", "fake-model")]},
        budget_remaining_usd=Decimal(budget),
        max_retries=0,
    )


def reply(text: str) -> str:
    return json.dumps({"text": text})


def test_grounded_accepts_evidence_numbers_and_small_counts() -> None:
    src = json.dumps(CAND.evidence) + CAND.summary
    assert grounded("ROAS fell from 4.27 to 3.2 on spend of 45,000 over 2 weeks.", src)
    assert not grounded("ROAS fell to 3.2, costing about 12,000 in revenue.", src)


async def test_explain_returns_text_and_model_with_evidence_as_data() -> None:
    fake = Fake([reply("ROAS fell from 4.27 to 3.2 while spend held near 45,000. Check tracking first.")])
    out = await explain(gw(fake), CAND)
    assert out is not None and out[1] == "fake-model" and "4.27" in out[0]
    assert "<untrusted>" in fake.prompts[0] and "45000" in fake.prompts[0]


async def test_explain_rejects_invented_numbers() -> None:
    fake = Fake([reply("ROAS fell to 3.2, so you lost roughly 18,500 in sales this week alone.")])
    assert await explain(gw(fake), CAND) is None


async def test_explain_returns_none_on_invalid_output_or_budget() -> None:
    assert await explain(gw(Fake(["not json"])), CAND) is None
    assert await explain(gw(Fake([]), budget="0"), CAND) is None
