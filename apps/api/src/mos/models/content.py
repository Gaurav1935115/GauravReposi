"""Content Studio articles: a brief, then a draft, checked and approved by people.

The AI writes from the brand's approved Knowledge Base entries and Shopify product facts; `sources`
keeps exactly what it was given, so every number in an approved draft can be traced. Nothing here is
published anywhere: approval marks the article ready for a person to publish.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin

CONTENT_STATUSES = ("new", "brief_ready", "draft_ready", "approved", "rejected")
CONTENT_JOBS = ("brief", "draft")


class ContentPiece(IdMixin, TimestampMixin, Base):
    __tablename__ = "content_pieces"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    target_keyword: Mapped[str] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(16), default="en")
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)
    # Generation running in the worker ("brief" or "draft"), when it started, and why the last one failed.
    job: Mapped[str | None] = mapped_column(String(16))
    job_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    brief: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    checks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    sources: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ai_cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal(0))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContentPieceVersion(IdMixin, TimestampMixin, Base):
    """Append-only history: one row per generated or edited brief/draft and per decision."""

    __tablename__ = "content_piece_versions"
    piece_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("content_pieces.id", ondelete="CASCADE"), index=True
    )
    revision: Mapped[int] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    brief: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    checks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))  # None = AI generation
    note: Mapped[str | None] = mapped_column(Text)
