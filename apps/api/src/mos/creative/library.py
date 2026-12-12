"""The Google Ads ad library: live responsive search ads and how each of their assets performs.

Everything here comes from the Google Ads Data Transfer (stg_google_ads__ads, stg_google_ads__ad_daily).
Google labels each headline and description per ad (BEST, GOOD, LOW, LEARNING, PENDING); we only count
those labels. Spend and conversions belong to whole ads: an asset's "spend" is the spend of the ads that
carry it, never a per-asset figure, which Google doesn't export.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

LABELS = ("BEST", "GOOD", "LOW", "LEARNING", "PENDING")
STRONG = ("BEST", "GOOD")
_DKI = re.compile(r"\{\s*keyword\s*:([^}]*)\}", re.I)


@dataclass(frozen=True)
class Asset:
    text: str
    label: str
    pinned: str | None


def parse_assets(raw: Any) -> list[Asset]:
    """Headlines or descriptions as exported: a JSON array of {text, assetPerformanceLabel, pinnedField}."""
    if raw is None or raw == "":
        return []
    try:
        items = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return []
    out = []
    for i in items if isinstance(items, list) else []:
        if not isinstance(i, dict) or not str(i.get("text") or "").strip():
            continue
        label = str(i.get("assetPerformanceLabel") or "").upper()
        out.append(
            Asset(
                text=str(i["text"]).strip(),
                label=label if label in LABELS else "UNRATED",
                pinned=str(i["pinnedField"]) if i.get("pinnedField") else None,
            )
        )
    return out


def domain(url: str | None) -> str | None:
    if not url:
        return None
    host = urlsplit(url).hostname or ""
    return host.removeprefix("www.") or None


def _f(v: Any) -> float:
    return float(v or 0)


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def ads(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        cost, clicks, impressions = _f(r.get("cost")), _f(r.get("clicks")), _f(r.get("impressions"))
        conv, value = _f(r.get("conversions")), _f(r.get("conversions_value"))
        heads, descs = parse_assets(r.get("headlines")), parse_assets(r.get("descriptions"))
        out.append(
            {
                "ad_id": str(r["ad_id"]),
                "ad_group_id": str(r.get("ad_group_id") or ""),
                "ad_group": r.get("ad_group"),
                "campaign": r.get("campaign"),
                "status": r.get("status"),
                "ad_strength": r.get("ad_strength"),
                "approval_status": r.get("approval_status"),
                "final_url": r.get("final_url"),
                "domain": domain(r.get("final_url")),
                "path1": r.get("path1"),
                "path2": r.get("path2"),
                "headlines": [a.__dict__ for a in heads],
                "descriptions": [a.__dict__ for a in descs],
                "cost": cost,
                "clicks": int(clicks),
                "impressions": int(impressions),
                "ctr": _ratio(clicks, impressions),
                "conversions": conv,
                "conversions_value": value,
                "cpa": _ratio(cost, conv),
                "roas": _ratio(value, cost),
                "prev_cost": _f(r.get("prev_cost")),
            }
        )
    return out


@dataclass
class AssetStat:
    text: str
    kind: str
    ads: int = 0
    enabled_ads: int = 0
    labels: dict[str, int] = field(default_factory=lambda: {k: 0 for k in (*LABELS, "UNRATED")})
    cost: float = 0.0
    impressions: int = 0
    clicks: int = 0
    conversions: float = 0.0

    @property
    def verdict(self) -> str:
        """BEST/GOOD/LOW from Google's labels across the ads that carry it; LEARNING when none is rated."""
        best, good, low = self.labels["BEST"], self.labels["GOOD"], self.labels["LOW"]
        if best + good + low == 0:
            return "UNRATED" if self.labels["LEARNING"] + self.labels["PENDING"] == 0 else "LEARNING"
        if low > best + good:
            return "LOW"
        return "BEST" if best >= good else "GOOD"


def asset_stats(ad_list: list[dict[str, Any]], kind: str) -> list[AssetStat]:
    """One row per distinct headline (or description) text, case-insensitive, over all ads."""
    stats: dict[str, AssetStat] = {}
    for ad in ad_list:
        seen: set[str] = set()
        for a in ad["headlines" if kind == "headline" else "descriptions"]:
            key = " ".join(a["text"].lower().split())
            s = stats.setdefault(key, AssetStat(text=a["text"], kind=kind))
            s.labels[a["label"]] = s.labels.get(a["label"], 0) + 1
            if key in seen:
                continue
            seen.add(key)
            s.ads += 1
            s.enabled_ads += ad.get("status") == "ENABLED"
            s.cost += ad["cost"]
            s.impressions += ad["impressions"]
            s.clicks += ad["clicks"]
            s.conversions += ad["conversions"]
    order = {"BEST": 0, "GOOD": 1, "LEARNING": 2, "UNRATED": 3, "LOW": 4}
    return sorted(stats.values(), key=lambda s: (order[s.verdict], -s.cost, -s.ads, s.text.lower()))


def display_text(text: str) -> str:
    """What Google shows (and counts) for a keyword-insertion asset: its default text."""
    return _DKI.sub(lambda m: m.group(1), text)


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}", text.lower()))


def examples(
    ad_list: list[dict[str, Any]], keyword: str, final_url: str | None, limit: int = 20
) -> dict[str, list[str]]:
    """Strong and weak assets for the model to learn from, preferring ads about this keyword or URL."""
    words = _tokens(keyword) - {"esim", "sim", "card", "data", "plan", "travel", "buy", "best"}
    path = urlsplit(final_url).path.rstrip("/") if final_url else ""

    def relevant(ad: dict[str, Any]) -> bool:
        if path and ad.get("final_url") and urlsplit(ad["final_url"]).path.rstrip("/") == path:
            return True
        hay = f"{ad.get('campaign') or ''} {ad.get('ad_group') or ''} {ad.get('final_url') or ''}".lower()
        return bool(words) and any(w in hay for w in words)

    near = [a for a in ad_list if relevant(a)]
    out: dict[str, list[str]] = {}
    for kind in ("headline", "description"):
        for pool in (near, ad_list):
            stats = asset_stats(pool, kind)
            strong = [s.text for s in stats if s.verdict in STRONG]
            if len(strong) >= 5 or pool is ad_list:
                break
        out[f"strong_{kind}s"] = strong[:limit]
        out[f"weak_{kind}s"] = [s.text for s in stats if s.verdict == "LOW"][: limit // 2]
    return out
