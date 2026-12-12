"""Website analytics API: GA4 sessions, engagement, funnel and purchases by channel, landing page,
device and country (read-only, from the GA4 BigQuery export)."""

from __future__ import annotations

import datetime as dt
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.metrics import website as web
from mos.metrics.rankings import data_status
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand

router = APIRouter(prefix="/api/v1/website-analytics", tags=["website-analytics"])
PROPERTY_TZ = ZoneInfo("Asia/Kolkata")  # both GA4 properties report in IST
# Revenue currency per brand: must match the dbt var brand_base_currency used by stg_ga4__sessions.
BRAND_CURRENCY = {"matrix": "INR", "etravelsim": "USD"}
BREAKDOWNS = ("channels", "sources", "campaigns", "landing_pages", "devices", "countries")
ROWS_SHOWN = 500


class TotalOut(BaseModel):
    key: str
    label: str
    unit: str
    current: float | None
    previous: float | None
    change: float | None
    better: bool | None


class DayOut(BaseModel):
    date: dt.date
    sessions: int | None
    users: int | None
    transactions: int | None
    revenue: float | None


class RowOut(BaseModel):
    key: str
    sessions: int
    share: float | None
    users: int
    new_users: int
    engagement_rate: float | None
    avg_engagement_seconds: float | None
    pages_per_session: float | None
    transactions: int
    conversion_rate: float | None
    revenue: float
    revenue_per_session: float | None
    prev_sessions: int | None
    sessions_change: float | None
    prev_conversion_rate: float | None


class StepOut(BaseModel):
    key: str
    label: str
    sessions: int
    of_start: float | None
    of_previous: float | None
    prev_sessions: int | None
    prev_of_start: float | None


class BrandWebOut(BaseModel):
    brand_id: str
    brand: str
    name: str
    currency: str | None
    start: dt.date | None
    end: dt.date | None
    previous_start: dt.date | None
    previous_end: dt.date | None
    compared: bool
    totals: list[TotalOut]
    daily: list[DayOut]
    previous_daily: list[DayOut]  # same length as daily, day i of the previous period
    funnel: list[StepOut]
    channels: list[RowOut]
    sources: list[RowOut]
    campaigns: list[RowOut]
    landing_pages: list[RowOut]
    landing_pages_total: int
    devices: list[RowOut]
    countries: list[RowOut]
    source: str
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]


class WebsiteOut(BaseModel):
    days: int
    brands: list[BrandWebOut]
    note: str


@router.get("", response_model=WebsiteOut)
async def website_analytics(
    days: int = Query(28, ge=7, le=180),
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> WebsiteOut:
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
    out: list[BrandWebOut] = []
    for b in brands:
        wide_start = yesterday - timedelta(days=2 * days + 7)
        day_rows = [
            r
            for r in reader.website(b.slug, "daily", wide_start, yesterday, wide_start)
            if r["date"] <= yesterday
        ]
        # The window ends on the newest day exported (GA4 writes yesterday's table during the morning).
        end = max((r["date"] for r in day_rows), default=None)
        start = prev_start = prev_end = None
        totals: list[TotalOut] = []
        days_out: list[DayOut] = []
        prev_days: list[DayOut] = []
        steps: list[StepOut] = []
        parts: dict[str, list[RowOut]] = {k: [] for k in BREAKDOWNS}
        lp_total, compared = 0, False
        if end is not None:
            start = end - timedelta(days=days - 1)
            prev_end = start - timedelta(days=1)
            prev_start = start - timedelta(days=days)
            compared = web.loaded_days(day_rows, prev_start, prev_end) == days
            total_row = next(iter(reader.website(b.slug, "totals", start, end, prev_start)), None)
            totals = [TotalOut(**vars(t)) for t in web.totals(total_row, compared)]
            days_out = [DayOut(**vars(d)) for d in web.daily(day_rows, start, end)]
            prev_days = [DayOut(**vars(d)) for d in web.daily(day_rows, prev_start, prev_end)]
            steps = [
                StepOut(**vars(s))
                for s in web.funnel(
                    next(iter(reader.website(b.slug, "funnel", start, end, prev_start)), None), compared
                )
            ]
            all_sessions = float(total_row["sessions"]) if total_row else None
            for kind in BREAKDOWNS:
                rows = web.breakdown(
                    reader.website(b.slug, kind, start, end, prev_start), all_sessions, compared
                )
                if kind == "landing_pages":
                    lp_total = len(rows)
                parts[kind] = [RowOut(**vars(r)) for r in rows[:ROWS_SHOWN]]
        fetched = max((r["fetched_at"] for r in day_rows if r.get("fetched_at")), default=None)
        out.append(
            BrandWebOut(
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
                daily=days_out,
                previous_daily=prev_days,
                funnel=steps,
                landing_pages_total=lp_total,
                source="ga4_bq_export (events_*, daily tables)",
                fetched_at=fetched,
                data_status=data_status(fetched, now),
                **parts,
            )
        )
    return WebsiteOut(
        days=days,
        brands=out,
        note=(
            "Google Analytics 4, from its daily BigQuery export. Sessions, users, engagement and purchases "
            "are as GA4 measured them; revenue is GA4-reported purchase revenue in the brand's currency "
            "(ETravelSim in USD as converted by GA4), not Shopify revenue. Channels are GA4's default "
            "channel groups, last non-direct click. Funnel steps count sessions with each event; they are "
            "not strictly nested. The period ends on the newest exported day and is compared with the same "
            "number of days before it only when every one of those days is loaded."
        ),
    )
