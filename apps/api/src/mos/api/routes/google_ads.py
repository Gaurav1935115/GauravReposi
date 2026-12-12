"""Google Ads API: spend, conversions and ROAS by account, campaign and search term (read-only)."""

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
from mos.metrics import google_ads as ga
from mos.metrics.rankings import data_status
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand

router = APIRouter(prefix="/api/v1/google-ads", tags=["google-ads"])
ACCOUNT_TZ = ZoneInfo("Asia/Kolkata")  # both Ads accounts report in IST; today's partition is partial
TERMS_SHOWN = 300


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
    cost: float | None
    conversions: float | None
    conversions_value: float | None


class CampaignOut(BaseModel):
    campaign_id: str
    name: str | None
    channel: str | None
    status: str | None
    cost: float
    clicks: int
    impressions: int
    conversions: float
    conversions_value: float
    cpa: float | None
    roas: float | None
    prev_cost: float
    prev_roas: float | None


class EntityOut(BaseModel):
    id: str
    name: str | None
    campaign: str | None
    ad_group: str | None
    match_type: str | None
    status: str | None
    quality_score: int | None
    cost: float
    clicks: int
    impressions: int
    ctr: float | None
    cpc: float | None
    conversions: float
    conversions_value: float
    cpa: float | None
    roas: float | None
    prev_cost: float
    prev_roas: float | None


class TermOut(BaseModel):
    search_term: str
    campaign: str | None
    status: str | None
    cost: float
    clicks: int
    conversions: float
    cpa: float | None
    wasted: bool


class BrandAdsOut(BaseModel):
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
    campaigns: list[CampaignOut]
    ad_groups: list[EntityOut]
    keywords: list[EntityOut]
    terms: list[TermOut]
    terms_total: int
    wasted_spend: float | None
    source: str
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]


class GoogleAdsOut(BaseModel):
    days: int
    brands: list[BrandAdsOut]
    note: str


@router.get("", response_model=GoogleAdsOut)
async def google_ads(
    days: int = Query(28, ge=7, le=180),
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> GoogleAdsOut:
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
    yesterday = now.astimezone(ACCOUNT_TZ).date() - timedelta(days=1)
    out: list[BrandAdsOut] = []
    for b in brands:
        wide_start = yesterday - timedelta(days=2 * days + 7)
        day_rows = [
            r
            for r in reader.google_ads(b.slug, "daily", wide_start, yesterday, wide_start)
            if r["date"] <= yesterday
        ]
        # The window ends on the newest complete day loaded (the transfer can lag a day or two).
        end = max((r["date"] for r in day_rows), default=None)
        start = prev_start = prev_end = None
        totals: list[TotalOut] = []
        days_out: list[DayOut] = []
        prev_days: list[DayOut] = []
        camps: list[CampaignOut] = []
        groups: list[EntityOut] = []
        keywords: list[EntityOut] = []
        terms: list[TermOut] = []
        terms_total, wasted, compared = 0, None, False
        if end is not None:
            start = end - timedelta(days=days - 1)
            prev_end = start - timedelta(days=1)
            prev_start = start - timedelta(days=days)
            compared = ga.loaded_days(day_rows, prev_start, prev_end) == days
            totals = [TotalOut(**vars(t)) for t in ga.totals(day_rows, start, end, prev_start, prev_end)]
            days_out = [DayOut(**vars(d)) for d in ga.daily(day_rows, start, end)]
            prev_days = [DayOut(**vars(d)) for d in ga.daily(day_rows, prev_start, prev_end)]
            camps = [
                CampaignOut(**vars(c))
                for c in ga.campaigns(
                    reader.google_ads(b.slug, "campaigns", start, end, prev_start), compared
                )
            ]
            groups = [
                EntityOut(**vars(e))
                for e in ga.entities(
                    reader.google_ads(b.slug, "ad_groups", start, end, prev_start),
                    "ad_group_id",
                    "name",
                    compared,
                )
            ]
            keywords = [
                EntityOut(**vars(e))
                for e in ga.entities(
                    reader.google_ads(b.slug, "keywords", start, end, prev_start),
                    "keyword_id",
                    "keyword",
                    compared,
                )
            ]
            all_terms = ga.terms(reader.google_ads(b.slug, "terms", start, end, start), 10**6)
            terms_total, wasted = len(all_terms), ga.wasted_spend(all_terms)
            terms = [TermOut(**vars(t)) for t in all_terms[:TERMS_SHOWN]]
        fetched = max((r["fetched_at"] for r in day_rows if r.get("fetched_at")), default=None)
        out.append(
            BrandAdsOut(
                brand_id=str(b.id),
                brand=b.slug,
                name=b.name,
                currency=next((r["currency"] for r in day_rows if r.get("currency")), None),
                start=start,
                end=end,
                previous_start=prev_start,
                previous_end=prev_end,
                compared=compared,
                totals=totals,
                daily=days_out,
                previous_daily=prev_days,
                campaigns=camps,
                ad_groups=groups,
                keywords=keywords,
                terms=terms,
                terms_total=terms_total,
                wasted_spend=wasted,
                source="google_ads_bq_transfer (CampaignBasicStats, SearchQueryStats)",
                fetched_at=fetched,
                data_status=data_status(fetched, now),
            )
        )
    return GoogleAdsOut(
        days=days,
        brands=out,
        note=(
            "Google Ads, from its daily BigQuery Data Transfer, in the account currency. Conversions and "
            "conversion value are what Google Ads attributes to its own ads, so ROAS here is Ads-reported, "
            "not Shopify revenue. The period ends on the newest complete day and is compared with the same "
            "number of days before it only when every one of those days is loaded. Wasted spend is search "
            "terms with spend and no conversions in the period that are not already negatives. Read-only: "
            "nothing here changes the ad account."
        ),
    )
