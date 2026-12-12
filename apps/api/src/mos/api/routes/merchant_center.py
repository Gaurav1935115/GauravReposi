"""Merchant Center API: feed health (product status, item issues) and Shopping clicks/impressions."""

from __future__ import annotations

import datetime as dt
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.metrics import merchant_center as mc
from mos.metrics.rankings import data_status
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand

router = APIRouter(prefix="/api/v1/merchant-center", tags=["merchant-center"])


class TotalOut(BaseModel):
    key: str
    label: str
    unit: str
    current: float | None
    previous: float | None
    change: float | None
    better: bool | None


class FeedOut(BaseModel):
    products: int
    offers: int
    in_stock: int
    by_status: dict[str, int]
    approval_rate: float | None
    snapshot_date: dt.date | None


class IssueOut(BaseModel):
    code: str
    servability: str
    description: str | None
    attribute: str | None
    documentation: str | None
    resolution: str | None
    products: int
    offers: int


class IssueProductOut(BaseModel):
    product_id: str
    offer_id: str | None
    title: str | None
    link: str | None
    status: str | None
    codes: list[str]
    disapproving: bool


class DayOut(BaseModel):
    date: dt.date
    clicks: int | None
    impressions: int | None


class OfferOut(BaseModel):
    offer_id: str
    title: str | None
    clicks: int
    impressions: int
    ctr: float | None
    prev_clicks: int
    prev_impressions: int
    click_change: int


class BrandMerchantOut(BaseModel):
    brand_id: str
    brand: str
    name: str
    feed: FeedOut | None
    issues: list[IssueOut]
    issue_products: list[IssueProductOut]
    start: dt.date | None
    end: dt.date | None
    previous_start: dt.date | None
    previous_end: dt.date | None
    totals: list[TotalOut]
    daily: list[DayOut]
    offers: list[OfferOut]
    source: str
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]


class MerchantCenterOut(BaseModel):
    days: int
    brands: list[BrandMerchantOut]
    note: str


@router.get("", response_model=MerchantCenterOut)
async def merchant_center(
    days: int = Query(28, ge=7, le=180),
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> MerchantCenterOut:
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
    today = now.date()
    out: list[BrandMerchantOut] = []
    for b in brands:
        wide_start = today - timedelta(days=2 * days + 7)
        status_rows = reader.merchant_center(b.slug, "status", today, today, today)
        feed = mc.feed_summary(status_rows) if status_rows else None
        day_rows = reader.merchant_center(b.slug, "daily", wide_start, today, wide_start)
        # Performance days arrive a day or two late; the window ends on the newest loaded day.
        end = max((r["date"] for r in day_rows), default=None)
        start = prev_start = prev_end = None
        totals: list[TotalOut] = []
        days_out: list[DayOut] = []
        offers: list[OfferOut] = []
        if end is not None:
            start = end - timedelta(days=days - 1)
            prev_end = start - timedelta(days=1)
            prev_start = start - timedelta(days=days)
            totals = [
                TotalOut(**vars(t)) for t in mc.shopping_totals(day_rows, start, end, prev_start, prev_end)
            ]
            days_out = [DayOut(**vars(d)) for d in mc.daily(day_rows, start, end)]
            offers = [
                OfferOut(**vars(o))
                for o in mc.offers(reader.merchant_center(b.slug, "offers", start, end, prev_start), 100)
            ]
        fetched = feed.fetched_at if feed else None
        out.append(
            BrandMerchantOut(
                brand_id=str(b.id),
                brand=b.slug,
                name=b.name,
                feed=None
                if feed is None
                else FeedOut(**{k: v for k, v in vars(feed).items() if k != "fetched_at"}),
                issues=[
                    IssueOut(**vars(i))
                    for i in mc.issues(reader.merchant_center(b.slug, "issues", today, today, today))
                ]
                if feed
                else [],
                issue_products=[
                    IssueProductOut(**r)
                    for r in reader.merchant_center(b.slug, "issue_products", today, today, today)
                ]
                if feed
                else [],
                start=start,
                end=end,
                previous_start=prev_start,
                previous_end=prev_end,
                totals=totals,
                daily=days_out,
                offers=offers,
                source="merchant_center_bq_transfer (Products and ProductPerformance)",
                fetched_at=fetched,
                data_status=data_status(fetched, now),
            )
        )
    return MerchantCenterOut(
        days=days,
        brands=out,
        note=(
            "Google Merchant Center, from its daily BigQuery export. Product status and issues are the "
            "newest daily snapshot; one Shopify variant can appear as several products (one per language "
            "and feed label). Shopping clicks and impressions cover free listings and Shopping ads; the "
            "period ends on the newest loaded day and is compared with the same number of days before it. "
            "Days not yet exported show as no data, never zero."
        ),
    )
