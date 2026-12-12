"""Runs one competitor check for one brand in one market through DataForSEO Labs (Google, live). Each
market has its own competitors, topic words and search language (CompetitorMarket).

Steps: the search footprint of the brand and each competitor; suggested competitors (domains sharing
the most keywords with the brand); per competitor, the keywords it ranks for on page one where the brand
doesn't rank (the gap) and those where both rank and the competitor is higher. Keyword lists are limited
to the brand's topic words (eSIM, roaming...) and drop branded keywords. Before every call the run checks
that this month's recorded spend plus the call's estimate fits `monthly_budget_usd`, otherwise it stops
and says so. A failed step is noted and the run carries on; a rejected login stops it.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.competitors import analysis as ca
from mos.connectors.dataforseo.client import DataForSEOAuthError, DataForSEOError
from mos.models import (
    Brand,
    CompetitorKeyword,
    CompetitorMarket,
    CompetitorRun,
    CompetitorSettings,
    CompetitorSnapshot,
    CompetitorSuggestion,
)

log = logging.getLogger(__name__)
RUN_TIMEOUT = timedelta(hours=1)


class LabsClient(Protocol):
    async def labs(self, endpoint: str, task: dict[str, Any]) -> dict[str, Any]: ...

    @property
    def usage(self) -> Any: ...


class Stop(Exception):
    pass


def default_settings(brand: Brand) -> CompetitorSettings:
    market = ca.DEFAULT_LOCATION.get(brand.slug, "United States")
    return CompetitorSettings(
        brand_id=brand.id,
        competitors=[dict(c) for c in ca.DEFAULT_COMPETITORS.get(brand.slug, [])],
        location_name=market,
        markets=[market],
        language_code="en",
        topic_words=list(ca.DEFAULT_TOPIC_WORDS),
        monthly_budget_usd=Decimal(10),
        weekly=True,
    )


async def settings_for(db: AsyncSession, brand: Brand) -> CompetitorSettings:
    s = await db.scalar(select(CompetitorSettings).where(CompetitorSettings.brand_id == brand.id))
    return s or default_settings(brand)


async def market_settings(db: AsyncSession, brand: Brand, key: str) -> CompetitorMarket:
    """The competitors and topic words of one market in one language (key: analysis.target_key). An
    entry not saved yet starts with the brand's default competitors and topic words (not stored)."""
    market, language = ca.parse_target(key)
    m = await db.scalar(
        select(CompetitorMarket).where(
            CompetitorMarket.brand_id == brand.id,
            CompetitorMarket.market == market,
            CompetitorMarket.language_code == language,
        )
    )
    if m is not None:
        return m
    return CompetitorMarket(
        brand_id=brand.id,
        market=market,
        language_code=language,
        competitors=[dict(c) for c in ca.DEFAULT_COMPETITORS.get(brand.slug, [])],
        topic_words=list(ca.DEFAULT_TOPIC_WORDS),
    )


def markets_of(cfg: CompetitorSettings) -> list[str]:
    """The markets a brand checks (settings saved before markets existed hold only `location_name`)."""
    return list(cfg.markets or []) or [cfg.location_name]


async def month_spend(db: AsyncSession, brand_id: uuid.UUID, now: datetime) -> Decimal:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = await db.scalar(
        select(func.coalesce(func.sum(CompetitorRun.cost_usd), 0)).where(
            CompetitorRun.brand_id == brand_id, CompetitorRun.started_at >= start
        )
    )
    return Decimal(str(total or 0))


def running(run: CompetitorRun | None, now: datetime) -> bool:
    return run is not None and run.status == "running" and now - run.started_at < RUN_TIMEOUT


def runs_of(key: str) -> Any:
    """SQL condition: runs of one tracked entry (market + language)."""
    market, language = ca.parse_target(key)
    return (CompetitorRun.location_name == market) & (CompetitorRun.language_code == language)


async def latest_run(db: AsyncSession, brand_id: uuid.UUID, key: str) -> CompetitorRun | None:
    return await db.scalar(
        select(CompetitorRun)
        .where(CompetitorRun.brand_id == brand_id, runs_of(key))
        .order_by(CompetitorRun.started_at.desc())
        .limit(1)
    )


async def start_run(
    db: AsyncSession, brand: Brand, key: str, trigger: str, user: uuid.UUID | None, now: datetime
) -> CompetitorRun | None:
    """A new run for one market and language, or None when one is already running for that entry."""
    if running(await latest_run(db, brand.id, key), now):
        return None
    market, language = ca.parse_target(key)
    run = CompetitorRun(
        brand_id=brand.id,
        location_name=market,
        language_code=language,
        trigger=trigger,
        status="running",
        started_at=now,
        started_by=user,
    )
    db.add(run)
    await db.flush()
    return run


class _Runner:
    def __init__(self, db: AsyncSession, client: LabsClient, run: CompetitorRun, budget: Decimal) -> None:
        self.db, self.client, self.run, self.budget = db, client, run, budget

    async def call(self, endpoint: str, task: dict[str, Any], rows: int) -> dict[str, Any] | None:
        """One API call with the budget check. None when it failed (noted, run continues)."""
        now = datetime.now(UTC)
        if await month_spend(self.db, self.run.brand_id, now) + ca.estimate(rows) > self.budget:
            raise Stop(f"Stopped at this month's budget of US${self.budget}.")
        before = Decimal(str(self.client.usage.cost_usd))
        try:
            return await self.client.labs(endpoint, task)
        except DataForSEOAuthError as e:
            raise Stop("DataForSEO rejected the login or password.") from e
        except DataForSEOError as e:
            log.warning("competitors %s failed: %s", endpoint, e)
            self.run.errors += 1
            return None
        finally:
            self.run.cost_usd += Decimal(str(self.client.usage.cost_usd)) - before
            self.run.done += 1
            await self.db.commit()


async def run_competitors(db: AsyncSession, client: LabsClient, run_id: uuid.UUID) -> dict[str, Any]:
    run = await db.get(CompetitorRun, run_id)
    if run is None or run.status != "running":
        return {"skipped": "no running run"}
    brand = await db.get(Brand, run.brand_id)
    if brand is None:
        return {"skipped": "brand not found"}
    cfg = await settings_for(db, brand)
    own = ca.clean_domain(brand.primary_domain)
    if not run.location_name:
        run.location_name, run.language_code = ca.parse_target(markets_of(cfg)[0])
    if run.language_code not in ca.languages(run.location_name):
        run.language_code = ca.languages(run.location_name)[0]
    mk = await market_settings(db, brand, ca.target_key(run.location_name, run.language_code))
    comps = ca.clean_competitors(list(mk.competitors or []), own)
    where = {"location_name": run.location_name, "language_code": run.language_code}
    run.planned = 1 + len(comps) + 1 + 2 * len(comps)
    await db.commit()
    r = _Runner(db, client, run, Decimal(str(cfg.monthly_budget_usd)))
    now = datetime.now(UTC)
    brands = [(brand.name, own)] + [(c["name"], c["domain"]) for c in comps]
    topic = ca.topic_regex(list(mk.topic_words or []))
    no_brands = ca.brand_regex(brands)
    stopped: str | None = None
    try:
        # 1. Footprints: the brand first.
        targets = [(brand.name, own, True)] + [(c["name"], c["domain"], False) for c in comps]
        for name, domain, is_brand in targets:
            res = await r.call("domain_rank_overview", {"target": domain, **where}, 1)
            db.add(
                CompetitorSnapshot(
                    run_id=run.id,
                    brand_id=brand.id,
                    name=name,
                    domain=domain,
                    is_brand=is_brand,
                    checked_at=now,
                    **(ca.footprint(res) if res is not None else {}),
                    error=None if res is not None else "This domain's search data could not be fetched.",
                )
            )
        # 2. Suggested competitors.
        res = await r.call(
            "competitors_domain",
            {"target": own, **where, "limit": ca.SUGGEST_LIMIT, "exclude_top_domains": True},
            ca.SUGGEST_LIMIT,
        )
        db.add_all(
            CompetitorSuggestion(run_id=run.id, brand_id=brand.id, **s)
            for s in ca.suggestions(res or {}, own, [c["domain"] for c in comps])
        )
        await db.commit()
        # 3. Keyword gap and outranked keywords, per competitor.
        for kind, intersections in (("gap", False), ("behind", True)):
            per: list[tuple[str, list[dict[str, Any]]]] = []
            for c in comps:
                top = ca.TOP_POSITION if kind == "gap" else 100
                rank_filter: list[Any] = ["first_domain_serp_element.rank_group", "<=", top]
                filters: list[Any] = [rank_filter, "and", ["keyword_data.keyword", "not_regex", no_brands]]
                if topic:
                    filters += ["and", ["keyword_data.keyword", "regex", topic]]
                res = await r.call(
                    "domain_intersection",
                    {
                        "target1": c["domain"],
                        "target2": own,
                        **where,
                        "intersections": intersections,
                        "filters": filters,
                        "order_by": ["keyword_data.keyword_info.search_volume,desc"],
                        "limit": ca.KEYWORDS_LIMIT,
                    },
                    ca.KEYWORDS_LIMIT,
                )
                per.append((c["name"], (res or {}).get("items") or []))
            merged = ca.merge_keywords(per, kind, brands)
            db.add_all(
                CompetitorKeyword(
                    run_id=run.id,
                    brand_id=brand.id,
                    kind=kind,
                    keyword=k.keyword,
                    search_volume=k.search_volume,
                    cpc=k.cpc,
                    difficulty=k.difficulty,
                    intent=k.intent,
                    our_position=k.our_position,
                    our_url=k.our_url,
                    competitors=k.competitors,
                    competitor_count=k.competitor_count,
                    best_position=(k.best or {}).get("position"),
                )
                for k in merged.values()
            )
            await db.commit()
    except Stop as e:
        stopped = str(e)
    run.status = "stopped" if stopped else "done"
    run.message = stopped
    run.finished_at = datetime.now(UTC)
    audit.record(
        db,
        actor_type="system",
        actor_id="competitors",
        action="competitors.run",
        object_type="competitor_run",
        object_id=str(run.id),
        brand_id=brand.id,
        after={"status": run.status, "done": run.done, "errors": run.errors, "cost_usd": str(run.cost_usd)},
    )
    await db.commit()
    return {"status": run.status, "done": run.done, "errors": run.errors, "cost_usd": str(run.cost_usd)}
