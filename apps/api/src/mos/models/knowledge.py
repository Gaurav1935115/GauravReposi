"""Knowledge Base entries: brand guidelines, policies, approved claims, glossary and competitor notes.

Each entry belongs to one brand. People write and approve entries; only approved entries may be used
by AI features. Every save keeps a version row, so what was approved, when and by whom can be traced.
Editing an approved entry sends it back to draft until someone approves it again.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from mos.models.base import Base, IdMixin, TimestampMixin

KB_TYPES = ("brand_guideline", "policy", "claim", "glossary", "competitor", "learning")
KB_STATUSES = ("draft", "approved", "archived")


class KbEntry(IdMixin, TimestampMixin, Base):
    __tablename__ = "kb_entries"
    brand_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("brands.id"), index=True)
    type: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KbEntryVersion(IdMixin, TimestampMixin, Base):
    """Append-only history: one row per save or status change."""

    __tablename__ = "kb_entry_versions"
    entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kb_entries.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16))
    changed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(Text)
