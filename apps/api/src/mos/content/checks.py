"""Deterministic checks on a draft article. No AI here.

Fact checks compare every data amount (GB/MB), validity (days) and price in the draft with the product
facts and approved Knowledge Base text the draft was written from. A number that is not in those
sources is an error and blocks approval: the article must not promise a plan the store does not sell.
SEO checks are warnings: they guide the editor but don't block.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

Level = Literal["error", "warning", "ok"]

_NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
DATA_RE = re.compile(_NUM + r"\s?(gb|mb)\b", re.I)
DAYS_RE = re.compile(_NUM + r"[\s-]?days?\b", re.I)
PRICE_RE = re.compile(r"(?:us\$|\$|₹|rs\.?\s?|inr\s?|usd\s?|€|eur\s?|£|gbp\s?)" + _NUM, re.I)
PERCENT_RE = re.compile(_NUM + r"\s?%")
UNLIMITED_RE = re.compile(r"\bunlimited\b", re.I)
RISKY = (
    "cheapest",
    "lowest price",
    "best price",
    "guaranteed",
    "guarantee",
    "always works",
    "#1",
    "number one",
)
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
H2_RE = re.compile(r"^##\s+\S", re.M)


@dataclass(frozen=True)
class Check:
    id: str
    level: Level
    message: str
    items: tuple[str, ...] = ()


def _dec(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", "")).normalize()
    except InvalidOperation:
        return None


def _mb(amount: Decimal, unit: str) -> Decimal:
    return (amount * 1024 if unit.lower() == "gb" else amount).normalize()


@dataclass
class Allowed:
    data_mb: set[Decimal]
    days: set[Decimal]
    prices: set[Decimal]
    percents: set[Decimal]
    unlimited: bool


def allowed_from(facts: list[dict[str, Any]], kb_texts: list[str]) -> Allowed:
    """The numbers a draft may state: from product facts and from approved Knowledge Base entries."""
    a = Allowed(set(), set(), set(), set(), False)
    for f in facts:
        if f.get("data_mb") is not None:
            a.data_mb.add(Decimal(str(f["data_mb"])).normalize())
        if f.get("validity_days") is not None:
            a.days.add(Decimal(int(f["validity_days"])))
        if f.get("price") is not None:
            a.prices.add(Decimal(str(f["price"])).normalize())
        if f.get("data_unlimited"):
            a.unlimited = True
    for text in kb_texts:
        _collect(text, a)
    return a


def _collect(text: str, a: Allowed) -> None:
    for n, unit in DATA_RE.findall(text):
        if (d := _dec(n)) is not None:
            a.data_mb.add(_mb(d, unit))
    for n in DAYS_RE.findall(text):
        if (d := _dec(n)) is not None:
            a.days.add(d)
    for n in PRICE_RE.findall(text):
        if (d := _dec(n)) is not None:
            a.prices.add(d)
    for n in PERCENT_RE.findall(text):
        if (d := _dec(n)) is not None:
            a.percents.add(d)
    if UNLIMITED_RE.search(text):
        a.unlimited = True


def draft_text(draft: dict[str, Any]) -> str:
    parts = [draft.get("meta_title", ""), draft.get("meta_description", ""), draft.get("h1", "")]
    parts.append(draft.get("body_markdown", ""))
    for qa in draft.get("faq") or []:
        parts += [qa.get("question", ""), qa.get("answer", "")]
    return "\n".join(str(p) for p in parts)


def fact_checks(draft: dict[str, Any], allowed: Allowed) -> list[Check]:
    text = draft_text(draft)
    found = Allowed(set(), set(), set(), set(), False)
    _collect(text, found)
    out: list[Check] = []

    def compare(cid: str, label: str, have: set[Decimal], ok: set[Decimal], fmt: str) -> None:
        bad = sorted(have - ok)
        if bad:
            out.append(
                Check(
                    cid,
                    "error",
                    f"{label} not found in the product facts or approved entries. "
                    "Fix or remove before approving.",
                    tuple(fmt.format(_plain(b)) for b in bad),
                )
            )
        else:
            out.append(
                Check(cid, "ok", f"{label}: all match the sources." if have else f"{label}: none stated.")
            )

    compare("facts.data", "Data amounts", found.data_mb, allowed.data_mb, "{} MB")
    compare("facts.validity", "Validity periods", found.days, allowed.days, "{} days")
    compare("facts.price", "Prices", found.prices, allowed.prices, "{}")
    compare("facts.percent", "Percentages", found.percents, allowed.percents, "{}%")
    if found.unlimited and not allowed.unlimited:
        out.append(
            Check(
                "facts.unlimited",
                "error",
                "Says 'unlimited', but no matching unlimited plan or approved entry.",
            )
        )
    lower = text.lower()
    risky = tuple(w for w in RISKY if w in lower)
    if risky:
        out.append(
            Check(
                "claims.risky",
                "warning",
                "Superlatives or guarantees need an approved claim to back them.",
                risky,
            )
        )
    return out


def _plain(d: Decimal) -> str:
    return format(d, "f")


def seo_checks(draft: dict[str, Any], keyword: str) -> list[Check]:
    out: list[Check] = []
    kw = keyword.strip().lower()
    title = str(draft.get("meta_title", ""))
    desc = str(draft.get("meta_description", ""))
    h1 = str(draft.get("h1", ""))
    body = str(draft.get("body_markdown", ""))
    slug = str(draft.get("slug", ""))

    def add(cid: str, good: bool, ok_msg: str, bad_msg: str) -> None:
        out.append(Check(cid, "ok" if good else "warning", ok_msg if good else bad_msg))

    add(
        "seo.title_length",
        30 <= len(title) <= 60,
        f"Meta title is {len(title)} characters.",
        f"Meta title is {len(title)} characters; aim for 30-60.",
    )
    add(
        "seo.description_length",
        120 <= len(desc) <= 160,
        f"Meta description is {len(desc)} characters.",
        f"Meta description is {len(desc)} characters; aim for 120-160.",
    )
    add(
        "seo.keyword_title",
        kw in title.lower(),
        "Keyword is in the meta title.",
        "Keyword is not in the meta title.",
    )
    add("seo.keyword_h1", kw in h1.lower(), "Keyword is in the H1.", "Keyword is not in the H1.")
    add(
        "seo.keyword_description",
        kw in desc.lower(),
        "Keyword is in the meta description.",
        "Keyword is not in the meta description.",
    )
    first = " ".join(body.split()[:100]).lower()
    add(
        "seo.keyword_intro",
        kw in first,
        "Keyword appears in the first 100 words.",
        "Keyword does not appear in the first 100 words.",
    )
    h2s = len(H2_RE.findall(body))
    add("seo.headings", h2s >= 3, f"{h2s} H2 sections.", f"Only {h2s} H2 sections; aim for at least 3.")
    words = len(re.findall(r"\w+", body))
    add("seo.length", words >= 600, f"{words} words.", f"{words} words; most guides need 600 or more.")
    add("seo.faq", len(draft.get("faq") or []) >= 3, "Has an FAQ.", "Add at least 3 FAQ questions.")
    add(
        "seo.slug",
        bool(SLUG_RE.match(slug)),
        "Slug is clean.",
        "Slug should be lowercase words joined by hyphens.",
    )
    return out


def run(draft: dict[str, Any], keyword: str, allowed: Allowed) -> list[dict[str, Any]]:
    return [
        asdict(c) | {"items": list(c.items)} for c in fact_checks(draft, allowed) + seo_checks(draft, keyword)
    ]


def blocking(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in checks if c.get("level") == "error"]
