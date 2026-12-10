"""Log/payload redaction. Applied to every log record and every stored API request/response."""

import re
from typing import Any

SENSITIVE_KEYS = re.compile(
    r"(pass(word)?|secret|token|api[_-]?key|authorization|cookie|refresh|client[_-]?secret|"
    r"access[_-]?token|private[_-]?key|email|phone)",
    re.I,
)
PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    (re.compile(r"\+?\d[\d\s-]{8,}\d"), "[PHONE]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [REDACTED]"),
    (re.compile(r"shp(at|ca|pa|ss)_[A-Fa-f0-9]{20,}"), "[SHOPIFY_TOKEN]"),
    (re.compile(r"sk-[A-Za-z0-9_-]{16,}"), "[API_KEY]"),
    (re.compile(r"ya29\.[A-Za-z0-9._-]+"), "[GOOGLE_TOKEN]"),
]
REDACTED = "[REDACTED]"


def redact_text(text: str) -> str:
    for pattern, repl in PATTERNS:
        text = pattern.sub(repl, text)
    return text


def redact(value: Any, _key: str | None = None) -> Any:
    if _key is not None and SENSITIVE_KEYS.search(_key):
        return REDACTED
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
