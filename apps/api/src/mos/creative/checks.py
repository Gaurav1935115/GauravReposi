"""Deterministic checks on responsive search ad copy. No AI here.

Errors block approval: Google's hard limits (3-15 headlines of at most 30 characters, 2-4 descriptions
of at most 90, display paths of at most 15), duplicates, exclamation marks in headlines, repeated
punctuation, and any data amount, validity or price that isn't in the product facts or approved
Knowledge Base entries the copy was written from. Warnings guide the editor but don't block.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

from mos.content import checks as cc
from mos.creative.library import display_text

HEADLINE_MAX, DESCRIPTION_MAX, PATH_MAX = 30, 90, 15
HEADLINES_MIN, HEADLINES_MAX = 3, 15
DESCRIPTIONS_MIN, DESCRIPTIONS_MAX = 2, 4
CAPS_OK = {"ESIM", "USA", "UAE", "SIM", "INR", "USD", "EUR", "GBP", "SMS", "LTE", "FAQ", "24X7", "UK", "EU"}
CAPS_RE = re.compile(r"\b[A-Z]{4,}\b")
REPEAT_RE = re.compile(r"([!?.,])\1")


def _c(cid: str, level: cc.Level, message: str, items: tuple[str, ...] = ()) -> cc.Check:
    return cc.Check(cid, level, message, items)


def _len(text: str) -> int:
    return len(display_text(text))


def copy_text(copy: dict[str, Any]) -> str:
    parts = [*copy.get("headlines", []), *copy.get("descriptions", []), copy.get("path1") or "",
             copy.get("path2") or ""]  # fmt: skip
    return "\n".join(display_text(str(p)) for p in parts)


def structure_checks(copy: dict[str, Any], keyword: str) -> list[cc.Check]:
    heads = [str(h) for h in copy.get("headlines") or []]
    descs = [str(d) for d in copy.get("descriptions") or []]
    out: list[cc.Check] = []

    def count(cid: str, label: str, n: int, lo: int, hi: int) -> None:
        good = lo <= n <= hi
        out.append(
            _c(
                cid,
                "ok" if good else "error",
                f"{n} {label}." if good else f"{n} {label}; Google needs {lo} to {hi}.",
            )  # fmt: skip
        )

    count("ads.headline_count", "headlines", len(heads), HEADLINES_MIN, HEADLINES_MAX)
    count("ads.description_count", "descriptions", len(descs), DESCRIPTIONS_MIN, DESCRIPTIONS_MAX)

    def lengths(cid: str, label: str, items: list[str], limit: int) -> None:
        long = tuple(f"{t} ({_len(t)})" for t in items if _len(t) > limit)
        empty = sum(not t.strip() for t in items)
        if long or empty:
            msg = f"{label} over {limit} characters" if long else f"Empty {label.lower()}"
            out.append(_c(cid, "error", msg + ". Shorten or remove before approving.", long))
        else:
            out.append(_c(cid, "ok", f"{label}: all within {limit} characters."))

    lengths("ads.headline_length", "Headlines", heads, HEADLINE_MAX)
    lengths("ads.description_length", "Descriptions", descs, DESCRIPTION_MAX)
    paths = [str(copy.get(k) or "") for k in ("path1", "path2")]
    long_paths = tuple(p for p in paths if len(p) > PATH_MAX)
    out.append(
        _c("ads.path_length", "error", f"Display path over {PATH_MAX} characters.", long_paths)
        if long_paths
        else _c("ads.path_length", "ok", "Display paths fit.")
    )
    if paths[1] and not paths[0]:
        out.append(_c("ads.path_order", "error", "Path 2 needs a path 1."))
    if any(" " in p.strip() for p in paths):
        out.append(_c("ads.path_spaces", "warning", "Display paths read better without spaces; use hyphens."))

    def dupes(cid: str, label: str, items: list[str]) -> None:
        seen: set[str] = set()
        dup = []
        for t in items:
            k = " ".join(display_text(t).lower().split())
            if k in seen:
                dup.append(t)
            seen.add(k)
        if dup:
            out.append(_c(cid, "error", f"Duplicate {label}: Google rejects repeated assets.", tuple(dup)))

    dupes("ads.headline_duplicates", "headlines", heads)
    dupes("ads.description_duplicates", "descriptions", descs)

    bang = tuple(h for h in heads if "!" in h)
    if bang:
        out.append(_c("policy.headline_exclamation", "error", "Google doesn't allow '!' in headlines.", bang))
    repeated = tuple(t for t in heads + descs + paths if REPEAT_RE.search(t))
    if repeated:
        out.append(
            _c("policy.punctuation", "error", "Repeated punctuation is against Google's policy.", repeated)
        )
    caps = tuple(t for t in heads + descs if any(w not in CAPS_OK for w in CAPS_RE.findall(display_text(t))))
    if caps:
        out.append(_c("policy.caps", "warning", "Words in all capitals may be disapproved.", caps))

    kw = keyword.strip().lower()
    with_kw = sum(kw in display_text(h).lower() for h in heads)
    out.append(
        _c(
            "quality.keyword",
            "ok" if with_kw >= 2 else "warning",
            f"Keyword is in {with_kw} headlines."
            if with_kw >= 2
            else f"Keyword is in {with_kw} headline(s); put it in at least 2.",
        )  # fmt: skip
    )
    if HEADLINES_MIN <= len(heads) < 10:
        out.append(_c("quality.headlines", "warning", "Ad strength improves with 10-15 distinct headlines."))
    if DESCRIPTIONS_MIN <= len(descs) < DESCRIPTIONS_MAX:
        out.append(_c("quality.descriptions", "warning", "Ad strength improves with 4 descriptions."))
    return out


def run(copy: dict[str, Any], keyword: str, allowed: cc.Allowed) -> list[dict[str, Any]]:
    facts = cc.fact_checks({"body_markdown": copy_text(copy)}, allowed)
    return [asdict(c) | {"items": list(c.items)} for c in structure_checks(copy, keyword) + facts]


def blocking(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in checks if c.get("level") == "error"]


def fit(items: list[str], limit: int, n: int) -> tuple[list[str], list[str]]:
    """The first `n` distinct items within `limit` characters, and the ones dropped."""
    keep: list[str] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for raw in items:
        t = " ".join(str(raw).split())
        k = t.lower()
        if not t or _len(t) > limit or k in seen or len(keep) >= n:
            dropped.append(t)
            continue
        seen.add(k)
        keep.append(t)
    return keep, dropped
