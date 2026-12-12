"""Keyword rankings from DataForSEO SERP checks: latest position, change since the previous check, history.

Pure functions over `stg_dataforseo__serp_rank_daily` rows, so the numbers are deterministic and tested.
A null rank is an observation ("not in the first `depth` results"), never a missing value to fill in.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

Movement = Literal["up", "down", "same", "new", "lost", "none", "first"]
BUCKETS = ((3, "top_3"), (10, "top_10"), (20, "top_20"))


@dataclass
class KeywordRank:
    keyword: str
    country: str
    device: str
    date: dt.date
    rank: int | None
    depth: int
    url: str | None
    previous_date: dt.date | None
    previous_rank: int | None
    change: int | None  # positions gained (+) or lost (-); None unless ranked on both checks
    movement: Movement
    best_rank: int | None
    competitors: list[str]
    history: list[tuple[dt.date, int | None]] = field(default_factory=list)


def _movement(rank: int | None, prev: int | None, has_prev: bool) -> tuple[int | None, Movement]:
    if not has_prev:
        return None, "first"
    if rank is not None and prev is not None:
        change = prev - rank
        return change, "up" if change > 0 else "down" if change < 0 else "same"
    if rank is not None:
        return None, "new"
    if prev is not None:
        return None, "lost"
    return None, "none"


def _domain(d: str) -> str:
    return d.lower().removeprefix("www.")


def keyword_ranks(rows: list[dict[str, Any]], target_domain: str | None = None) -> list[KeywordRank]:
    """One entry per keyword x country x device, from its newest check, compared with the check before."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault((r["keyword"], r["country"], r["device"]), []).append(r)
    out: list[KeywordRank] = []
    for (kw, country, device), checks in groups.items():
        checks.sort(key=lambda r: r["date"])
        last = checks[-1]
        prev = checks[-2] if len(checks) > 1 else None
        rank = last.get("rank_group")
        change, movement = _movement(rank, prev.get("rank_group") if prev else None, prev is not None)
        ranked = [c["rank_group"] for c in checks if c.get("rank_group") is not None]
        own = _domain(target_domain or last.get("target_domain") or "")
        competitors = [
            d
            for d in (last.get("top_domains") or [])
            if not own or not (_domain(d) == own or _domain(d).endswith("." + own))
        ][:5]
        out.append(
            KeywordRank(
                keyword=kw,
                country=country,
                device=device,
                date=last["date"],
                rank=rank,
                depth=int(last.get("depth") or 20),
                url=last.get("url"),
                previous_date=prev["date"] if prev else None,
                previous_rank=prev.get("rank_group") if prev else None,
                change=change,
                movement=movement,
                best_rank=min(ranked) if ranked else None,
                competitors=competitors,
                history=[(c["date"], c.get("rank_group")) for c in checks],
            )
        )
    # Best positions first; keywords not in the checked results last, alphabetically.
    out.sort(key=lambda k: (k.rank is None, k.rank or 0, k.keyword, k.country, k.device))
    return out


def summary(ranks: list[KeywordRank]) -> dict[str, int]:
    s = {"tracked": len(ranks), "not_ranking": sum(1 for k in ranks if k.rank is None)}
    for limit, key in BUCKETS:
        s[key] = sum(1 for k in ranks if k.rank is not None and k.rank <= limit)
    for m in ("up", "down", "new", "lost"):
        s[m] = sum(1 for k in ranks if k.movement == m)
    return s


def data_status(fetched_at: datetime | None, now: datetime) -> Literal["live", "cached", "unavailable"]:
    """Checks run once a day: live if the newest is under 36 hours old."""
    if fetched_at is None:
        return "unavailable"
    return "live" if now - fetched_at <= timedelta(hours=36) else "cached"
