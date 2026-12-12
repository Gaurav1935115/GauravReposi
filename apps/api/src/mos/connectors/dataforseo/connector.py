"""DataForSEO connector: daily Google organic rank for a brand's tracked keywords.

One stream, `serp_rank_daily`, lands in `raw_dataforseo`: per day x keyword x country x device, the
brand domain's best organic position within the first `depth` results (null = not found there), its URL
and the top ten organic domains for competitor tracking. Rankings can't be fetched for the past, so
there is no history: the first sync records today, and each later sync adds one day.

Spend is capped. Before each call the connector checks that this month's recorded DataForSEO cost plus
the call's estimate stays within `monthly_budget_usd`; otherwise it stops, keeps what it fetched and
says so in the cursor. Charges are taken from DataForSEO's own `cost` field, never estimated after the fact.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from mos.connectors.base import BaseConnector, Batch, ConnectionStatus, QuotaState, ValidationResult
from mos.connectors.dataforseo.client import DataForSEOAuthError, DataForSEOClient, DataForSEOError

# Google Ads location codes DataForSEO uses, for the markets the brands sell in.
LOCATIONS: dict[str, int] = {
    "US": 2840,
    "GB": 2826,
    "IN": 2356,
    "AU": 2036,
    "CA": 2124,
    "DE": 2276,
    "FR": 2250,
    "IT": 2380,
    "ES": 2724,
    "NL": 2528,
    "AE": 2784,
    "SG": 2702,
    "JP": 2392,
    "TH": 2764,
    "NZ": 2554,
    "IE": 2372,
}
# Main search language per country, used when a keyword doesn't name one.
LANGUAGES: dict[str, str] = {
    "DE": "de",
    "FR": "fr",
    "IT": "it",
    "ES": "es",
    "NL": "nl",
    "JP": "ja",
    "TH": "th",
    "AE": "ar",
}
DEVICES = ("desktop", "mobile")
DEFAULT_DEPTH = 20
MAX_KEYWORDS = 200
DEFAULT_BUDGET_USD = Decimal("50")
# Live-mode price per SERP page of 10 results, used only to decide whether the next call fits the budget.
ESTIMATE_PER_PAGE_USD = Decimal("0.002")


CONCURRENCY = 8  # goto resolution makes each live call slow (often 1-2 minutes), so run several at once


def unresolved(item: dict[str, Any]) -> bool:
    """A Google /goto redirect DataForSEO couldn't resolve: its real destination is unknown."""
    d = (item.get("domain") or "").lower().removeprefix("www.")
    return d == "google.com" and "/goto" in (item.get("url") or "")


def match(domain: str | None, target: str) -> bool:
    d = (domain or "").lower().removeprefix("www.")
    return d == target or d.endswith("." + target)


def rank_row(
    target: str, kw: dict[str, Any], depth: int, day: date, result: dict[str, Any]
) -> dict[str, Any]:
    organic = [i for i in result.get("items") or [] if i.get("type") == "organic"]
    mine = next((i for i in organic if match(i.get("domain"), target)), None)
    return {
        "id": f"{day.isoformat()}:{kw['country']}:{kw['device']}:{kw['keyword']}",
        "updated_at": datetime(day.year, day.month, day.day, tzinfo=UTC).isoformat(),
        "date": day.isoformat(),
        "target_domain": target,
        "keyword": kw["keyword"],
        "country": kw["country"],
        "location_code": LOCATIONS[kw["country"]],
        "language_code": kw["language"],
        "device": kw["device"],
        "depth": depth,
        "rank_group": mine.get("rank_group") if mine else None,
        "rank_absolute": mine.get("rank_absolute") if mine else None,
        "url": mine.get("url") if mine else None,
        "se_results_count": result.get("se_results_count"),
        "unresolved_results": sum(1 for i in organic if unresolved(i)),
        "top_domains": [i.get("domain") for i in organic[:10]],
        "checked_at": result.get("datetime"),
    }


def normalise_keywords(raw: Any) -> list[dict[str, Any]]:
    """Validate the configured keyword list; raises ValueError with a readable reason."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("at least one keyword is required")
    if len(raw) > MAX_KEYWORDS:
        raise ValueError(f"at most {MAX_KEYWORDS} keywords")
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for k in raw:
        keyword = " ".join(str(k.get("keyword", "")).lower().split())
        country = str(k.get("country", "")).upper()
        device = str(k.get("device", "desktop")).lower()
        language = str(k.get("language") or LANGUAGES.get(country, "en")).lower()
        if not 2 <= len(keyword) <= 200:
            raise ValueError(f"keyword {keyword!r} must be 2-200 characters")
        if country not in LOCATIONS:
            raise ValueError(f"country {country!r} is not supported ({', '.join(sorted(LOCATIONS))})")
        if device not in DEVICES:
            raise ValueError(f"device {device!r} must be desktop or mobile")
        if not (len(language) == 2 and language.isalpha()):
            raise ValueError(f"language {language!r} must be a two-letter code")
        if (key := (keyword, country, device)) not in seen:
            seen.add(key)
            out.append({"keyword": keyword, "country": country, "device": device, "language": language})
    return out


def validate_row(row: dict[str, Any]) -> str | None:
    try:
        date.fromisoformat(str(row.get("date")))
    except ValueError:
        return "invalid date"
    for k in ("rank_group", "rank_absolute"):
        v = row.get(k)
        if v is not None and (not isinstance(v, int) or v < 1):
            return f"invalid {k}"
    if not row.get("keyword"):
        return "missing keyword"
    if row.get("rank_group") is None and row.get("unresolved_results"):
        # Not finding the domain proves nothing when some results' destinations are unknown.
        return f"ranking unknown: {row['unresolved_results']} results were unresolved Google redirect links"
    return None


class DataForSEOConnector(BaseConnector):
    key = "dataforseo"

    def __init__(
        self,
        client: DataForSEOClient,
        *,
        target_domain: str,
        keywords: list[dict[str, Any]],
        depth: int = DEFAULT_DEPTH,
        monthly_budget_usd: Decimal = DEFAULT_BUDGET_USD,
        month_spent_usd: Decimal = Decimal(0),
        today: date | None = None,
    ) -> None:
        self.client = client
        self.target = target_domain.lower().removeprefix("www.")
        self.keywords = keywords
        self.depth = depth
        self.budget = monthly_budget_usd
        # Set by the sync engine from recorded api_usage before a run.
        self.month_spent_usd = month_spent_usd
        self._today = today

    def today(self) -> date:
        return self._today or datetime.now(UTC).date()

    def call_estimate(self) -> Decimal:
        return ESTIMATE_PER_PAGE_USD * math.ceil(self.depth / 10)

    def spent(self) -> Decimal:
        return self.month_spent_usd + self.client.usage.cost_usd

    async def test_connection(self) -> ConnectionStatus:
        try:
            await self.client.user_data()
        except DataForSEOAuthError:
            return ConnectionStatus.ERROR
        except DataForSEOError:
            return ConnectionStatus.DEGRADED
        return ConnectionStatus.CONNECTED

    async def scopes_granted(self) -> list[str]:
        return ["serp"]

    async def _day(self, day: date, cursor: dict[str, Any]) -> AsyncIterator[Batch]:
        total = len(self.keywords)
        await self.report_progress(0, total)
        results: dict[int, dict[str, Any]] = {}
        sem = asyncio.Semaphore(CONCURRENCY)
        reserved = Decimal(0)  # estimated cost of calls in flight, so parallel calls can't pass the budget
        stopped = False

        async def check(i: int, kw: dict[str, Any]) -> None:
            nonlocal reserved, stopped
            async with sem:
                if stopped or self.spent() + reserved + self.call_estimate() > self.budget:
                    stopped = True
                    return
                reserved += self.call_estimate()
                try:
                    result = await self.client.serp(
                        keyword=kw["keyword"],
                        location_code=LOCATIONS[kw["country"]],
                        language_code=kw["language"],
                        device=kw["device"],
                        depth=self.depth,
                    )
                finally:
                    reserved -= self.call_estimate()
                results[i] = rank_row(self.target, kw, self.depth, day, result)
                await self.report_progress(len(results), total)

        # A task group cancels the remaining checks if one fails (e.g. bad credentials), instead of
        # letting them run on and spend.
        try:
            async with asyncio.TaskGroup() as tg:
                for i, kw in enumerate(self.keywords):
                    tg.create_task(check(i, kw))
        except ExceptionGroup as eg:
            raise eg.exceptions[0] from None  # callers handle the underlying error (auth, API)
        rows = [results[i] for i in sorted(results)]
        new_cursor = {**cursor, "loaded_through": day.isoformat()}
        if stopped:
            new_cursor["budget_stopped"] = {
                "date": day.isoformat(),
                "checked": len(rows),
                "of": len(self.keywords),
            }
        else:
            new_cursor.pop("budget_stopped", None)
        yield self.label(Batch("serp_rank_daily", rows, new_cursor))

    async def backfill(self, start: datetime, end: datetime) -> AsyncIterator[Batch]:
        # Past rankings can't be fetched; an "import history" only records today.
        async for batch in self.incremental_sync(None):
            batch.cursor = {}
            yield batch

    async def incremental_sync(self, cursor: dict[str, Any] | None) -> AsyncIterator[Batch]:
        cursor = dict(cursor or {})
        day = self.today()
        if cursor.get("loaded_through") == day.isoformat():
            return  # one check per keyword per day
        async for batch in self._day(day, cursor):
            yield batch

    def validate(self, batch: Batch) -> ValidationResult:
        valid: list[dict[str, Any]] = []
        rejected: list[tuple[dict[str, Any], str]] = []
        seen: set[str] = set()
        for row in batch.rows:
            reason = validate_row(row)
            if reason is None and row["id"] in seen:
                reason = "duplicate id in batch"
            if reason:
                rejected.append((row, reason))
            else:
                seen.add(row["id"])
                valid.append(row)
        return ValidationResult(valid, rejected)

    async def quota_state(self) -> QuotaState:
        return QuotaState(unit="usd", used=float(self.spent()), limit=float(self.budget))
