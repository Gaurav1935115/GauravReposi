"""Runs one backlink check for one brand through DataForSEO's Backlinks API (live).

Steps: a summary for the brand and each competitor; the brand's live referring domains (top 1,000 by
rank) and recently lost ones; its anchors; for each competitor, the sites linking to it but not to the
brand; then the own rank and spam score of the gap sites. Before every call the run checks that this
month's recorded spend plus the call's estimate fits `monthly_budget_usd`, otherwise it stops and says
so. Costs recorded are DataForSEO's own per call. A failed step is noted and the run carries on; a
rejected login or a missing Backlinks API activation stops it.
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
from mos.backlinks import analysis as bl
from mos.connectors.dataforseo.client import DataForSEOAuthError, DataForSEOError
from mos.models import (
    BacklinkAnchor,
    BacklinkDomain,
    BacklinkGap,
    BacklinkProfile,
    BacklinkRun,
    BacklinkSettings,
    Brand,
)

log = logging.getLogger(__name__)
RUN_TIMEOUT = timedelta(hours=1)


class BacklinksClient(Protocol):
    async def backlinks(self, endpoint: str, task: dict[str, Any]) -> dict[str, Any]: ...

    @property
    def usage(self) -> Any: ...


class Stop(Exception):
    pass


def default_settings(brand: Brand) -> BacklinkSettings:
    return BacklinkSettings(
        brand_id=brand.id,
        competitors=[dict(c) for c in bl.DEFAULT_COMPETITORS.get(brand.slug, [])],
        monthly_budget_usd=Decimal(10),
        weekly=True,
    )


async def settings_for(db: AsyncSession, brand: Brand) -> BacklinkSettings:
    s = await db.scalar(select(BacklinkSettings).where(BacklinkSettings.brand_id == brand.id))
    return s or default_settings(brand)


async def month_spend(db: AsyncSession, brand_id: uuid.UUID, now: datetime) -> Decimal:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = await db.scalar(
        select(func.coalesce(func.sum(BacklinkRun.cost_usd), 0)).where(
            BacklinkRun.brand_id == brand_id, BacklinkRun.started_at >= start
        )
    )
    return Decimal(str(total or 0))


def running(run: BacklinkRun | None, now: datetime) -> bool:
    return run is not None and run.status == "running" and now - run.started_at < RUN_TIMEOUT


async def latest_run(db: AsyncSession, brand_id: uuid.UUID) -> BacklinkRun | None:
    return await db.scalar(
        select(BacklinkRun)
        .where(BacklinkRun.brand_id == brand_id)
        .order_by(BacklinkRun.started_at.desc())
        .limit(1)
    )


async def latest_done_run(db: AsyncSession, brand_id: uuid.UUID) -> BacklinkRun | None:
    return await db.scalar(
        select(BacklinkRun)
        .where(BacklinkRun.brand_id == brand_id, BacklinkRun.status.in_(["done", "stopped"]))
        .order_by(BacklinkRun.started_at.desc())
        .limit(1)
    )


async def start_run(
    db: AsyncSession, brand: Brand, trigger: str, user: uuid.UUID | None, now: datetime
) -> BacklinkRun | None:
    """A new run, or None when one is already running for the brand."""
    if running(await latest_run(db, brand.id), now):
        return None
    run = BacklinkRun(brand_id=brand.id, trigger=trigger, status="running", started_at=now, started_by=user)
    db.add(run)
    await db.flush()
    return run


class _Runner:
    def __init__(self, db: AsyncSession, client: BacklinksClient, run: BacklinkRun, budget: Decimal) -> None:
        self.db, self.client, self.run, self.budget = db, client, run, budget

    async def call(self, endpoint: str, task: dict[str, Any], rows: int) -> dict[str, Any] | None:
        """One API call with the budget check. None when it failed (noted, run continues)."""
        now = datetime.now(UTC)
        if await month_spend(self.db, self.run.brand_id, now) + bl.estimate(rows) > self.budget:
            raise Stop(f"Stopped at this month's budget of US${self.budget}.")
        before = Decimal(str(self.client.usage.cost_usd))
        try:
            return await self.client.backlinks(endpoint, task)
        except DataForSEOAuthError as e:
            raise Stop("DataForSEO rejected the login or password.") from e
        except DataForSEOError as e:
            if "isn't active" in str(e):
                raise Stop(str(e) + ".") from e
            log.warning("backlinks %s failed: %s", endpoint, e)
            self.run.errors += 1
            return None
        finally:
            self.run.cost_usd += Decimal(str(self.client.usage.cost_usd)) - before
            self.run.done += 1
            await self.db.commit()


async def run_backlinks(db: AsyncSession, client: BacklinksClient, run_id: uuid.UUID) -> dict[str, Any]:
    run = await db.get(BacklinkRun, run_id)
    if run is None or run.status != "running":
        return {"skipped": "no running run"}
    brand = await db.get(Brand, run.brand_id)
    if brand is None:
        return {"skipped": "brand not found"}
    cfg = await settings_for(db, brand)
    own = bl.clean_domain(brand.primary_domain)
    comps = [
        {"name": str(c["name"]), "domain": bl.clean_domain(str(c["domain"]))}
        for c in (cfg.competitors or [])
        if c.get("domain")
    ][: bl.MAX_COMPETITORS]
    run.planned = 1 + len(comps) + 3 + len(comps) + 2
    await db.commit()
    r = _Runner(db, client, run, Decimal(str(cfg.monthly_budget_usd)))
    now = datetime.now(UTC)
    stopped: str | None = None
    try:
        # 1. Profiles: the brand first, so a missing activation stops before anything else is spent.
        for name, target, is_brand in [(brand.name, own, True)] + [
            (c["name"], c["domain"], False) for c in comps
        ]:
            res = await r.call("summary", {"target": target, "include_subdomains": True}, 1)
            db.add(
                BacklinkProfile(
                    run_id=run.id,
                    brand_id=brand.id,
                    target=target,
                    name=name,
                    is_brand=is_brand,
                    checked_at=now,
                    **(bl.profile(res) if res else {}),
                    error=None if res else "This domain's summary could not be fetched.",
                )
            )
        # 2. The brand's linking sites: live (strongest first) and recently lost.
        domains: list[dict[str, Any]] = []
        steps: list[tuple[str, int, dict[str, Any]]] = [
            ("live", bl.REF_DOMAINS_LIMIT, {"order_by": ["rank,desc"]}),
            ("lost", bl.LOST_LIMIT, {"order_by": ["lost_date,desc"], "backlinks_status_type": "lost"}),
        ]
        for status, limit, extra in steps:
            res = await r.call("referring_domains", {"target": own, "limit": limit, **extra}, limit)
            for item in (res or {}).get("items") or []:
                d = bl.ref_domain(item, status)
                if d["domain"]:
                    domains.append(d)
        db.add_all(BacklinkDomain(run_id=run.id, brand_id=brand.id, **d) for d in domains)
        # 3. Anchors.
        res = await r.call(
            "anchors",
            {"target": own, "limit": bl.ANCHORS_LIMIT, "order_by": ["referring_domains,desc"]},
            bl.ANCHORS_LIMIT,
        )
        db.add_all(
            BacklinkAnchor(run_id=run.id, brand_id=brand.id, **bl.anchor(i))
            for i in (res or {}).get("items") or []
        )
        await db.commit()
        # 4. Link gap: per competitor, sites linking to it but not to the brand.
        per: list[tuple[str, list[dict[str, Any]]]] = []
        for c in comps:
            res = await r.call(
                "domain_intersection",
                {
                    "targets": {"1": c["domain"]},
                    "exclude_targets": [own],
                    "limit": bl.GAP_LIMIT_PER_COMPETITOR,
                    "order_by": ["1.rank,desc"],
                },
                bl.GAP_LIMIT_PER_COMPETITOR,
            )
            per.append((c["name"], (res or {}).get("items") or []))
        gaps = bl.merge_gaps(per, own, [c["domain"] for c in comps])
        # 5. Own rank and spam score of the gap sites (the ones most competitors share first).
        top = sorted(gaps.values(), key=lambda g: (-g.competitor_count, -g.backlinks, g.domain))[
            : bl.SCORE_LIMIT
        ]
        targets = [g.domain for g in top]
        if targets:
            ranks = await r.call("bulk_ranks", {"targets": targets}, len(targets))
            spam = await r.call("bulk_spam_score", {"targets": targets}, len(targets))
            bl.apply_scores(
                gaps,
                bl.by_target(ranks or {}, "rank"),
                bl.by_target(spam or {}, "spam_score"),
            )
        db.add_all(
            BacklinkGap(
                run_id=run.id,
                brand_id=brand.id,
                domain=g.domain,
                competitors=g.competitors,
                competitor_count=g.competitor_count,
                domain_rank=g.domain_rank,
                spam_score=g.spam_score,
                backlinks=g.backlinks,
                nofollow=g.nofollow,
                sponsored=g.sponsored,
                first_seen=g.first_seen,
            )
            for g in gaps.values()
        )
    except Stop as e:
        stopped = str(e)
    run.status = "stopped" if stopped else "done"
    run.message = stopped
    run.finished_at = datetime.now(UTC)
    audit.record(
        db,
        actor_type="system",
        actor_id="backlinks",
        action="backlinks.run",
        object_type="backlink_run",
        object_id=str(run.id),
        brand_id=brand.id,
        after={"status": run.status, "done": run.done, "errors": run.errors, "cost_usd": str(run.cost_usd)},
    )
    await db.commit()
    return {"status": run.status, "done": run.done, "errors": run.errors, "cost_usd": str(run.cost_usd)}
