"""Order reconciliation API: Shopify orders vs GA4 purchases vs Google Ads conversions (read-only)."""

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
from mos.metrics import reconciliation as rc
from mos.metrics.rankings import data_status
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand

router = APIRouter(prefix="/api/v1/reconciliation", tags=["reconciliation"])
BRAND_TZ = ZoneInfo("Asia/Kolkata")
BRAND_CURRENCY = {"matrix": "INR", "etravelsim": "USD"}  # matches dbt var brand_base_currency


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
    shopify_orders: int | None
    ga4_purchases: int | None
    matched_orders: int | None
    ad_conversions: float | None
    shopify_revenue: float | None
    ga4_revenue: float | None
    ad_conversions_value: float | None


class SalesChannelOut(BaseModel):
    key: str
    label: str
    orders: int
    revenue: float
    share: float | None
    matched: int
    tracked_rate: float | None
    missed: int
    ga4_only: int
    prev_orders: int | None
    prev_tracked_rate: float | None


class Ga4ChannelOut(BaseModel):
    key: str
    paid: bool
    purchases: int
    matched: int
    shopify_revenue: float
    ga4_revenue: float
    prev_purchases: int | None


class BrandReconOut(BaseModel):
    brand_id: str
    brand: str
    name: str
    currency: str | None
    start: dt.date | None
    end: dt.date | None
    previous_start: dt.date | None
    previous_end: dt.date | None
    compared: bool
    shopify_from: dt.date | None  # first day with Shopify orders in the warehouse
    totals: list[TotalOut]
    daily: list[DayOut]
    sales_channels: list[SalesChannelOut]
    ga4_channels: list[Ga4ChannelOut]
    unconverted_orders: int
    source: str
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]


class ReconciliationOut(BaseModel):
    days: int
    brands: list[BrandReconOut]
    note: str


def _continuous_from(days: set[dt.date], end: dt.date | None) -> dt.date | None:
    """First day of the unbroken run of Shopify days ending at `end` (a stray older order, e.g. an
    edited one picked up by an incremental sync, does not count as history)."""
    if end is None or end not in days:
        return min(days, default=None)
    d = end
    while d - timedelta(days=1) in days:
        d -= timedelta(days=1)
    return d


@router.get("", response_model=ReconciliationOut)
async def reconciliation(
    days: int = Query(28, ge=7, le=180),
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> ReconciliationOut:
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
    yesterday = now.astimezone(BRAND_TZ).date() - timedelta(days=1)
    out: list[BrandReconOut] = []
    for b in brands:
        wide = yesterday - timedelta(days=2 * days + 7)
        daily = [
            r for r in reader.reconciliation(b.slug, "daily", wide, yesterday, wide) if r["date"] <= yesterday
        ]
        # GA4's export trails Shopify by a day: end on the newest day both have.
        shop_days = {r["date"] for r in daily if (r.get("shopify_orders") or 0) > 0}
        ga4_days = {r["date"] for r in daily if (r.get("ga4_purchases") or 0) > 0}
        end = max(shop_days & ga4_days, default=None)
        all_ads = reader.reconciliation(b.slug, "ads", wide, yesterday, wide)
        last_ad = max((r["date"] for r in all_ads), default=None)
        if end is not None and last_ad is not None and end - timedelta(days=3) <= last_ad < end:
            end = last_ad  # the Ads transfer lags a day or two: end where all three sources have data
        start = prev_start = prev_end = None
        totals: list[TotalOut] = []
        days_out: list[DayOut] = []
        sales: list[SalesChannelOut] = []
        ga4ch: list[Ga4ChannelOut] = []
        compared, unconverted = False, 0
        if end is not None:
            start = end - timedelta(days=days - 1)
            prev_end = start - timedelta(days=1)
            prev_start = start - timedelta(days=days)
            compared = sum(1 for d in shop_days if prev_start <= d <= prev_end) == days
            ads = [r for r in all_ads if prev_start <= r["date"] <= end]
            channels = rc.ga4_channels(
                reader.reconciliation(b.slug, "ga4_channels", start, end, prev_start), compared
            )
            paid_now = float(sum(c.purchases for c in channels if c.paid))
            paid_prev = float(sum(c.prev_purchases or 0 for c in channels if c.paid)) if compared else None
            totals = [
                TotalOut(**vars(t))
                for t in rc.totals(
                    daily, ads, (paid_now, paid_prev), start, end, prev_start, prev_end, compared
                )
            ]
            days_out = [DayOut(**vars(d)) for d in rc.series(daily, ads, start, end)]
            sales = [
                SalesChannelOut(**vars(s))
                for s in rc.sales_channels(
                    reader.reconciliation(b.slug, "sales_channels", start, end, prev_start), compared
                )
            ]
            ga4ch = [Ga4ChannelOut(**vars(c)) for c in channels]
            unconverted = int(
                sum(r.get("orders_unconverted") or 0 for r in daily if start <= r["date"] <= end)
            )
        # Freshness is the staler of the two sources: the comparison is only as current as both.
        latest = [
            max((r[k] for r in daily if r.get(k)), default=None)
            for k in ("shopify_fetched_at", "ga4_fetched_at")
        ]
        fetched = None if None in latest else min(t for t in latest if t is not None)
        out.append(
            BrandReconOut(
                brand_id=str(b.id),
                brand=b.slug,
                name=b.name,
                currency=BRAND_CURRENCY.get(b.slug),
                start=start,
                end=end,
                previous_start=prev_start,
                previous_end=prev_end,
                compared=compared,
                shopify_from=_continuous_from(shop_days, end),
                totals=totals,
                daily=days_out,
                sales_channels=sales,
                ga4_channels=ga4ch,
                unconverted_orders=unconverted,
                source="shopify + ga4_bq_export purchases (matched by order id) + google_ads_bq_transfer",
                fetched_at=fetched,
                data_status=data_status(fetched, now),
            )
        )
    return ReconciliationOut(
        days=days,
        brands=out,
        note=(
            "Shopify is the record of sales. GA4 purchases are matched to Shopify orders by order id, so "
            "'tracked' means GA4 recorded that exact order; orders from other sales channels (apps, point "
            "of sale, resellers) usually never reach GA4. Google Ads conversions are what Ads attributes to "
            "its own clicks with its own conversion actions and model, so they are compared with GA4's "
            "paid channels, not matched to orders. Revenue is in the brand currency (ECB rate for other "
            "Shopify currencies). The period ends on the newest day both Shopify and GA4 have loaded."
        ),
    )
