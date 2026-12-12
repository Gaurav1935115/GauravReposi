"""Search Console performance API for the SEO page: totals, trend, queries, pages, countries, devices."""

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
from mos.metrics import search_console as sc
from mos.metrics.rankings import data_status
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand, IntegrationConnection

router = APIRouter(prefix="/api/v1/search-console", tags=["search-console"])

TOP_N = 50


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
    clicks: int | None
    impressions: int | None
    ctr: float | None
    position: float | None


class StatOut(BaseModel):
    key: str
    clicks: int
    impressions: int
    ctr: float | None
    position: float | None
    prev_clicks: int
    prev_impressions: int
    prev_position: float | None
    click_change: int
    position_change: float | None
    top_page: str | None = None
    queries: int | None = None


class BrandSearchOut(BaseModel):
    brand_id: str
    brand: str
    name: str
    property: str | None
    connected: bool
    start: dt.date | None
    end: dt.date | None
    previous_start: dt.date | None
    previous_end: dt.date | None
    totals: list[TotalOut]
    daily: list[DayOut]
    previous_daily: list[DayOut]
    queries: list[StatOut]
    pages: list[StatOut]
    opportunities: list[StatOut]
    opportunity_min_impressions: int
    countries: list[StatOut]
    devices: list[StatOut]
    source: str
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]


class SearchConsoleOut(BaseModel):
    days: int
    brands: list[BrandSearchOut]
    note: str


def _stats(items: list[sc.Stat]) -> list[StatOut]:
    return [StatOut(**vars(s)) for s in items]


@router.get("", response_model=SearchConsoleOut)
async def search_console(
    days: int = Query(28, ge=7, le=180),
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> SearchConsoleOut:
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
    threshold = sc.min_impressions(days)
    out: list[BrandSearchOut] = []
    for b in brands:
        conn = await db.scalar(
            select(IntegrationConnection).where(
                IntegrationConnection.brand_id == b.id,
                IntegrationConnection.integration_key == "search_console",
                IntegrationConnection.status != "disconnected",
            )
        )
        # Search Console data lags 2-3 days. The window ends on the newest complete day, so the comparison
        # with the previous period is like for like rather than against empty or partial recent days.
        rows = reader.brand_daily([b.slug], today - timedelta(days=2 * days + 14), today)
        with_data = [r for r in rows if r.get("search_impressions") is not None]
        fetched = max((r["search_fetched_at"] for r in with_data if r.get("search_fetched_at")), default=None)
        blank = BrandSearchOut(
            brand_id=str(b.id),
            brand=b.slug,
            name=b.name,
            property=conn.external_account_id if conn else None,
            connected=conn is not None,
            start=None,
            end=None,
            previous_start=None,
            previous_end=None,
            totals=[],
            daily=[],
            previous_daily=[],
            queries=[],
            pages=[],
            opportunities=[],
            opportunity_min_impressions=threshold,
            countries=[],
            devices=[],
            source="search_console_api (Google web search)",
            fetched_at=fetched,
            data_status=data_status(fetched, now),
        )
        end = sc.complete_through(rows)
        if end is None:
            out.append(blank)
            continue
        start = end - timedelta(days=days - 1)
        prev_end = start - timedelta(days=1)
        prev_start = start - timedelta(days=days)

        def breakdown(
            dimension: str,
            slug: str = b.slug,
            s0: dt.date = start,
            s1: dt.date = end,
            p0: dt.date = prev_start,
        ) -> list[sc.Stat]:
            return sc.stats(reader.search_breakdown(slug, dimension, s0, s1, p0))

        queries = breakdown("query")
        period = sc.totals(rows, start, end, prev_start, prev_end)
        out.append(
            blank.model_copy(
                update={
                    "start": start,
                    "end": end,
                    "previous_start": prev_start,
                    "previous_end": prev_end,
                    "totals": [TotalOut(**vars(t)) for t in period],
                    "daily": [DayOut(**vars(d)) for d in sc.daily(rows, start, end)],
                    # Same length as `daily`, so day i of each period lines up on the chart.
                    "previous_daily": [DayOut(**vars(d)) for d in sc.daily(rows, prev_start, prev_end)],
                    "queries": _stats(sc.top(queries, TOP_N)),
                    "pages": _stats(sc.top(breakdown("page"), TOP_N)),
                    "opportunities": _stats(sc.opportunities(queries, threshold, 25)),
                    "countries": _stats(sc.top(breakdown("country"), 15)),
                    "devices": _stats(breakdown("device")),
                }
            )
        )
    return SearchConsoleOut(
        days=days,
        brands=out,
        note="Google web search, from the Search Console API. Search Console dates are Pacific time and the "
        "newest 2-3 days are still being revised, so the period ends on the newest complete day and is "
        "compared with the same number of days before it. Totals include every search; the query and page "
        "tables list Google's top rows only (anonymised queries are never shown), so they add up to less. "
        "A query that showed two of your pages counts its impressions on each.",
    )
