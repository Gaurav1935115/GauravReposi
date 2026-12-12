"""Runs one AI answers check for one brand: every active prompt on every enabled assistant.

Spend is capped per brand per month: before each answer the run checks that this month's recorded
cost plus the answer's estimate fits `monthly_budget_usd`, otherwise it stops and says so. Costs are
DataForSEO's own `cost` per task, never estimated after the fact. One failed answer is recorded and
the run carries on.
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
from mos.ai_visibility.analysis import (
    DEFAULT_COMPETITORS,
    DEFAULT_ENGINES,
    ENGINES,
    answer_text,
    citations,
    read,
)
from mos.connectors.dataforseo.client import DataForSEOAuthError, DataForSEOError
from mos.models import AiAnswer, AiAnswerRun, AiPrompt, AiVisibilitySettings, Brand

log = logging.getLogger(__name__)
RUN_TIMEOUT = timedelta(hours=1)
MAX_PROMPTS = 100


class LlmClient(Protocol):
    async def llm_response(
        self, *, platform: str, model: str, prompt: str, country: str | None, max_output_tokens: int = 2048
    ) -> dict[str, Any]: ...

    @property
    def usage(self) -> Any: ...


def default_settings(brand: Brand) -> AiVisibilitySettings:
    return AiVisibilitySettings(
        brand_id=brand.id,
        engines=list(DEFAULT_ENGINES),
        models={},
        country="IN" if brand.base_currency == "INR" else "US",
        brand_terms=[],
        competitors=[dict(c) for c in DEFAULT_COMPETITORS.get(brand.slug, [])],
        monthly_budget_usd=Decimal(20),
        weekly=True,
    )


async def settings_for(db: AsyncSession, brand: Brand) -> AiVisibilitySettings:
    s = await db.scalar(select(AiVisibilitySettings).where(AiVisibilitySettings.brand_id == brand.id))
    return s or default_settings(brand)


async def month_spend(db: AsyncSession, brand_id: uuid.UUID, now: datetime) -> Decimal:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = await db.scalar(
        select(func.coalesce(func.sum(AiAnswer.cost_usd), 0)).where(
            AiAnswer.brand_id == brand_id, AiAnswer.checked_at >= start
        )
    )
    return Decimal(str(total or 0))


def running(run: AiAnswerRun | None, now: datetime) -> bool:
    return run is not None and run.status == "running" and now - run.started_at < RUN_TIMEOUT


async def latest_run(db: AsyncSession, brand_id: uuid.UUID) -> AiAnswerRun | None:
    return await db.scalar(
        select(AiAnswerRun)
        .where(AiAnswerRun.brand_id == brand_id)
        .order_by(AiAnswerRun.started_at.desc())
        .limit(1)
    )


async def run_answers(db: AsyncSession, client: LlmClient, run_id: uuid.UUID) -> dict[str, Any]:
    run = await db.get(AiAnswerRun, run_id)
    if run is None or run.status != "running":
        return {"skipped": "no running run"}
    brand = await db.get(Brand, run.brand_id)
    if brand is None:
        return {"skipped": "brand not found"}
    cfg = await settings_for(db, brand)
    prompts = list(
        (
            await db.scalars(
                select(AiPrompt)
                .where(AiPrompt.brand_id == brand.id, AiPrompt.active)
                .order_by(AiPrompt.created_at)
                .limit(MAX_PROMPTS)
            )
        ).all()
    )
    engines = [e for e in cfg.engines if e in ENGINES]
    run.planned = len(prompts) * len(engines)
    await db.commit()
    budget = Decimal(str(cfg.monthly_budget_usd))
    stopped: str | None = None
    for p in prompts:
        for eng in engines:
            now = datetime.now(UTC)
            spec = ENGINES[eng]
            if await month_spend(db, brand.id, now) + Decimal(spec["estimate"]) > budget:
                stopped = f"Stopped at this month's budget of US${budget}."
                break
            model = str((cfg.models or {}).get(eng) or spec["model"])
            before = Decimal(str(client.usage.cost_usd))
            row = AiAnswer(
                run_id=run.id,
                brand_id=brand.id,
                prompt_id=p.id,
                prompt_text=p.text,
                engine=eng,
                model=model,
                country=cfg.country,
                checked_at=now,
            )
            try:
                result = await client.llm_response(
                    platform=spec["platform"], model=model, prompt=p.text, country=cfg.country
                )
                text = answer_text(result)
                cites = citations(result)
                r = read(
                    text,
                    cites,
                    brand_name=brand.name,
                    brand_terms=list(cfg.brand_terms or []),
                    brand_domain=brand.primary_domain,
                    competitors=list(cfg.competitors or []),
                )
                row.model = str(result.get("model_name") or model)
                row.answer_text = text
                row.citations = cites
                row.mentioned, row.position, row.cited = r.mentioned, r.position, r.cited
                row.brands_in_order, row.competitors_cited = r.brands_in_order, r.competitors_cited
            except DataForSEOAuthError:
                row.error = "DataForSEO rejected the login or password."
                stopped = row.error
            except DataForSEOError as e:
                row.error = str(e)[:300]
                run.errors += 1
            row.cost_usd = Decimal(str(client.usage.cost_usd)) - before
            db.add(row)
            run.done += 1
            run.cost_usd += row.cost_usd
            await db.commit()
            if stopped:
                break
        if stopped:
            break
    run.status = "stopped" if stopped else "done"
    run.message = stopped
    run.finished_at = datetime.now(UTC)
    audit.record(
        db,
        actor_type="system",
        actor_id="ai_visibility",
        action="ai_visibility.run",
        object_type="ai_answer_run",
        object_id=str(run.id),
        brand_id=brand.id,
        after={"status": run.status, "done": run.done, "errors": run.errors, "cost_usd": str(run.cost_usd)},
    )
    await db.commit()
    return {"status": run.status, "done": run.done, "errors": run.errors, "cost_usd": str(run.cost_usd)}


class NoCredentials(Exception):
    pass


async def dataforseo_client(db: AsyncSession, brand: Brand, secrets: Any = None) -> Any:
    """The DataForSEO account connected for this brand, or else for another brand of the same
    organisation (one account usually serves every brand). Credentials come from Secret Manager."""
    from mos.connectors.dataforseo.client import DataForSEOClient
    from mos.models import IntegrationConnection
    from mos.secrets import get_secret_store

    conns = list(
        (
            await db.scalars(
                select(IntegrationConnection)
                .join(Brand, Brand.id == IntegrationConnection.brand_id)
                .where(IntegrationConnection.integration_key == "dataforseo", Brand.org_id == brand.org_id)
            )
        ).all()
    )
    conns.sort(key=lambda c: (c.brand_id != brand.id, c.status != "connected"))
    if not conns:
        raise NoCredentials("Connect DataForSEO on the Integrations page first.")
    conn = conns[0]
    store = secrets or get_secret_store()
    return DataForSEOClient(store.get(str((conn.config or {})["login_ref"])), store.get(conn.secret_ref))


async def start_run(
    db: AsyncSession, brand: Brand, trigger: str, user: uuid.UUID | None, now: datetime
) -> AiAnswerRun | None:
    """A new run, or None when one is already running for the brand."""
    if running(await latest_run(db, brand.id), now):
        return None
    run = AiAnswerRun(brand_id=brand.id, trigger=trigger, status="running", started_at=now, started_by=user)
    db.add(run)
    await db.flush()
    return run
