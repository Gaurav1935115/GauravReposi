"""Keyword rankings API: DataForSEO rank checks per brand, latest position and movement (warehouse)."""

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
from mos.metrics.rankings import data_status, keyword_ranks, summary
from mos.metrics.warehouse import MartReader, get_mart_reader
from mos.models import Brand, IntegrationConnection

router = APIRouter(prefix="/api/v1/rankings", tags=["rankings"])


class PointOut(BaseModel):
    date: dt.date
    rank: int | None


class KeywordOut(BaseModel):
    keyword: str
    country: str
    device: str
    date: dt.date
    rank: int | None
    depth: int
    url: str | None
    previous_date: dt.date | None
    previous_rank: int | None
    change: int | None
    movement: str
    best_rank: int | None
    competitors: list[str]
    history: list[PointOut]


class BrandRanksOut(BaseModel):
    brand_id: str
    brand: str
    name: str
    domain: str | None
    tracking: bool
    summary: dict[str, int]
    keywords: list[KeywordOut]
    source: str
    fetched_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]


class RankingsOut(BaseModel):
    start: dt.date
    end: dt.date
    brands: list[BrandRanksOut]
    note: str


@router.get("", response_model=RankingsOut)
async def rankings(
    days: int = Query(30, ge=1, le=180),
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    reader: MartReader = Depends(get_mart_reader),
) -> RankingsOut:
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
    end = now.date()
    start = end - timedelta(days=days - 1)
    out: list[BrandRanksOut] = []
    for b in brands:
        conn = await db.scalar(
            select(IntegrationConnection).where(
                IntegrationConnection.brand_id == b.id,
                IntegrationConnection.integration_key == "dataforseo",
                IntegrationConnection.status != "disconnected",
            )
        )
        domain = conn.external_account_id if conn else None
        rows = reader.keyword_ranks(b.slug, start, end)
        ranks = keyword_ranks(rows, domain)
        fetched = max((r["fetched_at"] for r in rows if r.get("fetched_at")), default=None)
        out.append(
            BrandRanksOut(
                brand_id=str(b.id),
                brand=b.slug,
                name=b.name,
                domain=domain,
                tracking=conn is not None,
                summary=summary(ranks),
                keywords=[
                    KeywordOut(
                        **{k: v for k, v in vars(r).items() if k != "history"},
                        history=[PointOut(date=d, rank=x) for d, x in r.history],
                    )
                    for r in ranks
                ],
                source="dataforseo_serp (Google organic, live SERP)",
                fetched_at=fetched,
                data_status=data_status(fetched, now),
            )
        )
    return RankingsOut(
        start=start,
        end=end,
        brands=out,
        note="Positions are Google organic results for the keyword's country and device, checked once a day. "
        '"Not in top N" means the domain wasn\'t in the first N results that day. The warehouse refreshes '
        "hourly, so a new check can take up to an hour to appear.",
    )
