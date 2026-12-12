"""Claude adapter and gateway factory: no network, the SDK client is replaced by a fake."""

from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel, Field

from mos.ai_gateway import anthropic_adapter as aa
from mos.ai_gateway import factory
from mos.ai_gateway.gateway import Tier
from mos.config import get_settings
from mos.secrets import SecretNotFound


class Out(BaseModel):
    text: str = Field(min_length=3, max_length=50)


def test_strict_schema_closes_objects_and_drops_unsupported_keywords() -> None:
    s = aa.strict_schema(Out.model_json_schema())
    assert s == {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
        "additionalProperties": False,
    }


def test_cost() -> None:
    assert aa.cost_usd("claude-opus-5-5", 1_000_000, 100_000) == Decimal("6")
    # unknown model: charged at the highest listed rate
    assert aa.cost_usd("other", 1_000_000, 0) == Decimal("4")


class FakeClient:
    calls: list[dict[str, Any]] = []
    reply: Any = None

    def __init__(self, api_key: str, max_retries: int) -> None:
        assert api_key == "sk-test"

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *a: object) -> None:
        return None

    @property
    def beta(self) -> Any:
        return SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **kw: Any) -> Any:
        FakeClient.calls.append(kw)
        return FakeClient.reply


def _resp(stop: str, text: str) -> Any:
    return SimpleNamespace(
        stop_reason=stop,
        model="claude-opus-5-5",
        content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=1000, output_tokens=100),
    )


async def test_adapter_sends_schema_and_returns_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aa, "AsyncAnthropic", FakeClient)
    FakeClient.calls = []
    FakeClient.reply = _resp("end_turn", '{"text": "hello"}')
    r = await aa.AnthropicAdapter(lambda: "sk-test").complete(
        model="claude-opus-5-5", system="s", user="u", json_schema=Out.model_json_schema()
    )
    assert r.text == '{"text": "hello"}' and r.cost_usd == Decimal("0.006")
    kw = FakeClient.calls[0]
    assert kw["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert kw["fallbacks"] == "default" and "sk-test" not in str(kw)


async def test_adapter_refusal_gives_empty_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aa, "AsyncAnthropic", FakeClient)
    FakeClient.reply = _resp("refusal", "")
    r = await aa.AnthropicAdapter(lambda: "sk-test").complete(model="m", system="s", user="u", json_schema={})
    assert r.text == ""


class Store:
    def __init__(self, value: str | None) -> None:
        self.value = value

    def get(self, ref: str) -> str:
        if self.value is None:
            raise SecretNotFound("no version")
        return self.value


def test_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    monkeypatch.delenv("MOS_ANTHROPIC_API_KEY_REF", raising=False)
    assert factory.build_gateway(Store("k")) is None  # not configured
    monkeypatch.setenv("MOS_ANTHROPIC_API_KEY_REF", "gsm:projects/p/secrets/k/versions/latest")
    get_settings.cache_clear()
    assert factory.build_gateway(Store(None)) is None  # secret has no version yet
    g = factory.build_gateway(Store("k"))
    assert g is not None and g.routes[Tier.STANDARD][0].model == "claude-opus-5-5"
    assert g.budget_remaining == Decimal("1.0")
    get_settings.cache_clear()
