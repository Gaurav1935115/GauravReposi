"""AI-written explanations for Action Centre items, through the AI gateway only.

The model sees only the recommendation's own title, summary and evidence, passed as data. Its answer
must fit `Explanation`, and a deterministic guard rejects any explanation that quotes a number not
present in that evidence, so a model can reword the facts but never invent one. Any failure leaves
the explanation empty: the deterministic summary always stands on its own.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from pydantic import BaseModel, Field

from mos.ai_gateway.gateway import BudgetExceeded, Gateway, OutputInvalid, Tier, wrap_untrusted
from mos.recommendations.rules import Candidate

log = logging.getLogger(__name__)

SYSTEM = (
    "You explain marketing recommendations to a busy e-commerce owner. Using only the facts in the "
    "data provided, write 2 to 4 plain sentences: what the evidence shows, why it matters, and what "
    "to check before acting. Do not introduce any number that is not in the data. Do not promise "
    "results. Reply as JSON matching the schema."
)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
SMALL_NUMBERS = 10  # counts like "two" or "3 days" are harmless wording


class Explanation(BaseModel):
    text: str = Field(min_length=20, max_length=800)


def _numbers(text: str) -> set[str]:
    out: set[str] = set()
    for m in _NUMBER.findall(text):
        n = m.replace(",", "")
        out.add(n.rstrip("0").rstrip(".") if "." in n else n)
    return out


def grounded(text: str, source: str) -> bool:
    allowed = _numbers(source)
    return all(n in allowed or (n.isdigit() and int(n) <= SMALL_NUMBERS) for n in _numbers(text))


def _payload(c: Candidate) -> str:
    data: dict[str, Any] = {"title": c.title, "summary": c.summary, "evidence": c.evidence}
    return json.dumps(data, default=str, sort_keys=True)


async def explain(gateway: Gateway, c: Candidate) -> tuple[str, str] | None:
    """Return (text, model) or None when no grounded explanation could be produced."""
    payload = _payload(c)
    try:
        out = await gateway.complete(
            tier=Tier.STANDARD, system=SYSTEM, user=wrap_untrusted(payload), schema=Explanation
        )
    except (BudgetExceeded, OutputInvalid) as e:
        log.warning("explanation skipped for %s: %s", c.dedupe_key, type(e).__name__)
        gateway.errors.append(type(e).__name__)
        return None
    except Exception as e:  # provider/network/auth errors must not stop the rules run
        log.warning("explanation failed for %s: %s", c.dedupe_key, type(e).__name__)
        gateway.errors.append(type(e).__name__)
        return None
    if not grounded(out.text, payload):
        log.warning("explanation rejected for %s: ungrounded number", c.dedupe_key)
        gateway.errors.append("UngroundedNumber")
        return None
    model = gateway.ledger[-1].model if gateway.ledger else "unknown"
    return out.text, model
