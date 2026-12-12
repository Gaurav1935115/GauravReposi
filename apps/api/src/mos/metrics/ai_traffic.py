"""AI referral traffic: which GA4 sessions came from an AI assistant (ChatGPT, Gemini, Perplexity...).

A session counts as AI referral when its GA4 session source matches one of the patterns below (ChatGPT
adds utm_source=chatgpt.com to its links; the others arrive as referrers). Sessions where an assistant
opened a link without passing a source show up as Direct in GA4 and can't be counted here, so these
numbers are a floor, not the full AI influence. The same patterns are used in SQL and in Python.
"""

from __future__ import annotations

import re

# (engine, regex on lower-case GA4 session source). First match wins; fixed strings, never user input.
AI_ENGINES: tuple[tuple[str, str], ...] = (
    ("ChatGPT", r"chatgpt|openai"),
    ("Perplexity", r"perplexity"),
    ("Gemini", r"gemini\.google|^gemini$|bard\.google"),
    ("Copilot", r"copilot"),
    ("Claude", r"claude\.ai|^claude$"),
    ("Meta AI", r"(^|\.)meta\.ai$"),
    ("DeepSeek", r"deepseek"),
    ("Grok", r"(^|\.)grok\.com$|^grok$"),
    ("Mistral", r"chat\.mistral\.ai"),
    ("You.com", r"(^|\.)you\.com$"),
)


def engine(source: str | None) -> str | None:
    s = (source or "").lower()
    for name, pattern in AI_ENGINES:
        if re.search(pattern, s):
            return name
    return None


def engine_sql(column: str = "source") -> str:
    """BigQuery CASE expression giving the engine name, or null for non-AI sessions."""
    whens = " ".join(
        f"when regexp_contains(lower({column}), r'{pattern}') then '{name}'" for name, pattern in AI_ENGINES
    )
    return f"case {whens} end"
