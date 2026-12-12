"""Opportunity queue: deterministic rules that turn data the platform already holds into ranked organic
growth opportunities. No AI; unit-tested.

Four kinds, each from its own stored source:
- search_near_miss  Search Console queries at average positions 4-20 with real demand (last 28 days).
- competitor_gap    keywords a tracked competitor ranks for on page one and the brand doesn't (latest
                    competitor check per market and language), and keywords where a competitor is above
                    the brand.
- ai_answer_gap     tracked AI prompts where assistants named a competitor but not the brand (latest
                    AI answers check).
- link_gap          sites linking to two or more competitors but not the brand (latest backlink check).

"Extra visits a month" is an ESTIMATE: demand (Search Console impressions or DataForSEO search volume)
times the gap between an assumed click-through rate at a better position and today's. The curve below is
a fixed assumption, shown on the page; it is never presented as measured data. AI-answer and link
opportunities have no visit estimate (None) and are ranked by their own evidence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

KINDS = ("search_near_miss", "competitor_gap", "ai_answer_gap", "link_gap")
KIND_LABELS = {
    "search_near_miss": "Search Console near miss",
    "competitor_gap": "Competitor keyword",
    "ai_answer_gap": "AI answer gap",
    "link_gap": "Link gap",
}
# Assumed organic click-through rate by Google position (a conservative blend of public CTR studies). Used
# only for the labelled estimate.
CTR_CURVE = {1: 0.28, 2: 0.15, 3: 0.10, 4: 0.07, 5: 0.05, 6: 0.04, 7: 0.03, 8: 0.025, 9: 0.02, 10: 0.018}
CTR_PAGE_TWO = 0.01
TARGET_POSITION = 3  # near misses: what moving into the top three would bring
GAP_TARGET_POSITION = 5  # competitor keywords: what ranking mid page one would bring
NEAR_MISS_POSITIONS = (4.0, 20.0)
DAYS_PER_MONTH = 30.4
PER_KIND_LIMIT = 150  # opportunities kept per kind (and per market for competitor keywords)
LINK_MIN_COMPETITORS = 2
LINK_MAX_SPAM = 30
NEW_DAYS = 7


def ctr(position: float | None) -> float:
    if position is None or position > 20:
        return 0.0
    p = max(1, round(position))
    return CTR_CURVE.get(p, CTR_PAGE_TWO)


def effort_for_difficulty(kd: int | None) -> str:
    if kd is None:
        return "medium"
    return "low" if kd < 30 else "medium" if kd < 60 else "high"


def priority(est_visits: float | None, effort: str) -> str:
    """For visit-estimated kinds: high from 300 extra visits a month, medium from 50; one step lower when
    the effort is high."""
    if est_visits is None:
        return "low"
    level = 2 if est_visits >= 300 else 1 if est_visits >= 50 else 0
    if effort == "high":
        level = max(0, level - 1)
    return ("low", "medium", "high")[level]


@dataclass
class Candidate:
    kind: str
    key: str  # what the opportunity is about (query, keyword, prompt, domain), unique per kind and market
    market: str | None
    title: str
    action: str  # what to do, one line
    est_visits: float | None  # ESTIMATE, extra organic visits a month; None = not estimated
    demand: int | None  # impressions a month (Search Console) or searches a month (DataForSEO)
    position: float | None  # the brand's position today
    effort: str  # low | medium | high
    priority: str  # high | medium | low
    score: float  # sort key within a priority
    evidence: dict[str, Any] = field(default_factory=dict)
    source: str = ""


def near_misses(rows: list[dict[str, Any]], days: int, min_impressions: int) -> list[Candidate]:
    """Search Console queries (key, clicks, impressions, position, top_page over `days`)."""
    lo, hi = NEAR_MISS_POSITIONS
    out: list[Candidate] = []
    for r in rows:
        pos, imp = r.get("position"), int(r.get("impressions") or 0)
        if pos is None or not lo <= pos <= hi or imp < min_impressions:
            continue
        clicks = int(r.get("clicks") or 0)
        monthly = imp * DAYS_PER_MONTH / days
        actual = clicks / imp if imp else 0.0
        est = max(0.0, monthly * (ctr(TARGET_POSITION) - actual))
        effort = "low" if pos <= 10 else "medium"
        page = r.get("top_page")
        out.append(
            Candidate(
                kind="search_near_miss",
                key=str(r["key"]).lower(),
                market=None,
                title=str(r["key"]),
                action=(
                    f"Improve {page} for this query" if page else "Create or improve a page for this query"
                )
                + f": average position {pos:.1f}, top three would earn more clicks.",
                est_visits=round(est, 1),
                demand=round(monthly),
                position=round(float(pos), 1),
                effort=effort,
                priority=priority(est, effort),
                score=est,
                evidence={
                    "clicks": clicks,
                    "impressions": imp,
                    "ctr": round(actual, 4),
                    "days": days,
                    "top_page": page,
                },  # fmt: skip
                source="search_console",
            )
        )
    return _top(out)


def competitor_keywords(
    rows: list[dict[str, Any]], market: str, label: str, language: str
) -> list[Candidate]:
    """Gap and outranked keywords from one competitor check (CompetitorKeyword rows as dicts)."""
    out: list[Candidate] = []
    for r in rows:
        vol = r.get("search_volume")
        if not vol:
            continue
        ours = r.get("our_position")
        comps = sorted(r.get("competitors") or [], key=lambda c: c.get("position") or 999)
        names = ", ".join(f"{c.get('name')} #{c.get('position') or '?'}" for c in comps[:3])
        effort = effort_for_difficulty(r.get("difficulty"))
        if r.get("kind") == "gap":
            est = vol * ctr(GAP_TARGET_POSITION)
            action = f"No page ranks yet; {names} on page one. Create a page targeting it."
        else:
            best = r.get("best_position") or (comps[0].get("position") if comps else None)
            est = max(0.0, vol * (ctr(best) - ctr(ours)))
            page = r.get("our_url")
            action = (
                f"You rank #{ours}"
                + (f" with {page}" if page else "")
                + f"; {names} above you. Strengthen it."
            )
        out.append(
            Candidate(
                kind="competitor_gap",
                key=str(r["keyword"]).lower(),
                market=market,
                title=str(r["keyword"]),
                action=action,
                est_visits=round(est, 1),
                demand=int(vol),
                position=None if ours is None else float(ours),
                effort=effort,
                priority=priority(est, effort),
                score=est,
                evidence={
                    "list": r.get("kind"),
                    "market": label,
                    "language": language,
                    "competitors": comps[:5],
                    "difficulty": r.get("difficulty"),
                    "cpc": r.get("cpc"),
                    "intent": r.get("intent"),
                    "our_url": r.get("our_url"),
                },
                source="dataforseo labs",
            )
        )
    return _top(out)


def ai_gaps(answers: list[dict[str, Any]], brand: str, country: str | None) -> list[Candidate]:
    """Per prompt, the assistants (latest answers) that named a competitor but not the brand."""
    by_prompt: dict[str, list[dict[str, Any]]] = {}
    for a in answers:
        if a.get("error"):
            continue
        by_prompt.setdefault(str(a["prompt_text"]), []).append(a)
    out: list[Candidate] = []
    for prompt, rows in by_prompt.items():
        missing = [
            a
            for a in rows
            if not a.get("mentioned") and [b for b in a.get("brands_in_order") or [] if b != brand]
        ]
        if not missing:
            continue
        rivals = sorted({b for a in missing for b in a.get("brands_in_order") or [] if b != brand})
        engines = sorted({str(a["engine"]) for a in missing})
        level = (
            "high"
            if len(engines) >= 2 and len(rivals) >= 2
            else "medium"
            if len(engines) >= 2 or len(rivals) >= 2
            else "low"
        )
        out.append(
            Candidate(
                kind="ai_answer_gap",
                key=prompt.lower(),
                market=country,
                title=prompt,
                action=(
                    f"{', '.join(engines)} name {', '.join(rivals[:4])} but not {brand}. Publish a clear, "
                    "citable answer page."
                ),
                est_visits=None,
                demand=None,
                position=None,
                effort="medium",
                priority=level,
                score=float(len(engines) * 10 + len(rivals)),
                evidence={"engines": engines, "competitors": rivals, "answered": len(rows)},
                source="dataforseo llm responses",
            )
        )
    return _top(out)


def link_gaps(rows: list[dict[str, Any]]) -> list[Candidate]:
    """Sites linking to competitors but not the brand (BacklinkGap rows as dicts); likely spam left out."""
    out: list[Candidate] = []
    for r in rows:
        n = int(r.get("competitor_count") or 0)
        spam, rank = r.get("spam_score"), r.get("domain_rank")
        if n < LINK_MIN_COMPETITORS or (spam is not None and spam >= LINK_MAX_SPAM):
            continue
        rk = int(rank or 0)
        level = "high" if n >= 3 and rk >= 400 else "medium" if rk >= 200 else "low"
        out.append(
            Candidate(
                kind="link_gap",
                key=str(r["domain"]).lower(),
                market=None,
                title=str(r["domain"]),
                action=(
                    f"Links to {', '.join((r.get('competitors') or [])[:4])} but not you. "
                    "Review it as an outreach prospect."
                ),
                est_visits=None,
                demand=None,
                position=None,
                effort="high",
                priority=level,
                score=float(rk * n),
                evidence={
                    "competitors": r.get("competitors") or [],
                    "domain_rank": rank,
                    "spam_score": spam,
                    "backlinks": r.get("backlinks"),
                    "nofollow": r.get("nofollow"),
                },  # fmt: skip
                source="dataforseo backlinks",
            )
        )
    return _top(out)


def _top(items: list[Candidate]) -> list[Candidate]:
    items.sort(key=lambda c: (-c.score, c.key))
    return items[:PER_KIND_LIMIT]


PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def order(row: dict[str, Any]) -> tuple[int, float, int, float, str]:
    """Queue order: priority; then estimated extra visits (estimated kinds first); then the kind's own
    score (AI gaps before link gaps); then name."""
    est = row.get("est_visits")
    return (
        PRIORITY_ORDER.get(row["priority"], 3),
        -float(est) if est is not None else 0.0,
        KINDS.index(row["kind"]) if row["kind"] in KINDS else 9,
        -float(row.get("score") or 0),
        str(row["title"]).lower(),
    )
