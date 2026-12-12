"""AI Visibility: tracked prompts, per-brand settings, and each checked AI answer.

Answers come from AI assistants' APIs through DataForSEO (LLM Responses, web search on). They are
stored as received (untrusted text, shown escaped) with a deterministic reading: whether the brand is
named and cited, and which competitors are named. Small volume (prompts x engines per week), so Postgres.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin


class AiVisibilitySettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "ai_visibility_settings"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), unique=True)
    engines: Mapped[list[str]] = mapped_column(ARRAY(String(32)), default=list)
    models: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # engine -> model override
    country: Mapped[str] = mapped_column(String(2), default="US")
    brand_terms: Mapped[list[str]] = mapped_column(ARRAY(String(100)), default=list)
    competitors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    monthly_budget_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal(20))
    weekly: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class AiPrompt(IdMixin, TimestampMixin, Base):
    __tablename__ = "ai_prompts"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    text: Mapped[str] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class AiAnswerRun(IdMixin, TimestampMixin, Base):
    __tablename__ = "ai_answer_runs"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    trigger: Mapped[str] = mapped_column(String(16))  # schedule | manual
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | done | failed | stopped
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal(0))
    message: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class AiAnswer(IdMixin, TimestampMixin, Base):
    __tablename__ = "ai_answers"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_answer_runs.id", ondelete="CASCADE"), index=True)
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    prompt_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_prompts.id", ondelete="SET NULL"))
    prompt_text: Mapped[str] = mapped_column(String(500))
    engine: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(2))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    answer_text: Mapped[str | None] = mapped_column(Text)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    mentioned: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int | None] = mapped_column(Integer)
    cited: Mapped[bool] = mapped_column(Boolean, default=False)
    brands_in_order: Mapped[list[str]] = mapped_column(JSONB, default=list)
    competitors_cited: Mapped[list[str]] = mapped_column(JSONB, default=list)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal(0))
    error: Mapped[str | None] = mapped_column(Text)
