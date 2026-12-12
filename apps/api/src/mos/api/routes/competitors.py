"""Competitor Intelligence API (read-only toward the web: nothing is posted, no site is contacted).

- GET  /api/v1/competitors?brand_id       latest check: search footprints (brand + competitors) with the
                                          change since the previous check and history, suggested
                                          competitors, keyword gap, outranked keywords.
- PUT  /api/v1/competitors/settings       brand-wide: markets checked (each in one or more languages),
                                          monthly budget, weekly.
- PUT  /api/v1/competitors/markets        one market in one language: its competitors and topic words.

A tracked entry is a market in one search language, keyed "Germany" (default language) or
"Switzerland|fr" (analysis.target_key); each has its own settings, checks and history.
- POST /api/v1/competitors/runs           run a check now.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.competitors import analysis as ca
from mos.competitors.service import (
    RUN_TIMEOUT,
    market_settings,
    markets_of,
    month_spend,
    running,
    runs_of,
    settings_for,
    start_run,
)
from mos.db import get_session
from mos.models import (
    Brand,
    CompetitorKeyword,
    CompetitorMarket,
    CompetitorRun,
    CompetitorSettings,
    CompetitorSnapshot,
    CompetitorSuggestion,
)

router = APIRouter(prefix="/api/v1/competitors", tags=["competitors"])
KEYWORDS_SHOWN = 1000


def enqueue(task_name: str, *args: Any) -> None:
    """Indirection so tests can capture enqueues without a broker."""
    from mos.worker.celery_app import app

    app.send_task(task_name, args=list(args))


class Competitor(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    domain: str = Field(min_length=3, max_length=200)


class SettingsOut(BaseModel):
    location_name: str  # the first market
    markets: list[str]
    monthly_budget_usd: Decimal
    weekly: bool


class SettingsIn(BaseModel):
    brand_id: uuid.UUID
    markets: list[str] = Field(default_factory=list, max_length=ca.MAX_MARKETS)
    location_name: str | None = None  # older clients: a single market
    monthly_budget_usd: Decimal = Field(ge=0, le=500)
    weekly: bool = True


class TargetOut(BaseModel):
    key: str  # "Germany" or "Switzerland|fr"
    label: str  # "Germany" or "Switzerland (French)"


class MarketSettingsOut(BaseModel):
    key: str
    label: str
    market: str
    language_code: str
    language_name: str
    competitors: list[Competitor]
    topic_words: list[str]
    saved: bool  # False: defaults, nothing saved for this market and language yet


class MarketSettingsIn(BaseModel):
    brand_id: uuid.UUID
    market: str
    language_code: str
    competitors: list[Competitor] = Field(default_factory=list, max_length=ca.MAX_COMPETITORS)
    topic_words: list[str] = Field(default_factory=list, max_length=ca.MAX_TOPIC_WORDS)
    track: bool = True  # also add this market and language to the brand's tracked list


class LanguageOut(BaseModel):
    code: str
    name: str


class CountryOut(BaseModel):
    market: str
    languages: list[LanguageOut]  # DataForSEO Labs accepts these for the market, default first


class SnapshotOut(BaseModel):
    name: str
    domain: str
    is_brand: bool
    keywords: int | None
    etv: float | None
    top3: int | None
    top10: int | None
    pos_11_20: int | None
    traffic_value: float | None
    is_new: int | None
    is_lost: int | None
    error: str | None
    prev_keywords: int | None  # previous check, for the change
    prev_etv: float | None
    prev_top10: int | None


class HistoryPoint(BaseModel):
    checked_at: datetime
    values: dict[str, float | None]  # name -> estimated monthly visits


class SuggestionOut(BaseModel):
    domain: str
    shared_keywords: int
    avg_position: float | None
    keywords: int
    etv: float


class KeywordOut(BaseModel):
    keyword: str
    search_volume: int | None
    cpc: float | None
    difficulty: int | None
    intent: str | None
    our_position: int | None
    our_url: str | None
    competitors: list[dict[str, Any]]
    competitor_count: int
    best_position: int | None
    is_new: bool  # not in the previous check's list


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


class MarketOut(BaseModel):
    name: str  # the entry's key
    label: str
    tracked: bool  # in the brand's settings (an untracked one only has older checks)
    checked_at: datetime | None
    running: bool


class CompetitorsOut(BaseModel):
    brand_id: str
    name: str
    domain: str
    settings: SettingsOut
    locations: list[TargetOut]  # every market and language that can be added
    markets: list[MarketOut]
    market: str  # key of the entry shown
    market_settings: MarketSettingsOut
    checked_at: datetime | None
    location_name: str | None  # market of the latest check shown
    language_code: str | None  # search language of the latest check shown
    previous_checked_at: datetime | None
    snapshots: list[SnapshotOut]
    history: list[HistoryPoint]
    suggestions: list[SuggestionOut]
    gap: list[KeywordOut]
    gap_total: int
    gap_new: int
    behind: list[KeywordOut]
    behind_total: int
    behind_new: int
    runs: list[RunOut]
    running: bool
    month_spend_usd: Decimal
    can_manage: bool
    countries: list[CountryOut]
    tracked_settings: list[MarketSettingsOut]  # one per tracked entry, in order
    source: str
    data_status: str
    note: str


async def _brand(db: AsyncSession, principal: Principal, permission: str, brand_id: uuid.UUID) -> Brand:
    require_brand_permission(principal, permission, brand_id)
    b = await db.get(Brand, brand_id)
    if b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    return b


def _settings_out(s: CompetitorSettings) -> SettingsOut:
    return SettingsOut(
        location_name=ca.parse_target(markets_of(s)[0])[0],
        markets=markets_of(s),
        monthly_budget_usd=Decimal(str(s.monthly_budget_usd)),
        weekly=bool(s.weekly),
    )


def _market_out(m: CompetitorMarket) -> MarketSettingsOut:
    key = ca.target_key(m.market, m.language_code)
    return MarketSettingsOut(
        key=key,
        label=ca.target_label(key),
        market=m.market,
        language_code=m.language_code,
        language_name=ca.LANGUAGE_NAMES.get(m.language_code, m.language_code),
        competitors=[Competitor(name=c["name"], domain=c["domain"]) for c in m.competitors or []],
        topic_words=list(m.topic_words or []),
        saved=m.id is not None,
    )


def _run_out(r: CompetitorRun, now: datetime) -> RunOut:
    stale = r.status == "running" and not running(r, now)
    return RunOut(
        id=str(r.id),
        trigger=r.trigger,
        status="failed" if stale else r.status,
        started_at=r.started_at,
        finished_at=r.finished_at,
        planned=r.planned,
        done=r.done,
        errors=r.errors,
        cost_usd=Decimal(str(r.cost_usd)),
        message="The check stopped responding." if stale else r.message,
    )


async def _keywords(
    db: AsyncSession, run_id: uuid.UUID, prev_id: uuid.UUID | None, kind: str
) -> tuple[list[KeywordOut], int, int]:
    rows = (
        await db.scalars(
            select(CompetitorKeyword).where(
                CompetitorKeyword.run_id == run_id, CompetitorKeyword.kind == kind
            )
        )
    ).all()
    previous: list[str] | None = None
    if prev_id is not None:
        previous = list(
            (
                await db.scalars(
                    select(CompetitorKeyword.keyword).where(
                        CompetitorKeyword.run_id == prev_id, CompetitorKeyword.kind == kind
                    )
                )
            ).all()
        )
    new = ca.new_keywords([k.keyword for k in rows], previous)
    out = sorted(
        (
            KeywordOut(
                keyword=k.keyword,
                search_volume=k.search_volume,
                cpc=k.cpc,
                difficulty=k.difficulty,
                intent=k.intent,
                our_position=k.our_position,
                our_url=k.our_url,
                competitors=sorted(
                    k.competitors or [], key=lambda c: (c.get("position") or 999, str(c.get("name")))
                ),
                competitor_count=k.competitor_count,
                best_position=k.best_position,
                is_new=k.keyword.lower() in new,
            )
            for k in rows
        ),
        key=lambda k: ca.keyword_order(k.model_dump()),
    )
    return out[:KEYWORDS_SHOWN], len(out), len(new)


@router.get("", response_model=CompetitorsOut)
async def competitors(
    brand_id: uuid.UUID,
    location_name: str | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> CompetitorsOut:
    b = await _brand(db, principal, "dashboard.view", brand_id)
    cfg = await settings_for(db, b)
    now = datetime.now(UTC)
    tracked = markets_of(cfg)
    # Every market with a check (latest first per market), then tracked markets not checked yet.
    seen = list(
        (
            await db.execute(
                select(
                    CompetitorRun.location_name,
                    CompetitorRun.language_code,
                    CompetitorRun.status,
                    CompetitorRun.started_at,
                    CompetitorRun.finished_at,
                )  # fmt: skip
                .where(CompetitorRun.brand_id == b.id)
                .order_by(CompetitorRun.started_at.desc())
            )
        ).all()
    )

    def entry(key: str, tracked: bool) -> MarketOut:
        return MarketOut(
            name=key, label=ca.target_label(key), tracked=tracked, checked_at=None, running=False
        )

    markets: dict[str, MarketOut] = {m: entry(m, True) for m in tracked}
    for loc, lang, st, started, finished in seen:
        if not loc or loc not in ca.MARKETS:
            continue
        key = ca.target_key(loc, lang or ca.languages(loc)[0])
        mk = markets.setdefault(key, entry(key, False))
        if st == "running" and now - started < RUN_TIMEOUT:
            mk.running = True
        if st in ("done", "stopped") and mk.checked_at is None:
            mk.checked_at = finished or started
    shown = [m for m in markets.values() if m.tracked or m.checked_at]
    wanted = ca.target_key(*ca.parse_target(location_name)) if location_name else None
    market = wanted if wanted in markets else tracked[0]
    runs = list(
        (
            await db.scalars(
                select(CompetitorRun)
                .where(CompetitorRun.brand_id == b.id, runs_of(market))
                .order_by(CompetitorRun.started_at.desc())
                .limit(12)
            )
        ).all()
    )
    done = [r for r in runs if r.status in ("done", "stopped")]
    last = done[0] if done else None
    prev = done[1] if len(done) > 1 else None
    snapshots: list[SnapshotOut] = []
    history: list[HistoryPoint] = []
    suggestions: list[SuggestionOut] = []
    gap: list[KeywordOut] = []
    behind: list[KeywordOut] = []
    gap_total = gap_new = behind_total = behind_new = 0
    if last is not None:
        same = [r.id for r in done]
        snaps = list(
            (
                await db.scalars(
                    select(CompetitorSnapshot)
                    .where(CompetitorSnapshot.brand_id == b.id, CompetitorSnapshot.run_id.in_(same))
                    .order_by(CompetitorSnapshot.checked_at)
                )
            ).all()
        )
        by_run: dict[uuid.UUID, list[CompetitorSnapshot]] = {}
        for s in snaps:
            by_run.setdefault(s.run_id, []).append(s)
        before = {s.domain: s for s in by_run.get(prev.id, [])} if prev else {}
        for s in sorted(by_run.get(last.id, []), key=lambda s: (not s.is_brand, -(s.etv or 0))):
            q = before.get(s.domain)
            snapshots.append(
                SnapshotOut(
                    name=s.name,
                    domain=s.domain,
                    is_brand=s.is_brand,
                    keywords=s.keywords,
                    etv=s.etv,
                    top3=s.top3,
                    top10=s.top10,
                    pos_11_20=s.pos_11_20,
                    traffic_value=s.traffic_value,
                    is_new=s.is_new,
                    is_lost=s.is_lost,
                    error=s.error,
                    prev_keywords=q.keywords if q and not q.error else None,
                    prev_etv=q.etv if q and not q.error else None,
                    prev_top10=q.top10 if q and not q.error else None,
                )
            )
        for rid in reversed(same):
            ps = by_run.get(rid)
            if ps:
                history.append(
                    HistoryPoint(
                        checked_at=ps[0].checked_at, values={p.name: p.etv for p in ps if not p.error}
                    )
                )
        suggestions = [
            SuggestionOut(
                domain=s.domain,
                shared_keywords=s.shared_keywords,
                avg_position=s.avg_position,
                keywords=s.keywords,
                etv=s.etv,
            )
            for s in (
                await db.scalars(
                    select(CompetitorSuggestion)
                    .where(CompetitorSuggestion.run_id == last.id)
                    .order_by(CompetitorSuggestion.shared_keywords.desc())
                )
            ).all()
        ]
        gap, gap_total, gap_new = await _keywords(db, last.id, prev.id if prev else None, "gap")
        behind, behind_total, behind_new = await _keywords(db, last.id, prev.id if prev else None, "behind")
    return CompetitorsOut(
        brand_id=str(b.id),
        name=b.name,
        domain=ca.clean_domain(b.primary_domain),
        settings=_settings_out(cfg),
        locations=[TargetOut(key=k, label=ca.target_label(k)) for k in ca.all_targets()],
        markets=shown,
        market=market,
        market_settings=_market_out(await market_settings(db, b, market)),
        checked_at=(last.finished_at or last.started_at) if last else None,
        location_name=last.location_name if last else None,
        language_code=last.language_code if last else None,
        previous_checked_at=(prev.finished_at or prev.started_at) if prev else None,
        snapshots=snapshots,
        history=history,
        suggestions=suggestions,
        gap=gap,
        gap_total=gap_total,
        gap_new=gap_new,
        behind=behind,
        behind_total=behind_total,
        behind_new=behind_new,
        runs=[_run_out(r, now) for r in runs],
        running=running(runs[0] if runs else None, now),
        month_spend_usd=await month_spend(db, b.id, now),
        countries=_countries(),
        tracked_settings=[_market_out(await market_settings(db, b, k)) for k in tracked],
        can_manage=principal.can("integrations.manage", b.id),
        source="dataforseo labs (live)",
        data_status="cached" if last else "unavailable",
        note=(
            "From DataForSEO Labs' Google keyword database for the market shown, checked weekly. Visits "
            "and traffic value are DataForSEO's estimates from search volume and position, not the "
            "competitors' own analytics; use them to compare and spot trends. Each market (and each "
            "language a market is checked in) has its own competitors and topic words. Keyword lists keep "
            "only keywords containing its topic words and drop branded ones (any tracked brand's name). "
            f"Gap: a competitor is in Google's top {ca.TOP_POSITION} and you don't rank in the top 100. "
            "Nothing here contacts any site."
        ),
    )


def _countries() -> list[CountryOut]:
    return [
        CountryOut(
            market=m,
            languages=[LanguageOut(code=x, name=ca.LANGUAGE_NAMES.get(x, x)) for x in ca.languages(m)],
        )
        for m in ca.LOCATIONS
    ]


@router.get("/markets", response_model=MarketSettingsOut)
async def get_market(
    brand_id: uuid.UUID,
    market: str,
    language_code: str | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> MarketSettingsOut:
    """One market and language's settings (the defaults when nothing is saved), to fill the form."""
    b = await _brand(db, principal, "dashboard.view", brand_id)
    key = ca.target_key(market, language_code or ca.languages(market)[0])
    if not ca.valid_target(key):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown market or language")
    return _market_out(await market_settings(db, b, key))


@router.put("/settings", response_model=SettingsOut)
async def put_settings(
    body: SettingsIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> SettingsOut:
    b = await _brand(db, principal, "integrations.manage", body.brand_id)
    wanted = body.markets or ([body.location_name] if body.location_name else [])
    chosen: list[str] = []
    for m in wanted:
        if not ca.valid_target(m):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown market or language: {m}")
        key = ca.target_key(*ca.parse_target(m))
        if key not in chosen:
            chosen.append(key)
    if not chosen:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose at least one market")
    s = await db.scalar(select(CompetitorSettings).where(CompetitorSettings.brand_id == b.id))
    if s is None:
        d = await settings_for(db, b)
        s = CompetitorSettings(
            brand_id=b.id, language_code="en", competitors=d.competitors, topic_words=d.topic_words
        )
        db.add(s)
    before = {
        "markets": s.markets or [s.location_name],
        "budget": str(s.monthly_budget_usd),
        "weekly": s.weekly,
    }
    s.markets = chosen
    s.location_name = ca.parse_target(chosen[0])[0]
    s.monthly_budget_usd = body.monthly_budget_usd
    s.weekly = body.weekly
    s.updated_by = principal.user_id
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="competitors.settings",
        object_type="brand",
        object_id=str(b.id),
        brand_id=b.id,
        before=before,
        after={
            "markets": chosen,
            "budget": str(s.monthly_budget_usd),
            "weekly": s.weekly,
        },
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return _settings_out(s)


@router.put("/markets", response_model=MarketSettingsOut)
async def put_market(
    body: MarketSettingsIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> MarketSettingsOut:
    b = await _brand(db, principal, "integrations.manage", body.brand_id)
    if body.market not in ca.LOCATIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown market: {body.market}")
    if body.language_code not in ca.languages(body.market):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{body.market} can't be checked in that language"
        )
    m = await db.scalar(
        select(CompetitorMarket).where(
            CompetitorMarket.brand_id == b.id,
            CompetitorMarket.market == body.market,
            CompetitorMarket.language_code == body.language_code,
        )
    )
    if m is None:
        m = CompetitorMarket(brand_id=b.id, market=body.market, language_code=body.language_code)
        db.add(m)
        before: dict[str, Any] | None = None
    else:
        before = {"competitors": m.competitors, "topic_words": m.topic_words}
    m.competitors = ca.clean_competitors(
        [c.model_dump() for c in body.competitors], ca.clean_domain(b.primary_domain)
    )
    m.topic_words = ca.clean_words(body.topic_words)
    m.updated_by = principal.user_id
    key = ca.target_key(body.market, body.language_code)
    if body.track:
        cfg = await db.scalar(select(CompetitorSettings).where(CompetitorSettings.brand_id == b.id))
        if cfg is None:
            d = await settings_for(db, b)
            cfg = CompetitorSettings(
                brand_id=b.id,
                language_code="en",
                competitors=d.competitors,
                topic_words=d.topic_words,
                markets=list(d.markets),
                location_name=d.location_name,
            )
            db.add(cfg)
        tracked = markets_of(cfg)
        if key not in tracked:
            if len(tracked) >= ca.MAX_MARKETS:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"Up to {ca.MAX_MARKETS} markets can be tracked; stop tracking one first",
                )
            cfg.markets = [*tracked, key]
            cfg.location_name = ca.parse_target(cfg.markets[0])[0]
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="competitors.market_settings",
        object_type="brand",
        object_id=str(b.id),
        brand_id=b.id,
        before=before,
        after={
            "market": m.market,
            "language": m.language_code,
            "competitors": m.competitors,
            "topic_words": m.topic_words,
            "tracked": body.track,
        },
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return _market_out(m)


class RunIn(BaseModel):
    brand_id: uuid.UUID
    location_name: str | None = None  # one entry's key; all of the brand's entries when left out


@router.post("/runs", response_model=list[RunOut], status_code=status.HTTP_202_ACCEPTED)
async def run_now(
    body: RunIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[RunOut]:
    b = await _brand(db, principal, "integrations.manage", body.brand_id)
    now = datetime.now(UTC)
    cfg = await settings_for(db, b)
    tracked = markets_of(cfg)
    one = ca.target_key(*ca.parse_target(body.location_name)) if body.location_name else None
    if one and one not in tracked:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Add this market in Settings first")
    targets = [one] if one else tracked
    if await month_spend(db, b.id, now) + ca.estimate(1) > Decimal(str(cfg.monthly_budget_usd)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This month's competitor budget is used up")
    started: list[CompetitorRun] = []
    for market in targets:
        run = await start_run(db, b, market, "manual", principal.user_id, now)
        if run is None:
            continue
        started.append(run)
        audit.record(
            db,
            actor_type="user",
            actor_id=str(principal.user_id),
            action="competitors.run_now",
            object_type="competitor_run",
            object_id=str(run.id),
            brand_id=b.id,
            after={"market": market},
            request_id=request.headers.get("X-Request-ID"),
        )
    if not started:
        raise HTTPException(status.HTTP_409_CONFLICT, "A check is already running")
    await db.commit()
    for run in started:
        enqueue("mos.worker.tasks.competitors_run", str(run.id))
    return [_run_out(r, now) for r in started]
