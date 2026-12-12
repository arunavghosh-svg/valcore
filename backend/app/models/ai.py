from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import Audited, Timestamps, UUIDPk


class KnowledgeDocument(UUIDPk, Timestamps, Audited, Base):
    """Controlled, versioned source for retrieval (RAG).

    ``tenant_id`` NULL = platform-wide reference (e.g. regulatory reference summaries),
    readable by every tenant but writable only by platform administrators.
    Only ``status='approved'`` sources are retrieved for AI generation.
    """

    __tablename__ = "knowledge_documents"
    __table_args__ = (UniqueConstraint("tenant_id", "reference", "source_version"),)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    # regulation | guidance | standard | sop | policy | template | validation_document
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    authority: Mapped[str | None] = mapped_column(String(100))  # FDA, EMA/EC, ICH, ISPE, internal
    reference: Mapped[str] = mapped_column(String(200), nullable=False)  # e.g. "21 CFR 11.10(e)"
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="approved", nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date)
    url: Mapped[str | None] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content_note: Mapped[str | None] = mapped_column(Text)  # e.g. "paraphrased summary – consult the official text"
    linked_entity_type: Mapped[str | None] = mapped_column(String(32))
    linked_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class KnowledgeChunk(UUIDPk, Base):
    __tablename__ = "knowledge_chunks"
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list | None] = mapped_column(JSONB)  # optional; lexical BM25 used when absent


class AIGeneration(UUIDPk, Audited, Base):
    """Every AI interaction is recorded with full provenance and a human decision."""

    __tablename__ = "ai_generations"
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True, nullable=False)
    task: Mapped[str] = mapped_column(String(48), nullable=False)
    engine: Mapped[str] = mapped_column(String(16), nullable=False)  # llm | rules
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_key: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(16), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    input: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    sources: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    output_text: Mapped[str | None] = mapped_column(Text)
    output: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    citation_check: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    confidence_basis: Mapped[str | None] = mapped_column(Text)
    usage: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    # pending_review | accepted | partially_accepted | rejected | failed
    status: Mapped[str] = mapped_column(String(24), default="pending_review", nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_comment: Mapped[str | None] = mapped_column(Text)
    applied_records: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
