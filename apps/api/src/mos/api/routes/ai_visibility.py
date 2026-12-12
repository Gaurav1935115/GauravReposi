"""AI Visibility API.

- AI traffic: GA4 sessions that came from an AI assistant (ChatGPT, Gemini, Perplexity...), with their
  engagement, purchases and landing pages (read-only).
- AI answers: tracked prompts asked weekly (or on demand) to each assistant's API through DataForSEO,
  with a deterministic reading of each answer: brand named, position, site cited, competitors named.
  Spend is capped per brand per month. Nothing is posted anywhere.
"""

from __future__ import annotations

import datetime as dt
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.ai_visibility import analysis as av
from mos.ai_visibility.service import month_spend, running, settings_for, start_run
from mos.api.routes.website import BRAND_CURRENCY, PROPERTY_TZ, DayOut, RowOut, TotalOut
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.metrics import search_console as sc
from mos.metrics import website as web
from mos.metrics.ai_traffic import AI_ENGINES
from mos.metrics.rankings import data_status
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import AiAnswer, AiAnswerRun, AiPrompt, AiVisibilitySettings, Brand

router = APIRouter(prefix="/api/v1/ai-visibility", tags=["ai-visibility"])
AI_BREAKDOWNS = ("engines", "landing_pages", "countries", "devices")
ROWS_SHOWN = 500


class BrandAiTrafficOut(BaseModel):
    brand_id: str
    brand: str
    name: str
    currency: str | None
    start: dt.date | None
    end: dt.date | None
    previous_start: dt.date | None
    previous_end: dt.date | None
    compared: bool
    totals: list[TotalOut]  # AI-referred sessions only
    share_of_sessions: float | None  # AI sessions / all sessions in the period
    prev_share_of_sessions: float | None
    site_conversion_rate: float | None  # all sessions, for comparison
    daily: list[DayOut]
    previous_daily: list[DayOut]
    engines: list[RowOut]
    landing_pages: list[RowOut]
    landing_pages_total: int
    countries: list[RowOut]
    devices: list[RowOut]
    source: str
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]


class AiTrafficOut(BaseModel):
    days: int
    engines_tracked: list[str]
    brands: list[BrandAiTrafficOut]
    note: str


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b else None


@router.get("/traffic", response_model=AiTrafficOut)
async def ai_traffic(
    days: int = Query(28, ge=7, le=180),
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> AiTrafficOut:
    ids = {b for b in principal.brands() if principal.can("dashboard.view", b)}
    if brand_id is not None:
        require_brand_permission(principal, "dashboard.view", brand_id)
        ids = {brand_id}
    if not ids:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing permission dashboard.view")
    brands = (
        await db.scalars(select(Brand).where(Brand.id.in_(ids), Brand.active).order_by(Brand.name))
    ).all()
    now = datetime.now(UTC)
    yesterday = now.astimezone(PROPERTY_TZ).date() - timedelta(days=1)
    out: list[BrandAiTrafficOut] = []
    for b in brands:
        wide_start = yesterday - timedelta(days=2 * days + 7)
        # The window follows the whole site's export (not AI days, which can be legitimately empty).
        site_days = [
            r
            for r in reader.website(b.slug, "daily", wide_start, yesterday, wide_start)
            if r["date"] <= yesterday
        ]
        end = max((r["date"] for r in site_days), default=None)
        start = prev_start = prev_end = None
        totals: list[TotalOut] = []
        days_out: list[DayOut] = []
        prev_days: list[DayOut] = []
        parts: dict[str, list[RowOut]] = {k: [] for k in AI_BREAKDOWNS}
        share = prev_share = site_cr = None
        lp_total, compared = 0, False
        if end is not None:
            start = end - timedelta(days=days - 1)
            prev_end = start - timedelta(days=1)
            prev_start = start - timedelta(days=days)
            compared = web.loaded_days(site_days, prev_start, prev_end) == days
            site = next(iter(reader.website(b.slug, "totals", start, end, prev_start)), None)
            ai = next(iter(reader.website(b.slug, "ai_totals", start, end, prev_start)), None)
            totals = [TotalOut(**vars(t)) for t in web.totals(ai, compared)]
            ai_s = float(ai["sessions"]) if ai else 0.0
            site_s = float(site["sessions"]) if site else None
            share = _ratio(ai_s, site_s)
            if compared and site:
                prev_share = _ratio(float(ai["prev_sessions"]) if ai else 0.0, float(site["prev_sessions"]))
            if site:
                site_cr = _ratio(float(site["transactions"] or 0), site_s)
            ai_days = reader.website(b.slug, "ai_daily", wide_start, yesterday, wide_start)
            loaded = {r["date"] for r in site_days}
            # A loaded site day with no AI sessions is a real zero, not a gap.
            zero = {"sessions": 0, "users": 0, "transactions": 0, "revenue": 0}
            by = {r["date"]: r for r in ai_days}
            filled = [by.get(d) or {"date": d, **zero} for d in sorted(loaded)]
            days_out = [DayOut(**vars(d)) for d in web.daily(filled, start, end)]
            prev_days = [DayOut(**vars(d)) for d in web.daily(filled, prev_start, prev_end)]
            for kind in AI_BREAKDOWNS:
                rows = web.breakdown(
                    reader.website(b.slug, f"ai_{kind}", start, end, prev_start), ai_s, compared
                )
                if kind == "landing_pages":
                    lp_total = len(rows)
                parts[kind] = [RowOut(**vars(r)) for r in rows[:ROWS_SHOWN]]
        fetched = max((r["fetched_at"] for r in site_days if r.get("fetched_at")), default=None)
        out.append(
            BrandAiTrafficOut(
                brand_id=str(b.id),
                brand=b.slug,
                name=b.name,
                currency=BRAND_CURRENCY.get(b.slug),
                start=start,
                end=end,
                previous_start=prev_start,
                previous_end=prev_end,
                compared=compared,
                totals=totals,
                share_of_sessions=share,
                prev_share_of_sessions=prev_share,
                site_conversion_rate=site_cr,
                daily=days_out,
                previous_daily=prev_days,
                landing_pages_total=lp_total,
                source="ga4_bq_export (events_*, daily tables)",
                fetched_at=fetched,
                data_status=data_status(fetched, now),
                **parts,
            )
        )
    return AiTrafficOut(
        days=days,
        engines_tracked=[name for name, _ in AI_ENGINES],
        brands=out,
        note=(
            "Sessions whose GA4 source is an AI assistant (ChatGPT tags its links with chatgpt.com; the "
            "others arrive as referrers). When an assistant opens a link without a source, GA4 counts it as "
            "Direct, so these figures are a floor. Revenue is GA4-reported purchase revenue in the brand's "
            "currency, not Shopify revenue. Shares are of all GA4 sessions in the same period."
        ),
    )


# --- AI answers ----------------------------------------------------------------------------------


def enqueue(task_name: str, *args: Any) -> None:
    """Indirection so tests can capture enqueues without a broker."""
    from mos.worker.celery_app import app

    app.send_task(task_name, args=list(args))


class Competitor(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    terms: list[str] = Field(default_factory=list, max_length=10)
    domain: str = Field(default="", max_length=200)


class SettingsOut(BaseModel):
    engines: list[str]
    models: dict[str, str]
    country: str
    brand_terms: list[str]
    competitors: list[Competitor]
    monthly_budget_usd: Decimal
    weekly: bool


class SettingsIn(BaseModel):
    brand_id: uuid.UUID
    engines: list[Literal["chatgpt", "gemini", "perplexity", "claude"]] = Field(min_length=1)
    models: dict[str, str] = Field(default_factory=dict)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    brand_terms: list[str] = Field(default_factory=list, max_length=20)
    competitors: list[Competitor] = Field(default_factory=list, max_length=30)
    monthly_budget_usd: Decimal = Field(ge=0, le=500)
    weekly: bool = True


class PromptOut(BaseModel):
    id: str
    text: str
    active: bool
    created_at: datetime


class PromptsIn(BaseModel):
    brand_id: uuid.UUID
    texts: list[str] = Field(min_length=1, max_length=100)


class PromptPatch(BaseModel):
    active: bool


class Cell(BaseModel):
    answer_id: str
    checked_at: datetime
    mentioned: bool
    position: int | None
    cited: bool
    brands_in_order: list[str]
    error: str | None


class PromptResult(BaseModel):
    prompt_id: str | None
    text: str
    active: bool
    engines: dict[str, Cell]


class EngineSummaryOut(BaseModel):
    engine: str
    label: str
    answers: int
    mentioned: int
    cited: int
    mention_rate: float | None
    citation_rate: float | None
    avg_position: float | None


class VoiceOut(BaseModel):
    name: str
    is_brand: bool
    answers: int
    first: int
    share: float | None


class RunOut(BaseModel):
    id: str
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    planned: int
    done: int
    errors: int
    cost_usd: Decimal
    message: str | None
    mention_rate: float | None


class CitedDomain(BaseModel):
    domain: str
    answers: int
    is_brand: bool
    competitor: str | None


class AnswersOut(BaseModel):
    brand_id: str
    name: str
    domain: str
    settings: SettingsOut
    engine_labels: dict[str, str]
    prompts: list[PromptOut]
    results: list[PromptResult]
    summary: list[EngineSummaryOut]
    share_of_voice: list[VoiceOut]
    cited_domains: list[CitedDomain]
    runs: list[RunOut]
    running: bool
    month_spend_usd: Decimal
    can_edit: bool
    can_manage: bool
    source: str
    note: str


class AnswerOut(BaseModel):
    id: str
    prompt_text: str
    engine: str
    model: str | None
    country: str | None
    checked_at: datetime
    answer_text: str | None
    citations: list[dict[str, str]]
    mentioned: bool
    position: int | None
    cited: bool
    brands_in_order: list[str]
    competitors_cited: list[str]
    cost_usd: Decimal
    error: str | None


def _settings_out(s: AiVisibilitySettings) -> SettingsOut:
    return SettingsOut(
        engines=list(s.engines or []),
        models={k: str(v) for k, v in (s.models or {}).items()},
        country=s.country,
        brand_terms=list(s.brand_terms or []),
        competitors=[Competitor(**c) for c in s.competitors or []],
        monthly_budget_usd=Decimal(str(s.monthly_budget_usd)),
        weekly=bool(s.weekly),
    )


async def _brand(db: AsyncSession, principal: Principal, permission: str, brand_id: uuid.UUID) -> Brand:
    require_brand_permission(principal, permission, brand_id)
    b = await db.get(Brand, brand_id)
    if b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    return b


def _row(a: AiAnswer) -> dict[str, Any]:
    return {
        "engine": a.engine,
        "mentioned": a.mentioned,
        "cited": a.cited,
        "position": a.position,
        "brands_in_order": a.brands_in_order or [],
        "error": a.error,
    }


@router.get("/answers", response_model=AnswersOut)
async def answers(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> AnswersOut:
    b = await _brand(db, principal, "dashboard.view", brand_id)
    cfg = await settings_for(db, b)
    now = datetime.now(UTC)
    prompts = list(
        (
            await db.scalars(select(AiPrompt).where(AiPrompt.brand_id == b.id).order_by(AiPrompt.created_at))
        ).all()
    )
    # Latest answer per prompt and engine within the last 35 days (a weekly run plus slack).
    recent = list(
        (
            await db.scalars(
                select(AiAnswer)
                .where(AiAnswer.brand_id == b.id, AiAnswer.checked_at >= now - timedelta(days=35))
                .order_by(AiAnswer.checked_at.desc())
            )
        ).all()
    )
    latest: dict[tuple[str, str], AiAnswer] = {}
    for a in recent:
        latest.setdefault((str(a.prompt_id or a.prompt_text), a.engine), a)
    by_prompt: dict[str, dict[str, Cell]] = {}
    for (pk, eng), a in latest.items():
        by_prompt.setdefault(pk, {})[eng] = Cell(
            answer_id=str(a.id),
            checked_at=a.checked_at,
            mentioned=a.mentioned,
            position=a.position,
            cited=a.cited,
            brands_in_order=list(a.brands_in_order or []),
            error=a.error,
        )
    results = [
        PromptResult(prompt_id=str(p.id), text=p.text, active=p.active, engines=by_prompt.get(str(p.id), {}))
        for p in prompts
        if p.active or str(p.id) in by_prompt
    ]
    current = [_row(a) for a in latest.values()]
    summary = [
        EngineSummaryOut(**vars(s), label=str(av.ENGINES.get(s.engine, {}).get("label", s.engine)))
        for s in av.summarise(current)
    ]
    names = [b.name, *[c["name"] for c in cfg.competitors or []]]
    voice = [VoiceOut(**v, is_brand=v["name"] == b.name) for v in av.share_of_voice(current, names)]
    domains: dict[str, int] = {}
    for a in latest.values():
        for d in {c.get("domain", "") for c in a.citations or [] if c.get("domain")}:
            domains[d] = domains.get(d, 0) + 1
    comp_domains = {
        str(c.get("domain") or "").lower(): c["name"] for c in cfg.competitors or [] if c.get("domain")
    }
    own = b.primary_domain.lower().removeprefix("www.")
    cited_domains = [
        CitedDomain(
            domain=d,
            answers=n,
            is_brand=d == own or d.endswith("." + own),
            competitor=next(
                (name for cd, name in comp_domains.items() if d == cd or d.endswith("." + cd)), None
            ),
        )
        for d, n in sorted(domains.items(), key=lambda x: (-x[1], x[0]))[:30]
    ]
    runs = list(
        (
            await db.scalars(
                select(AiAnswerRun)
                .where(AiAnswerRun.brand_id == b.id)
                .order_by(AiAnswerRun.started_at.desc())
                .limit(12)
            )
        ).all()
    )
    rates: dict[uuid.UUID, float | None] = {}
    for r in runs:
        rows = [x for x in recent if x.run_id == r.id and not x.error]
        rates[r.id] = sum(1 for x in rows if x.mentioned) / len(rows) if rows else None
    return AnswersOut(
        brand_id=str(b.id),
        name=b.name,
        domain=b.primary_domain,
        settings=_settings_out(cfg),
        engine_labels={k: str(v["label"]) for k, v in av.ENGINES.items()},
        prompts=[
            PromptOut(id=str(p.id), text=p.text, active=p.active, created_at=p.created_at) for p in prompts
        ],
        results=results,
        summary=summary,
        share_of_voice=voice,
        cited_domains=cited_domains,
        runs=[
            RunOut(
                id=str(r.id),
                trigger=r.trigger,
                status=r.status if r.status != "running" or running(r, now) else "failed",
                started_at=r.started_at,
                finished_at=r.finished_at,
                planned=r.planned,
                done=r.done,
                errors=r.errors,
                cost_usd=Decimal(str(r.cost_usd)),
                message=r.message
                if r.status != "running" or running(r, now)
                else "The run stopped responding.",
                mention_rate=rates.get(r.id),
            )
            for r in runs
        ],
        running=running(runs[0] if runs else None, now),
        month_spend_usd=await month_spend(db, b.id, now),
        can_edit=principal.can("content.edit", b.id),
        can_manage=principal.can("integrations.manage", b.id),
        source="dataforseo ai_optimization llm_responses (live, web search on)",
        note=(
            "Answers from each assistant's API with web search on, asked from the chosen country, "
            "through DataForSEO. API answers can differ from what the ChatGPT or Gemini apps show a "
            "signed-in person, and they vary from one run to the next. Brand and competitor mentions "
            "are matched by name in the answer text; 'cited' means a link to your site is among the "
            "answer's sources."
        ),
    )


@router.get("/answers/{aid}", response_model=AnswerOut)
async def answer(
    aid: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> AnswerOut:
    a = await db.get(AiAnswer, aid)
    if a is None or a.brand_id not in principal.brands() or not principal.can("dashboard.view", a.brand_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    return AnswerOut(
        id=str(a.id),
        prompt_text=a.prompt_text,
        engine=a.engine,
        model=a.model,
        country=a.country,
        checked_at=a.checked_at,
        answer_text=a.answer_text,
        citations=list(a.citations or []),
        mentioned=a.mentioned,
        position=a.position,
        cited=a.cited,
        brands_in_order=list(a.brands_in_order or []),
        competitors_cited=list(a.competitors_cited or []),
        cost_usd=Decimal(str(a.cost_usd)),
        error=a.error,
    )


@router.post("/prompts", response_model=list[PromptOut], status_code=status.HTTP_201_CREATED)
async def add_prompts(
    body: PromptsIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[PromptOut]:
    b = await _brand(db, principal, "content.edit", body.brand_id)
    existing = {
        t.lower() for t in (await db.scalars(select(AiPrompt.text).where(AiPrompt.brand_id == b.id))).all()
    }
    active = len(
        (await db.scalars(select(AiPrompt.id).where(AiPrompt.brand_id == b.id, AiPrompt.active))).all()
    )
    new: list[AiPrompt] = []
    for raw in body.texts:
        t = " ".join(raw.split())[:500]
        if len(t) < 3 or t.lower() in existing:
            continue
        existing.add(t.lower())
        new.append(AiPrompt(brand_id=b.id, text=t, active=True, created_by=principal.user_id))
    if active + len(new) > 100:
        raise HTTPException(status.HTTP_409_CONFLICT, "At most 100 active prompts per brand")
    db.add_all(new)
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="ai_visibility.prompts_add",
        object_type="brand",
        object_id=str(b.id),
        brand_id=b.id,
        after={"added": len(new)},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return [PromptOut(id=str(p.id), text=p.text, active=p.active, created_at=p.created_at) for p in new]


@router.patch("/prompts/{pid}", response_model=PromptOut)
async def patch_prompt(
    pid: uuid.UUID,
    body: PromptPatch,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> PromptOut:
    p = await db.get(AiPrompt, pid)
    if p is None or p.brand_id not in principal.brands():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prompt not found")
    require_brand_permission(principal, "content.edit", p.brand_id)
    p.active = body.active
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="ai_visibility.prompt_" + ("resume" if body.active else "pause"),
        object_type="ai_prompt",
        object_id=str(p.id),
        brand_id=p.brand_id,
        after={"active": p.active},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return PromptOut(id=str(p.id), text=p.text, active=p.active, created_at=p.created_at)


@router.put("/settings", response_model=SettingsOut)
async def put_settings(
    body: SettingsIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SettingsOut:
    b = await _brand(db, principal, "integrations.manage", body.brand_id)
    s = await db.scalar(select(AiVisibilitySettings).where(AiVisibilitySettings.brand_id == b.id))
    if s is None:
        s = AiVisibilitySettings(brand_id=b.id)
        db.add(s)
    before = {"engines": s.engines, "budget": str(s.monthly_budget_usd), "weekly": s.weekly}
    s.engines = list(dict.fromkeys(body.engines))
    s.models = {k: v.strip() for k, v in body.models.items() if k in av.ENGINES and v.strip()}
    s.country = body.country
    s.brand_terms = [t.strip() for t in body.brand_terms if t.strip()]
    s.competitors = [
        {
            "name": c.name.strip(),
            "terms": [t.strip() for t in c.terms if t.strip()],
            "domain": c.domain.strip().lower(),
        }
        for c in body.competitors
    ]
    s.monthly_budget_usd = body.monthly_budget_usd
    s.weekly = body.weekly
    s.updated_by = principal.user_id
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="ai_visibility.settings",
        object_type="brand",
        object_id=str(b.id),
        brand_id=b.id,
        before=before,
        after={"engines": s.engines, "budget": str(s.monthly_budget_usd), "weekly": s.weekly},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return _settings_out(s)


class RunIn(BaseModel):
    brand_id: uuid.UUID


@router.post("/runs", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
async def run_now(
    body: RunIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> RunOut:
    b = await _brand(db, principal, "integrations.manage", body.brand_id)
    if not await db.scalar(select(AiPrompt.id).where(AiPrompt.brand_id == b.id, AiPrompt.active).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Add at least one prompt first")
    now = datetime.now(UTC)
    cfg = await settings_for(db, b)
    if await month_spend(db, b.id, now) >= Decimal(str(cfg.monthly_budget_usd)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This month's AI answers budget is used up")
    run = await start_run(db, b, "manual", principal.user_id, now)
    if run is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A check is already running")
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="ai_visibility.run_now",
        object_type="ai_answer_run",
        object_id=str(run.id),
        brand_id=b.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    enqueue("mos.worker.tasks.ai_answers_run", str(run.id))
    return RunOut(
        id=str(run.id),
        trigger=run.trigger,
        status=run.status,
        started_at=run.started_at,
        finished_at=None,
        planned=0,
        done=0,
        errors=0,
        cost_usd=Decimal(0),
        message=None,
        mention_rate=None,
    )


class PromptIdea(BaseModel):
    text: str
    impressions: int
    clicks: int


@router.get("/prompt-ideas", response_model=list[PromptIdea])
async def prompt_ideas(
    brand_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> list[PromptIdea]:
    """Longer Search Console queries (3+ words), most impressions first: the questions people already
    search for, as starting points for prompts."""
    b = await _brand(db, principal, "dashboard.view", brand_id)
    end = datetime.now(UTC).date() - timedelta(days=3)
    start = end - timedelta(days=27)
    items = sc.stats(reader.search_breakdown(b.slug, "query", start, end, start - timedelta(days=28)))
    existing = {
        t.lower() for t in (await db.scalars(select(AiPrompt.text).where(AiPrompt.brand_id == b.id))).all()
    }
    ideas = [s for s in items if len(s.key.split()) >= 3 and s.key.lower() not in existing]
    ideas.sort(key=lambda s: (-s.impressions, s.key))
    return [PromptIdea(text=s.key, impressions=s.impressions, clicks=s.clicks) for s in ideas[:40]]
