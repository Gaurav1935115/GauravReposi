"""AI Visibility API. Part 1: AI referral traffic, i.e. GA4 sessions that came from an AI assistant
(ChatGPT, Gemini, Perplexity...), with their engagement, purchases and landing pages (read-only)."""

from __future__ import annotations

import datetime as dt
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos.api.routes.website import BRAND_CURRENCY, PROPERTY_TZ, DayOut, RowOut, TotalOut
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.metrics import website as web
from mos.metrics.ai_traffic import AI_ENGINES
from mos.metrics.rankings import data_status
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand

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
