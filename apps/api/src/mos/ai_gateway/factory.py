"""Builds the runtime AI gateway from settings. Returns None when no provider key is configured,
so callers carry on without AI output (Action Centre items are stored without an explanation)."""

from __future__ import annotations

import logging
from decimal import Decimal

from mos.ai_gateway.anthropic_adapter import AnthropicAdapter
from mos.ai_gateway.gateway import Gateway, Route, Tier
from mos.config import get_settings
from mos.secrets import DefaultSecretStore, SecretNotFound, SecretStore

log = logging.getLogger(__name__)


def build_gateway(store: SecretStore | None = None) -> Gateway | None:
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
    adapter = AnthropicAdapter(lambda: store.get(ref))
    route = [Route("anthropic", settings.ai_model)]
    return Gateway(
        {"anthropic": adapter},
        {tier: route for tier in Tier},
        budget_remaining_usd=Decimal(str(settings.ai_run_budget_usd)),
    )
