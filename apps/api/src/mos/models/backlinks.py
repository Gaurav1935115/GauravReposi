"""Backlink Intelligence: per-brand settings, weekly checks, and what each check found.

Data comes from DataForSEO's Backlinks API (live). Each check stores a snapshot: the profile of the
brand and each competitor, the brand's live and recently lost referring domains, its anchors, and the
link gap (sites linking to competitors but not to the brand). A few thousand rows per brand per week,
so Postgres; every row carries brand_id and run_id.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin


class BacklinkSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "backlink_settings"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), unique=True)
    competitors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)  # [{name, domain}]
    monthly_budget_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal(10))
    weekly: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class BacklinkRun(IdMixin, TimestampMixin, Base):
    __tablename__ = "backlink_runs"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    trigger: Mapped[str] = mapped_column(String(16))  # schedule | manual
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | done | failed | stopped
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned: Mapped[int] = mapped_column(Integer, default=0)  # API calls
    done: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal(0))
    message: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class BacklinkProfile(IdMixin, Base):
    """Summary of one domain (the brand or a competitor) at one check."""

    __tablename__ = "backlink_profiles"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("backlink_runs.id", ondelete="CASCADE"), index=True)
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    target: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(100))
    is_brand: Mapped[bool] = mapped_column(Boolean, default=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rank: Mapped[int | None] = mapped_column(Integer)
    backlinks: Mapped[int | None] = mapped_column(Integer)
    referring_domains: Mapped[int | None] = mapped_column(Integer)
    referring_domains_nofollow: Mapped[int | None] = mapped_column(Integer)
    referring_main_domains: Mapped[int | None] = mapped_column(Integer)
    broken_backlinks: Mapped[int | None] = mapped_column(Integer)
    spam_score: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)


class BacklinkDomain(IdMixin, Base):
    """A site linking to the brand (live) or one that stopped linking (lost), at one check."""

    __tablename__ = "backlink_domains"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("backlink_runs.id", ondelete="CASCADE"), index=True)
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    domain: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(8))  # live | lost
    rank: Mapped[int | None] = mapped_column(Integer)
    backlinks: Mapped[int | None] = mapped_column(Integer)
    nofollow: Mapped[int | None] = mapped_column(Integer)
    sponsored: Mapped[int | None] = mapped_column(Integer)
    spam_score: Mapped[int | None] = mapped_column(Integer)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lost_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BacklinkAnchor(IdMixin, Base):
    __tablename__ = "backlink_anchors"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("backlink_runs.id", ondelete="CASCADE"), index=True)
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    anchor: Mapped[str] = mapped_column(Text)
    backlinks: Mapped[int | None] = mapped_column(Integer)
    referring_domains: Mapped[int | None] = mapped_column(Integer)
    nofollow: Mapped[int | None] = mapped_column(Integer)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BacklinkGap(IdMixin, Base):
    """A site linking to one or more competitors but not to the brand, at one check."""

    __tablename__ = "backlink_gaps"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("backlink_runs.id", ondelete="CASCADE"), index=True)
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    domain: Mapped[str] = mapped_column(String(255))
    competitors: Mapped[list[str]] = mapped_column(JSONB, default=list)
    competitor_count: Mapped[int] = mapped_column(Integer, default=0)
    domain_rank: Mapped[int | None] = mapped_column(Integer)  # the linking site's own rank (0-1000)
    spam_score: Mapped[int | None] = mapped_column(Integer)
    backlinks: Mapped[int] = mapped_column(Integer, default=0)  # links to competitors, summed
    nofollow: Mapped[int] = mapped_column(Integer, default=0)
    sponsored: Mapped[int] = mapped_column(Integer, default=0)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
