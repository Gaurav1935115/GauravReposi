"""Competitor Intelligence: per-brand settings, weekly checks, and what each check found.

Data comes from DataForSEO Labs (Google, live): each check stores the search footprint of the brand and
each tracked competitor in one market (one run per market), suggested competitors (domains sharing
the most keywords), and two keyword
lists: the gap (competitor on page one, brand not ranking) and keywords where a competitor outranks the
brand. A few thousand rows per brand per week, so Postgres; every row carries brand_id and run_id.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin


class CompetitorSettings(IdMixin, TimestampMixin, Base):
    """Brand-wide settings: which markets are checked, the monthly budget and the weekly schedule.

    Competitors, topic words and language are per market (CompetitorMarket). The brand-level columns
    below predate that and are only a fallback for a market that has no saved settings yet.
    """

    __tablename__ = "competitor_settings"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), unique=True)
    competitors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)  # legacy fallback
    location_name: Mapped[str] = mapped_column(String(80), default="United States")  # = markets[0]
    # Entries checked, in order: "Germany" (default language) or "Switzerland|fr" (analysis.target_key).
    markets: Mapped[list[str]] = mapped_column(JSONB, default=list)
    language_code: Mapped[str] = mapped_column(String(8), default="en")  # legacy
    topic_words: Mapped[list[str]] = mapped_column(JSONB, default=list)  # legacy fallback
    monthly_budget_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal(10))
    weekly: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class CompetitorMarket(IdMixin, TimestampMixin, Base):
    """Settings for one market in one search language (a brand can check a market in several languages):
    its own competitors and topic words.

    Kept when the entry is removed from the brand's list, so adding it back restores them.
    """

    __tablename__ = "competitor_markets"
    __table_args__ = (
        UniqueConstraint(
            "brand_id", "market", "language_code", name="uq_competitor_markets_brand_market_lang"
        ),
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    market: Mapped[str] = mapped_column(String(80))
    language_code: Mapped[str] = mapped_column(String(8))
    competitors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)  # [{name, domain}]
    topic_words: Mapped[list[str]] = mapped_column(JSONB, default=list)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class CompetitorRun(IdMixin, TimestampMixin, Base):
    __tablename__ = "competitor_runs"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    trigger: Mapped[str] = mapped_column(String(16))  # schedule | manual
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | done | failed | stopped
    location_name: Mapped[str | None] = mapped_column(String(80))
    language_code: Mapped[str | None] = mapped_column(String(8))  # search language used
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned: Mapped[int] = mapped_column(Integer, default=0)  # API calls
    done: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal(0))
    message: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class CompetitorSnapshot(IdMixin, Base):
    """Search footprint of one domain (the brand or a competitor) at one check."""

    __tablename__ = "competitor_snapshots"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("competitor_runs.id", ondelete="CASCADE"), index=True
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    domain: Mapped[str] = mapped_column(String(200))
    is_brand: Mapped[bool] = mapped_column(Boolean, default=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    keywords: Mapped[int | None] = mapped_column(Integer)
    etv: Mapped[float | None] = mapped_column(Float)  # estimated monthly organic visits
    top3: Mapped[int | None] = mapped_column(Integer)
    top10: Mapped[int | None] = mapped_column(Integer)
    pos_11_20: Mapped[int | None] = mapped_column(Integer)
    traffic_value: Mapped[float | None] = mapped_column(Float)  # what that traffic would cost in ads, USD
    is_new: Mapped[int | None] = mapped_column(Integer)
    is_up: Mapped[int | None] = mapped_column(Integer)
    is_down: Mapped[int | None] = mapped_column(Integer)
    is_lost: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)


class CompetitorSuggestion(IdMixin, Base):
    """A domain sharing many keywords with the brand that isn't tracked yet, at one check."""

    __tablename__ = "competitor_suggestions"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("competitor_runs.id", ondelete="CASCADE"), index=True
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    domain: Mapped[str] = mapped_column(String(200))
    shared_keywords: Mapped[int] = mapped_column(Integer, default=0)
    avg_position: Mapped[float | None] = mapped_column(Float)
    keywords: Mapped[int] = mapped_column(Integer, default=0)
    etv: Mapped[float] = mapped_column(Float, default=0.0)


class CompetitorKeyword(IdMixin, Base):
    """A keyword from the gap (kind "gap") or one where a competitor outranks the brand ("behind")."""

    __tablename__ = "competitor_keywords"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("competitor_runs.id", ondelete="CASCADE"), index=True
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # gap | behind
    keyword: Mapped[str] = mapped_column(Text)
    search_volume: Mapped[int | None] = mapped_column(Integer)
    cpc: Mapped[float | None] = mapped_column(Float)
    difficulty: Mapped[int | None] = mapped_column(Integer)
    intent: Mapped[str | None] = mapped_column(String(32))
    our_position: Mapped[int | None] = mapped_column(Integer)
    our_url: Mapped[str | None] = mapped_column(Text)
    competitors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)  # [{name, position, url}]
    competitor_count: Mapped[int] = mapped_column(Integer, default=0)
    best_position: Mapped[int | None] = mapped_column(Integer)
