"""Creative Studio: responsive search ad copy, written from approved sources and approved by people.

The AI writes headlines and descriptions from the brand's approved Knowledge Base entries, Shopify
product facts and the account's own best-performing ad assets; `sources` keeps exactly what it was
given. Deterministic checks (Google's length limits, facts, policy basics) block approval. Nothing here
writes to Google Ads: approved copy is exported as a file for a person to upload (Ads Editor), paused.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin

AD_COPY_STATUSES = ("new", "draft_ready", "approved", "rejected")


class AdCopySet(IdMixin, TimestampMixin, Base):
    __tablename__ = "ad_copy_sets"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    keyword: Mapped[str] = mapped_column(String(200))
    final_url: Mapped[str | None] = mapped_column(String(2048))
    # Where the ad would go: taken from the ad library when the set starts from an existing ad group.
    campaign_name: Mapped[str | None] = mapped_column(String(300))
    ad_group_id: Mapped[str | None] = mapped_column(String(32))
    ad_group_name: Mapped[str | None] = mapped_column(String(300))
    language: Mapped[str] = mapped_column(String(16), default="en")
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)
    job: Mapped[str | None] = mapped_column(String(16))
    job_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # {"headlines": [str], "descriptions": [str], "path1": str, "path2": str}
    copy: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    checks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    sources: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ai_cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal(0))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdCopyVersion(IdMixin, TimestampMixin, Base):
    """Append-only history: one row per generated or edited copy and per decision."""

    __tablename__ = "ad_copy_versions"
    set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ad_copy_sets.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    copy: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    checks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))  # None = AI generation
    note: Mapped[str | None] = mapped_column(Text)
