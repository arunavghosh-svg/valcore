from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import Audited, TenantScoped, Timestamps, UUIDPk, Versioned


# ------------------------------------------------------------------ Controlled documents
class DocumentType(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    __tablename__ = "document_types"
    __table_args__ = (UniqueConstraint("tenant_id", "key"),)
    key: Mapped[str] = mapped_column(String(32), nullable=False)  # VMP, VP, URS, IQ, VSR ...
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    numbering_pattern: Mapped[str] = mapped_column(String(64), default="{prefix}-{key}-{seq:04d}", nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), default="VAL", nullable=False)
    generator: Mapped[str | None] = mapped_column(String(32))  # data-driven section generator key
    review_period_months: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class DocumentTemplate(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    __tablename__ = "document_templates"
    __table_args__ = (UniqueConstraint("tenant_id", "doc_type_key", "template_version"),)
    doc_type_key: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    template_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)  # Markdown with {{placeholders}}
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)


DOC_STATUSES = ("draft", "in_review", "approved", "effective", "superseded", "obsolete")


class Document(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("tenant_id", "doc_number"),)
    doc_number: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    doc_type_key: Mapped[str] = mapped_column(String(32), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"), index=True)
    system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("gxp_systems.id"))
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    effective_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    effective_date: Mapped[date | None] = mapped_column(Date)
    review_due: Mapped[date | None] = mapped_column(Date)


class DocumentVersion(UUIDPk, TenantScoped, Audited, Base):
    """One revision of a document. Once ``locked`` the content can never change
    (enforced by a database trigger); a new revision creates a new row."""

    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "major", "minor"),)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False, index=True)
    major: Mapped[int] = mapped_column(Integer, nullable=False)
    minor: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    change_summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    template_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("document_templates.id"))
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_generations.id"))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def label(self) -> str:
        return f"{self.major}.{self.minor}"


# ------------------------------------------------------------------ Workflow engine
class WorkflowDefinition(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    """Configurable approval route.

    ``steps``: ``[{"order": 1, "name": "Technical review", "meaning": "reviewer",
    "roles": ["validation_manager"], "min_approvals": 1,
    "condition": {"field": "criticality", "op": "in", "value": ["high"]}}]``
    Steps with the same ``order`` run in parallel. ``condition`` (optional) is evaluated
    against the target record; when false the step is skipped.

    Resolution picks the most specific active definition: project > site > doc type > default.
    """

    __tablename__ = "workflow_definitions"
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    doc_type_key: Mapped[str | None] = mapped_column(String(32))
    site_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sites.id"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    steps: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    definition_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    due_days: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class WorkflowInstance(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    __tablename__ = "workflow_instances"
    definition_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workflow_definitions.id"), nullable=False)
    definition_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    entity_version: Mapped[str] = mapped_column(String(32), nullable=False)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)  # active | completed | rejected | cancelled
    current_order: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    started_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[date | None] = mapped_column(Date)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)


class WorkflowTask(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    __tablename__ = "workflow_tasks"
    instance_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workflow_instances.id", ondelete="CASCADE"), nullable=False, index=True)
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    step_name: Mapped[str] = mapped_column(String(200), nullable=False)
    meaning: Mapped[str] = mapped_column(String(32), nullable=False)
    allowed_roles: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    min_approvals: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="waiting", nullable=False)  # waiting | pending | approved | rejected | skipped | cancelled
    completed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comment: Mapped[str | None] = mapped_column(Text)
    signature_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    due_date: Mapped[date | None] = mapped_column(Date)


class ElectronicSignature(UUIDPk, TenantScoped, Base):
    """Immutable signature record (runtime role: INSERT/SELECT only).

    Links signer identity, meaning, timestamp and the SHA-256 of the signed record
    content (21 CFR 11.50 / 11.70; EU Annex 11 §14)."""

    __tablename__ = "electronic_signatures"
    signer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    signer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    signer_email: Mapped[str] = mapped_column(String(320), nullable=False)
    meaning: Mapped[str] = mapped_column(String(32), nullable=False)
    meaning_text: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)  # approved | rejected
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    entity_version: Mapped[str] = mapped_column(String(32), nullable=False)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    workflow_task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    auth_method: Mapped[str] = mapped_column(String(32), nullable=False)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    signature_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    extra: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
