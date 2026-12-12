"""Opportunity queue: ranked organic growth opportunities per brand, rebuilt from stored data by a daily
refresh (or Refresh now), with each one's status kept across refreshes. Every row carries brand_id."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin


class Opportunity(IdMixin, TimestampMixin, Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        UniqueConstraint("brand_id", "kind", "market", "key", name="uq_opportunities_identity"),
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    kind: Mapped[str] = mapped_column(
        String(24)
    )  # search_near_miss | competitor_gap | ai_answer_gap | link_gap
    market: Mapped[str] = mapped_column(String(100), default="")  # "" = all markets
    key: Mapped[str] = mapped_column(String(500))
    title: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    est_visits: Mapped[float | None] = mapped_column(Float)  # ESTIMATE, extra visits a month
    demand: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[float | None] = mapped_column(Float)
    effort: Mapped[str] = mapped_column(String(8))
    priority: Mapped[str] = mapped_column(String(8))
    score: Mapped[float] = mapped_column(Float, default=0.0)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    source: Mapped[str] = mapped_column(String(64))
    # open | snoozed | dismissed | done | resolved (no longer in the data) ; briefed = a brief was created
    status: Mapped[str] = mapped_column(String(12), default="open")
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_piece_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("content_pieces.id", ondelete="SET NULL")
    )
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class OpportunityRefresh(IdMixin, Base):
    """One rebuild of a brand's queue: when, and what each source gave (count, or why it gave nothing)."""

    __tablename__ = "opportunity_refreshes"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    trigger: Mapped[str] = mapped_column(String(16))  # schedule | manual
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sources: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict
    )  # kind -> {count, status, note, as_of}
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
