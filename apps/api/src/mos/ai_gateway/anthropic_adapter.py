"""Claude adapter for the AI gateway. The only module that imports the Anthropic SDK (CLAUDE.md).

The API key is read from Secret Manager through a secret reference at call time, so it is never in
settings, logs or prompts. Output is constrained with structured outputs (`output_config.format`);
the gateway still validates it against the caller's Pydantic schema.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any, Literal

from anthropic import AsyncAnthropic
from anthropic.types.beta import BetaMessageParam, BetaOutputConfigParam

from mos.ai_gateway.gateway import ProviderResult

log = logging.getLogger(__name__)

# US$ per million tokens (input, output), Claude API list prices checked 2026-12-12.
PRICES_PER_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
}
# Unknown models are charged at the highest listed rate so the budget errs on the safe side.
_FALLBACK_PRICE = max(PRICES_PER_MTOK.values())

# JSON Schema keywords structured outputs accepts; length/format limits are checked afterwards by Pydantic.
_ALLOWED_KEYS = {"type", "properties", "required", "items", "enum", "description", "anyOf", "$defs", "$ref"}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    p_in, p_out = PRICES_PER_MTOK.get(model, _FALLBACK_PRICE)
    return (p_in * input_tokens + p_out * output_tokens) / Decimal(1_000_000)


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Keep only supported keywords and close every object (additionalProperties: false)."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key not in _ALLOWED_KEYS:
            continue
        if key in ("properties", "$defs"):
            out[key] = {k: strict_schema(v) for k, v in value.items()}
        elif key == "items":
            out[key] = strict_schema(value)
        elif key == "anyOf":
            out[key] = [strict_schema(v) for v in value]
        else:
            out[key] = value
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


class AnthropicAdapter:
    name = "anthropic"

    def __init__(
        self,
        api_key: Callable[[], str],
        *,
        max_tokens: int = 4000,
        effort: Literal["low", "medium", "high"] = "low",
    ) -> None:
        self._api_key = api_key
        self.max_tokens = max_tokens
        self.effort = effort

    async def complete(
        self, *, model: str, system: str, user: str, json_schema: dict[str, object]
    ) -> ProviderResult:
        messages: list[BetaMessageParam] = [{"role": "user", "content": user}]
        output_config: BetaOutputConfigParam = {
            "effort": self.effort,
            "format": {"type": "json_schema", "schema": strict_schema(dict(json_schema))},
        }
        async with AsyncAnthropic(api_key=self._api_key().strip(), max_retries=3) as client:
            response = await client.beta.messages.create(
                model=model,
                max_tokens=self.max_tokens,
                system=system,
                messages=messages,
                output_config=output_config,
                # A safety decline is re-run on a fallback model inside the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        usage = response.usage
        served_by = response.model
        if response.stop_reason in ("refusal", "max_tokens"):
            # Empty text fails schema validation, so the gateway retries or gives up; nothing is invented.
            log.warning("claude stopped without an answer: %s", response.stop_reason)
            text = ""
        else:
            text = next((b.text for b in response.content if b.type == "text"), "")
        return ProviderResult(
            text=text,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=cost_usd(served_by, usage.input_tokens, usage.output_tokens),
            model=served_by,
        )
