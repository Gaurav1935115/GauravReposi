"""Deterministic handling of DataForSEO Labs results for Competitor Intelligence: search footprints,
suggested competitors, the keyword gap (keywords a competitor ranks for and the brand doesn't) and
keywords where a competitor outranks the brand, plus the change since the previous check. No AI;
unit-tested.

Labs figures are DataForSEO's estimates from their own keyword database (rankings they observed,
traffic estimated from search volume and position), not the competitors' real analytics. The page says
so. Keywords, titles and URLs are external text: stored and shown escaped, never used as instructions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from mos.backlinks.analysis import DEFAULT_COMPETITORS, clean_domain

__all__ = ["DEFAULT_COMPETITORS", "clean_domain"]

# DataForSEO Labs: US$0.01 per task plus US$0.0001 per returned item (budget checks only; the recorded
# cost is what DataForSEO reports for each call).
TASK_USD = Decimal("0.01")
ROW_USD = Decimal("0.0001")
SUGGEST_LIMIT = 30
KEYWORDS_LIMIT = 300  # per competitor, per list (gap, outranked)
MAX_COMPETITORS = 8
TOP_POSITION = 10  # a gap keyword counts when the competitor is on page one
MAX_TOPIC_WORDS = 30
MAX_MARKETS = 10

DEFAULT_TOPIC_WORDS = [
    "esim", "e-sim", "e sim", "sim card", "sim", "roaming", "data plan", "mobile data", "internet",
    "wifi", "hotspot", "travel data", "prepaid",
]  # fmt: skip
DEFAULT_LOCATION = {"etravelsim": "United States", "matrix": "India"}
# Google markets and the search language DataForSEO Labs uses for each (Labs rejects a language the
# market doesn't support, e.g. English for Germany). Non-English markets get native-language keywords.
MARKETS: dict[str, str] = {
    "United States": "en", "United Kingdom": "en", "India": "en", "Canada": "en", "Australia": "en",
    "Ireland": "en", "New Zealand": "en", "Singapore": "en", "United Arab Emirates": "en",
    "Hong Kong": "en", "Malaysia": "en", "Philippines": "en", "South Africa": "en",
    "Germany": "de", "Austria": "de", "Switzerland": "de", "France": "fr", "Spain": "es", "Mexico": "es",
    "Italy": "it", "Netherlands": "nl", "Portugal": "pt", "Brazil": "pt", "Poland": "pl", "Sweden": "sv",
    "Japan": "ja",
}  # fmt: skip
LOCATIONS = list(MARKETS)
# Other languages DataForSEO Labs accepts for a market (checked live 12 Dec 2026; Germany and Spain take
# only their own language). The default above comes first.
OTHER_LANGUAGES: dict[str, list[str]] = {
    "Canada": ["fr"], "Switzerland": ["fr", "it"], "India": ["hi"], "United Arab Emirates": ["ar"],
}  # fmt: skip
LANGUAGE_NAMES = {
    "en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "nl": "Dutch",
    "pt": "Portuguese", "pl": "Polish", "sv": "Swedish", "ja": "Japanese", "hi": "Hindi", "ar": "Arabic",
}  # fmt: skip


def languages(market: str) -> list[str]:
    """Search languages a market can be checked in, its default first."""
    first = MARKETS.get(market, "en")
    return [first] + [x for x in OTHER_LANGUAGES.get(market, []) if x != first]


# A tracked entry is a market checked in one language. Its key is the market name for the market's default
# language ("Switzerland") and "market|language" for another one ("Switzerland|fr"), so keys saved before
# languages could be added still read as the default language.
KEY_SEP = "|"


def target_key(market: str, language: str) -> str:
    return market if language == languages(market)[0] else f"{market}{KEY_SEP}{language}"


def parse_target(key: str) -> tuple[str, str]:
    """(market, language) of a tracked entry's key; the market's default language when none is given."""
    market, _, language = key.partition(KEY_SEP)
    return market, language or languages(market)[0]


def valid_target(key: str) -> bool:
    market, language = parse_target(key)
    return market in MARKETS and language in languages(market)


def target_label(key: str) -> str:
    """ "Switzerland (French)" where a market can be checked in more than one language, else "Germany"."""
    market, language = parse_target(key)
    return f"{market} ({LANGUAGE_NAMES.get(language, language)})" if len(languages(market)) > 1 else market


def all_targets() -> list[str]:
    return [target_key(m, x) for m in MARKETS for x in languages(m)]


def clean_competitors(items: list[dict[str, Any]], own: str) -> list[dict[str, Any]]:
    """Named competitor domains, cleaned, without the brand's own domain or duplicates."""
    out: list[dict[str, Any]] = []
    for c in items:
        d = clean_domain(str(c.get("domain") or ""))
        if "." not in d or d == own or any(x["domain"] == d for x in out):
            continue
        out.append({"name": str(c.get("name") or d).strip()[:100] or d, "domain": d})
    return out[:MAX_COMPETITORS]


def estimate(rows: int = 0) -> Decimal:
    return TASK_USD + ROW_USD * rows


def _int(v: Any) -> int | None:
    return int(round(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def clean_words(words: list[str]) -> list[str]:
    out: list[str] = []
    for w in words:
        x = " ".join(str(w).lower().split())[:40]
        if x and x not in out:
            out.append(x)
    return out[:MAX_TOPIC_WORDS]


def topic_regex(words: list[str]) -> str | None:
    """A regex for DataForSEO's `keyword_data.keyword` filter: the keyword contains any topic word."""
    ws = clean_words(words)
    return "|".join(re.escape(w) for w in ws) if ws else None


def footprint(result: dict[str, Any]) -> dict[str, Any]:
    """From a `domain_rank_overview` result: organic keywords, position buckets and estimated traffic."""
    items = result.get("items") or []
    org = ((items[0].get("metrics") or {}).get("organic") or {}) if items else {}
    if not org:
        return {"keywords": 0, "etv": 0.0, "top3": 0, "top10": 0, "pos_11_20": 0, "traffic_value": 0.0,
                "is_new": 0, "is_up": 0, "is_down": 0, "is_lost": 0}  # fmt: skip
    top3 = (_int(org.get("pos_1")) or 0) + (_int(org.get("pos_2_3")) or 0)
    return {
        "keywords": _int(org.get("count")) or 0,
        "etv": _num(org.get("etv")) or 0.0,
        "top3": top3,
        "top10": top3 + (_int(org.get("pos_4_10")) or 0),
        "pos_11_20": _int(org.get("pos_11_20")) or 0,
        "traffic_value": _num(org.get("estimated_paid_traffic_cost")) or 0.0,
        "is_new": _int(org.get("is_new")) or 0,
        "is_up": _int(org.get("is_up")) or 0,
        "is_down": _int(org.get("is_down")) or 0,
        "is_lost": _int(org.get("is_lost")) or 0,
    }


def suggestions(result: dict[str, Any], own: str, tracked: list[str]) -> list[dict[str, Any]]:
    """From `competitors_domain`: domains sharing the most keywords with the brand, excluding the brand
    itself and competitors already tracked."""
    skip = {clean_domain(own), *(clean_domain(t) for t in tracked)}
    out: list[dict[str, Any]] = []
    for item in result.get("items") or []:
        d = clean_domain(str(item.get("domain") or ""))
        if not d or d in skip:
            continue
        full = ((item.get("full_domain_metrics") or {}).get("organic")) or {}
        out.append(
            {
                "domain": d,
                "shared_keywords": _int(item.get("intersections")) or 0,
                "avg_position": _num(item.get("avg_position")),
                "keywords": _int(full.get("count")) or 0,
                "etv": _num(full.get("etv")) or 0.0,
            }
        )
    return out


def _names(name: str, domain: str) -> list[str]:
    """Lowercase forms of a brand that mark a keyword as branded ("airalo", "maya mobile", "mayamobile",
    "maya" from maya.net)."""
    n = " ".join(name.lower().split())
    stem = clean_domain(domain).split(".")[0]
    forms = {n, n.replace(" ", ""), stem, stem.replace("-", " ")}
    return sorted(f for f in forms if len(f) >= 3)


def brand_regex(brands: list[tuple[str, str]]) -> str:
    """A regex for DataForSEO's `not_regex` filter, so branded keywords don't use up the row limit."""
    forms = sorted({f for name, dom in brands for f in _names(name, dom)})
    return "|".join(re.escape(f) for f in forms)


def branded(keyword: str, brands: list[tuple[str, str]]) -> bool:
    k = keyword.lower()
    return any(re.search(rf"\b{re.escape(f)}\b", k) for name, dom in brands for f in _names(name, dom))


@dataclass
class Keyword:
    keyword: str
    search_volume: int | None = None
    cpc: float | None = None
    difficulty: int | None = None
    intent: str | None = None
    our_position: int | None = None
    our_url: str | None = None
    competitors: list[dict[str, Any]] = field(default_factory=list)  # [{name, position, url}]

    @property
    def competitor_count(self) -> int:
        return len(self.competitors)

    @property
    def best(self) -> dict[str, Any] | None:
        if not self.competitors:
            return None
        return min(self.competitors, key=lambda c: (c["position"] or 999, c["name"]))


def _serp(el: dict[str, Any] | None) -> tuple[int | None, str | None]:
    el = el or {}
    return _int(el.get("rank_group")), (str(el["url"])[:1000] if el.get("url") else None)


def merge_keywords(
    per: list[tuple[str, list[dict[str, Any]]]], kind: str, brands: list[tuple[str, str]]
) -> dict[str, Keyword]:
    """Merge per-competitor `domain_intersection` items (target1 = competitor, target2 = brand).

    kind "gap": the brand doesn't rank (intersections=false); kept when the competitor is in the top 10.
    kind "behind": both rank and the competitor is higher. Branded keywords (any tracked brand's name,
    the brand's own included) are dropped: nobody wins "airalo esim" from Airalo.
    """
    out: dict[str, Keyword] = {}
    for name, items in per:
        for item in items:
            kd = item.get("keyword_data") or {}
            word = " ".join(str(kd.get("keyword") or "").split())
            if not word or branded(word, brands):
                continue
            pos, url = _serp(item.get("first_domain_serp_element"))
            if pos is None:
                continue
            our_pos, our_url = _serp(item.get("second_domain_serp_element"))
            if kind == "gap" and pos > TOP_POSITION:
                continue
            if kind == "behind" and (our_pos is None or pos >= our_pos):
                continue
            k = out.get(word.lower())
            if k is None:
                info = kd.get("keyword_info") or {}
                k = out[word.lower()] = Keyword(
                    keyword=word,
                    search_volume=_int(info.get("search_volume")),
                    cpc=_num(info.get("cpc")),
                    difficulty=_int((kd.get("keyword_properties") or {}).get("keyword_difficulty")),
                    intent=((kd.get("search_intent_info") or {}).get("main_intent")) or None,
                    our_position=our_pos if kind == "behind" else None,
                    our_url=our_url if kind == "behind" else None,
                )
            if not any(c["name"] == name for c in k.competitors):
                k.competitors.append({"name": name, "position": pos, "url": url})
    return out


def keyword_order(k: dict[str, Any]) -> tuple[int, int, str]:
    """Biggest opportunity first: search volume, then how many competitors win it."""
    return (-(k.get("search_volume") or 0), -(k.get("competitor_count") or 0), k.get("keyword") or "")


def delta(now: float | int | None, before: float | int | None) -> float | None:
    if now is None or before is None:
        return None
    return float(now) - float(before)


def pct_change(now: float | None, before: float | None) -> float | None:
    if now is None or before is None or before == 0:
        return None
    return (now - before) / before


def new_keywords(current: list[str], previous: list[str] | None) -> set[str]:
    """Keywords in this check's list but not the previous one's. Nothing is "new" on the first check."""
    if previous is None:
        return set()
    before = {k.lower() for k in previous}
    return {k.lower() for k in current} - before
