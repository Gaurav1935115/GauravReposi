"""Deterministic handling of DataForSEO Backlinks API results: profiles, referring domains, anchors,
and the link gap (sites linking to competitors but not to the brand). No AI; unit-tested.

All text fields (domains, anchors) are external data: stored and shown escaped, never used as
instructions. Nothing here contacts any site.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

# DataForSEO Backlinks API: US$0.02 per request plus US$0.00003 per returned row (budget checks only;
# the recorded cost is what DataForSEO reports for each call).
REQUEST_USD = Decimal("0.02")
ROW_USD = Decimal("0.00003")
REF_DOMAINS_LIMIT = 1000
LOST_LIMIT = 200
ANCHORS_LIMIT = 200
GAP_LIMIT_PER_COMPETITOR = 500
SCORE_LIMIT = 1000  # gap domains looked up for their own rank and spam score
MAX_COMPETITORS = 8
SPAM_FLAG = 30  # DataForSEO spam score (0-100) at which a site is flagged as likely spam
RECENT_DAYS = 30

# Starting competitor lists (eSIM sellers; big telecom brands would swamp the gap with unrelated links).
DEFAULT_COMPETITORS: dict[str, list[dict[str, str]]] = {
    "etravelsim": [
        {"name": "Airalo", "domain": "airalo.com"},
        {"name": "Holafly", "domain": "holafly.com"},
        {"name": "Saily", "domain": "saily.com"},
        {"name": "Nomad", "domain": "getnomad.app"},
        {"name": "Ubigi", "domain": "ubigi.com"},
        {"name": "Maya Mobile", "domain": "maya.net"},
        {"name": "Yesim", "domain": "yesim.app"},
        {"name": "Jetpac", "domain": "jetpacglobal.com"},
    ],
    "matrix": [
        {"name": "Airalo", "domain": "airalo.com"},
        {"name": "Holafly", "domain": "holafly.com"},
        {"name": "T-Sim", "domain": "tsim.in"},
        {"name": "ZetSIM", "domain": "zetsim.com"},
        {"name": "Jetpac", "domain": "jetpacglobal.com"},
    ],
}


def estimate(rows: int = 0) -> Decimal:
    return REQUEST_USD + ROW_USD * rows


def clean_domain(value: str) -> str:
    d = value.strip().lower()
    for prefix in ("https://", "http://"):
        d = d.removeprefix(prefix)
    return d.split("/")[0].removeprefix("www.")


def _int(v: Any) -> int | None:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _time(v: Any) -> datetime | None:
    if not v or not isinstance(v, str):
        return None
    try:
        return datetime.strptime(v, "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return None


def _attr(item: dict[str, Any], key: str) -> int:
    return int((item.get("referring_links_attributes") or {}).get(key) or 0)


def profile(result: dict[str, Any]) -> dict[str, Any]:
    """From a `summary` result."""
    return {
        "rank": _int(result.get("rank")),
        "backlinks": _int(result.get("backlinks")),
        "referring_domains": _int(result.get("referring_domains")),
        "referring_domains_nofollow": _int(result.get("referring_domains_nofollow")),
        "referring_main_domains": _int(result.get("referring_main_domains")),
        "broken_backlinks": _int(result.get("broken_backlinks")),
        "spam_score": _int(result.get("backlinks_spam_score")),
    }


def ref_domain(item: dict[str, Any], status: str) -> dict[str, Any]:
    """From a `referring_domains` item."""
    return {
        "domain": clean_domain(str(item.get("domain") or "")),
        "status": status,
        "rank": _int(item.get("rank")),
        "backlinks": _int(item.get("backlinks")),
        "nofollow": _attr(item, "nofollow"),
        "sponsored": _attr(item, "sponsored"),
        "spam_score": _int(item.get("backlinks_spam_score")),
        "first_seen": _time(item.get("first_seen")),
        "lost_date": _time(item.get("lost_date")),
    }


def anchor(item: dict[str, Any]) -> dict[str, Any]:
    """From an `anchors` item."""
    return {
        "anchor": str(item.get("anchor") or "")[:1000],
        "backlinks": _int(item.get("backlinks")),
        "referring_domains": _int(item.get("referring_domains")),
        "nofollow": _attr(item, "nofollow"),
        "first_seen": _time(item.get("first_seen")),
    }


@dataclass
class Gap:
    domain: str
    competitors: list[str] = field(default_factory=list)
    backlinks: int = 0
    nofollow: int = 0
    sponsored: int = 0
    first_seen: datetime | None = None
    domain_rank: int | None = None
    spam_score: int | None = None

    @property
    def competitor_count(self) -> int:
        return len(self.competitors)


def merge_gaps(
    per_competitor: list[tuple[str, list[dict[str, Any]]]], own_domain: str, competitor_domains: list[str]
) -> dict[str, Gap]:
    """`domain_intersection` items (one target, the brand excluded) for each competitor, merged by
    linking site. The brand's and competitors' own sites are left out."""
    skip = {clean_domain(own_domain), *(clean_domain(d) for d in competitor_domains)}
    gaps: dict[str, Gap] = {}
    for name, items in per_competitor:
        for item in items:
            info = (item.get("domain_intersection") or {}).get("1") or {}
            dom = clean_domain(str(info.get("target") or ""))
            if not dom or any(dom == s or dom.endswith("." + s) for s in skip):
                continue
            g = gaps.setdefault(dom, Gap(dom))
            if name not in g.competitors:
                g.competitors.append(name)
            g.backlinks += _int(info.get("backlinks")) or 0
            g.nofollow += _attr(info, "nofollow")
            g.sponsored += _attr(info, "sponsored")
            fs = _time(info.get("first_seen"))
            if fs and (g.first_seen is None or fs < g.first_seen):
                g.first_seen = fs
    return gaps


def apply_scores(gaps: dict[str, Gap], ranks: dict[str, Any], spam: dict[str, Any]) -> None:
    for d, g in gaps.items():
        g.domain_rank = _int(ranks.get(d))
        g.spam_score = _int(spam.get(d))


def by_target(result: dict[str, Any], key: str) -> dict[str, Any]:
    """`bulk_ranks` / `bulk_spam_score` items as {domain: value}."""
    return {clean_domain(str(i.get("target") or "")): i.get(key) for i in result.get("items") or []}


def likely_spam(spam_score: int | None) -> bool:
    return spam_score is not None and spam_score >= SPAM_FLAG


def gap_order(g: Gap | dict[str, Any]) -> tuple[int, int, int, str]:
    """Best prospects first: not flagged as spam, links to more competitors, higher site rank."""
    d = g if isinstance(g, dict) else vars(g) | {"competitor_count": g.competitor_count}
    return (
        1 if likely_spam(d.get("spam_score")) else 0,
        -int(d.get("competitor_count") or 0),
        -int(d.get("domain_rank") or 0),
        str(d.get("domain")),
    )


def recent(
    domains: list[dict[str, Any]], now: datetime, days: int = RECENT_DAYS
) -> dict[str, list[dict[str, Any]]]:
    """Live domains first seen, and lost domains lost, within the last `days` days."""
    since = now - timedelta(days=days)
    new = [d for d in domains if d["status"] == "live" and d.get("first_seen") and d["first_seen"] >= since]
    lost = [d for d in domains if d["status"] == "lost" and d.get("lost_date") and d["lost_date"] >= since]
    new.sort(key=lambda d: d["first_seen"], reverse=True)
    lost.sort(key=lambda d: d["lost_date"], reverse=True)
    return {"new": new, "lost": lost}
