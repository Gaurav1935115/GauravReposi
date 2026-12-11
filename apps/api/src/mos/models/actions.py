"""Action Centre tables: recommendations with their evidence, comments, and decisions.

A recommendation is produced by a deterministic rule from warehouse rows. Its evidence holds the
numbers it rests on with source, period and data status, so every claim can be traced (CLAUDE.md
rule 1). Approval records a decision; Phase 1 has no executors, so nothing is changed externally.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin

STATUSES = ("open", "approved", "rejected", "done", "expired")
RISKS = ("low", "medium", "high")


class Recommendation(IdMixin, TimestampMixin, Base):
    __tablename__ = "recommendations"
    # One recommendation per rule, subject and period: re-running a rule updates, never duplicates.
    __table_args__ = (UniqueConstraint("brand_id", "dedupe_key"),)
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    rule_key: Mapped[str] = mapped_column(String(64), index=True)
    dedupe_key: Mapped[str] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text)  # deterministic text built from the evidence
    explanation: Mapped[str | None] = mapped_column(Text)  # optional AI wording of the same evidence
    explanation_model: Mapped[str | None] = mapped_column(String(64))
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    risk: Mapped[str] = mapped_column(String(8), default="low")
    priority: Mapped[int] = mapped_column(default=50)  # 0 = most urgent
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RecommendationComment(IdMixin, TimestampMixin, Base):
    __tablename__ = "recommendation_comments"
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recommendations.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
