"""Deterministic reading of one AI answer: is the brand named, where, is its site cited, which
competitors are named. No AI here: plain text matching on the answer and its citations, unit-tested.

Answers are untrusted external text. They are only searched and shown (escaped), never executed or
passed to another model as instructions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

ENGINES: dict[str, dict[str, Any]] = {
    # key: DataForSEO platform path, default model, label, rough cost per answer (budget check only).
    "chatgpt": {"platform": "chat_gpt", "model": "gpt-4.1-mini", "label": "ChatGPT", "estimate": "0.05"},
    "gemini": {"platform": "gemini", "model": "gemini-2.5-flash", "label": "Gemini", "estimate": "0.03"},
    "perplexity": {"platform": "perplexity", "model": "sonar", "label": "Perplexity", "estimate": "0.02"},
    "claude": {"platform": "claude", "model": "claude-sonnet-4-5", "label": "Claude", "estimate": "0.05"},
}
DEFAULT_ENGINES = ["chatgpt", "gemini", "perplexity"]

# Starting competitor lists; editable per brand on the page.
DEFAULT_COMPETITORS: dict[str, list[dict[str, Any]]] = {
    "etravelsim": [
        {"name": "Airalo", "terms": ["Airalo"], "domain": "airalo.com"},
        {"name": "Holafly", "terms": ["Holafly"], "domain": "holafly.com"},
        {"name": "Saily", "terms": ["Saily"], "domain": "saily.com"},
        {"name": "Nomad", "terms": ["Nomad eSIM", "getnomad"], "domain": "getnomad.app"},
        {"name": "Ubigi", "terms": ["Ubigi"], "domain": "ubigi.com"},
        {"name": "Maya Mobile", "terms": ["Maya Mobile", "Maya eSIM"], "domain": "maya.net"},
        {"name": "Yesim", "terms": ["Yesim"], "domain": "yesim.app"},
        {"name": "Jetpac", "terms": ["Jetpac"], "domain": "jetpacglobal.com"},
    ],
    "matrix": [
        {"name": "Airalo", "terms": ["Airalo"], "domain": "airalo.com"},
        {"name": "Holafly", "terms": ["Holafly"], "domain": "holafly.com"},
        {"name": "T-Sim", "terms": ["T-Sim", "TSim"], "domain": "tsim.in"},
        {"name": "ZetSIM", "terms": ["ZetSIM", "Zet SIM"], "domain": "zetsim.com"},
        {"name": "Airtel", "terms": ["Airtel"], "domain": "airtel.in"},
        {"name": "Jio", "terms": ["Jio"], "domain": "jio.com"},
        {"name": "Jetpac", "terms": ["Jetpac"], "domain": "jetpacglobal.com"},
    ],
}


@dataclass(frozen=True)
class Reading:
    mentioned: bool
    position: int | None  # 1 = the brand is the first one named among the brand and its competitors
    cited: bool  # the brand's site is among the answer's citations
    cited_urls: list[str]
    brands_in_order: list[str]  # brand and competitors in order of first mention
    competitors_cited: list[str]
    citations: list[dict[str, str]] = field(default_factory=list)


def _first(text: str, terms: list[str]) -> int | None:
    hits = []
    for term in terms:
        t = term.strip()
        if not t:
            continue
        m = re.search(rf"(?<![\w.-]){re.escape(t)}(?![\w-])", text, re.I)
        if m:
            hits.append(m.start())
    return min(hits) if hits else None


def domain_of(url: str) -> str:
    host = urlsplit(url if "//" in url else f"//{url}").hostname or ""
    return host.lower().removeprefix("www.")


def _matches(host: str, domain: str) -> bool:
    d = domain.lower().removeprefix("www.")
    return bool(d) and (host == d or host.endswith("." + d))


def answer_text(result: dict[str, Any]) -> str:
    parts = []
    for item in result.get("items") or []:
        for sec in item.get("sections") or []:
            if sec.get("text"):
                parts.append(str(sec["text"]))
        if not item.get("sections") and item.get("text"):
            parts.append(str(item["text"]))
    return "\n\n".join(parts)


def citations(result: dict[str, Any]) -> list[dict[str, str]]:
    """Sources the answer cites (annotations), de-duplicated by URL, in order."""
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for item in result.get("items") or []:
        for sec in item.get("sections") or []:
            for a in sec.get("annotations") or []:
                url = str(a.get("url") or "")
                if url and url not in seen:
                    seen.add(url)
                    out.append({"url": url, "title": str(a.get("title") or ""), "domain": domain_of(url)})
    return out


def read(
    text: str,
    cites: list[dict[str, str]],
    *,
    brand_name: str,
    brand_terms: list[str],
    brand_domain: str,
    competitors: list[dict[str, Any]],
) -> Reading:
    terms = [brand_name, brand_domain, *brand_terms]
    found: list[tuple[int, str]] = []
    own = _first(text, terms)
    if own is not None:
        found.append((own, brand_name))
    for c in competitors:
        pos = _first(text, [c["name"], *(c.get("terms") or []), c.get("domain") or ""])
        if pos is not None:
            found.append((pos, c["name"]))
    found.sort()
    order = [name for _, name in found]
    cited_urls = [c["url"] for c in cites if _matches(c["domain"], brand_domain)]
    comp_cited = [
        c["name"]
        for c in competitors
        if c.get("domain") and any(_matches(x["domain"], c["domain"]) for x in cites)
    ]
    return Reading(
        mentioned=own is not None,
        position=order.index(brand_name) + 1 if own is not None else None,
        cited=bool(cited_urls),
        cited_urls=cited_urls,
        brands_in_order=order,
        competitors_cited=comp_cited,
        citations=cites,
    )


@dataclass(frozen=True)
class EngineSummary:
    engine: str
    answers: int
    mentioned: int
    cited: int
    mention_rate: float | None
    citation_rate: float | None
    avg_position: float | None


def summarise(rows: list[dict[str, Any]]) -> list[EngineSummary]:
    """Per engine over a set of answers (errors excluded)."""
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r.get("error"):
            continue
        by.setdefault(r["engine"], []).append(r)
    out = []
    for eng, rs in by.items():
        n = len(rs)
        m = sum(1 for r in rs if r["mentioned"])
        c = sum(1 for r in rs if r["cited"])
        pos = [r["position"] for r in rs if r.get("position")]
        out.append(
            EngineSummary(
                eng, n, m, c, m / n if n else None, c / n if n else None, sum(pos) / len(pos) if pos else None
            )
        )
    out.sort(key=lambda s: list(ENGINES).index(s.engine) if s.engine in ENGINES else 99)
    return out


def share_of_voice(rows: list[dict[str, Any]], names: list[str]) -> list[dict[str, Any]]:
    """For the brand and each competitor: in how many answers it is named, and how often first."""
    valid = [r for r in rows if not r.get("error")]
    n = len(valid)
    out: list[dict[str, Any]] = []
    for name in names:
        named = sum(1 for r in valid if name in (r.get("brands_in_order") or []))
        first = sum(1 for r in valid if (r.get("brands_in_order") or [None])[0] == name)
        out.append({"name": name, "answers": named, "first": first, "share": named / n if n else None})
    out.sort(key=lambda x: (-int(x["answers"]), -int(x["first"]), str(x["name"])))
    return out
