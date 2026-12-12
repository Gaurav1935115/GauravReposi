"""Builds the runtime AI gateway from settings. Returns None when no provider key is configured,
so callers carry on without AI output (Action Centre items are stored without an explanation)."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Literal

from mos.ai_gateway.anthropic_adapter import AnthropicAdapter
from mos.ai_gateway.gateway import Gateway, Route, Tier
from mos.config import get_settings
from mos.secrets import DefaultSecretStore, SecretNotFound, SecretStore

log = logging.getLogger(__name__)


def build_gateway(
    store: SecretStore | None = None,
    *,
    max_tokens: int = 4000,
    effort: Literal["low", "medium", "high"] = "low",
    budget_usd: float | None = None,
) -> Gateway | None:
    """Defaults suit short explanations; Content Studio drafts ask for more tokens and effort."""
    settings = get_settings()
    ref = settings.anthropic_api_key_ref
    if not ref:
        return None
    store = store or DefaultSecretStore()
    try:
        store.get(ref)  # fail early (and quietly) while the secret has no version yet
    except SecretNotFound as e:
        log.info("AI gateway off: %s", e)
        return None
    adapter = AnthropicAdapter(lambda: store.get(ref), max_tokens=max_tokens, effort=effort)
    route = [Route("anthropic", settings.ai_model)]
    return Gateway(
        {"anthropic": adapter},
        {tier: route for tier in Tier},
        budget_remaining_usd=Decimal(
            str(budget_usd if budget_usd is not None else settings.ai_run_budget_usd)
        ),
    )
