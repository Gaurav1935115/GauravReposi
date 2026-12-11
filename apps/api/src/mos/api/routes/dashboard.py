"""Executive Dashboard API: KPIs per brand from the warehouse mart, with source and freshness."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.db import get_session
from mos.metrics.periods import PERIOD_KEYS, PeriodKey, period_range
from mos.metrics.summary import daily, summarise
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


class KpiOut(BaseModel):
    key: str
    label: str
    unit: str
    value: Decimal | None
    previous: Decimal | None
    change: Decimal | None
    days_covered: int
    days_in_period: int
    previous_days_covered: int
    source: str
    fetched_at: datetime | None
    data_status: str
    higher_is_better: bool = True


class DayOut(BaseModel):
    date: date
    orders: int | None
    net_revenue: Decimal | None
    ad_cost: Decimal | None
    sessions: int | None
    revenue_complete: bool | None


class BrandSummaryOut(BaseModel):
    brand_id: str
    brand: str
    name: str
    currency: str
    kpis: list[KpiOut]
    days: list[DayOut]
    revenue_incomplete_days: int


class SummaryOut(BaseModel):
    period: str
    start: date
    end: date
    compare_start: date
    compare_end: date
    brands: list[BrandSummaryOut]
    note: str


def _today(tz: str) -> date:
    return datetime.now(ZoneInfo(tz)).date()


@router.get("/summary", response_model=SummaryOut)
async def summary(
    period: str = Query("last_7"),
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> SummaryOut:
    if period not in PERIOD_KEYS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"period must be one of {', '.join(PERIOD_KEYS)}"
        )
    key: PeriodKey = period  # narrowed by the membership check above
    ids = {b for b in principal.brands() if principal.can("dashboard.view", b)}
    if brand_id is not None:
        require_brand_permission(principal, "dashboard.view", brand_id)
        ids = {brand_id}
    if not ids:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing permission dashboard.view")
    brands = (
        await db.scalars(select(Brand).where(Brand.id.in_(ids), Brand.active).order_by(Brand.name))
    ).all()
    # All brands report in IST today; use the first brand's timezone for the shared calendar.
    tz = brands[0].timezone if brands else "Asia/Kolkata"
    cur, prev = period_range(key, _today(tz))
    rows = reader.brand_daily([b.slug for b in brands], prev.start, cur.end)
    now = datetime.now(UTC)
    out: list[BrandSummaryOut] = []
    for b in brands:
        mine: list[dict[str, Any]] = [r for r in rows if r["brand"] == b.slug]
        kpis = summarise(mine, cur, prev, now)
        out.append(
            BrandSummaryOut(
                brand_id=str(b.id),
                brand=b.slug,
                name=b.name,
                currency=b.base_currency,
                kpis=[
                    KpiOut(
                        key=k.key,
                        label=k.label,
                        unit=k.unit,
                        value=k.value,
                        previous=k.previous,
                        change=k.change,
                        days_covered=k.days_covered,
                        previous_days_covered=k.previous_days_covered,
                        days_in_period=k.days_in_period,
                        source=k.source,
                        fetched_at=k.fetched_at,
                        data_status=k.status,
                        higher_is_better=k.higher_is_better,
                    )
                    for k in kpis
                ],
                days=[DayOut(**d) for d in daily(mine, cur)],
                revenue_incomplete_days=sum(
                    1
                    for r in mine
                    if cur.start <= r["date"] <= cur.end and r.get("revenue_complete") is False
                ),
            )
        )
    return SummaryOut(
        period=key,
        start=cur.start,
        end=cur.end,
        compare_start=prev.start,
        compare_end=prev.end,
        brands=out,
        note="Periods end yesterday: GA4 and Google Ads data arrive about a day late. Brands are shown "
        "separately because they report in different currencies.",
    )
