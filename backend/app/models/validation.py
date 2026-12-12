from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import Audited, TenantScoped, Timestamps, UUIDPk, Versioned

RECORD_STATUSES = ("draft", "in_review", "approved", "rejected", "superseded", "obsolete")


# ------------------------------------------------------------------ GxP assessment
class AssessmentTemplate(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    """Configurable questionnaire + scoring rules (no hardcoded classification logic)."""

    __tablename__ = "assessment_templates"
    __table_args__ = (UniqueConstraint("tenant_id", "key", "template_version"),)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    template_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)  # draft | active | retired
    questions: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    scoring: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class GxPAssessment(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "gxp_assessments"
    __table_args__ = (UniqueConstraint("tenant_id", "assessment_code"),)
    assessment_code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    system_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("gxp_systems.id"), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    template_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("assessment_templates.id"), nullable=False)
    template_snapshot: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    answers: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    result: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ------------------------------------------------------------------ Quality risk management
class RiskMethodology(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    """Configurable scoring model.

    method_type:
      * ``product``  – score = product of dimension values (classic FMEA RPN = S x O x D)
      * ``sum``      – score = sum of dimension values
      * ``matrix``   – level looked up from ``matrix[dim1_value][dim2_value]``
    ``levels`` maps score ranges to risk levels for product/sum methods.
    """

    __tablename__ = "risk_methodologies"
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    method_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    method_type: Mapped[str] = mapped_column(String(16), nullable=False)
    dimensions: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    levels: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    matrix: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    acceptance_rule: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)  # e.g. {"max_acceptable_level": "medium"}
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)


class RiskAssessment(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "risk_assessments"
    __table_args__ = (UniqueConstraint("tenant_id", "assessment_code"),)
    assessment_code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    assessment_type: Mapped[str] = mapped_column(String(32), default="system_risk", nullable=False)  # system_risk | fmea | functional | dira
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("gxp_systems.id"))
    methodology_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("risk_methodologies.id"), nullable=False)
    methodology_snapshot: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    scope: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RiskItem(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "risk_items"
    __table_args__ = (UniqueConstraint("assessment_id", "risk_code"),)
    assessment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    risk_code: Mapped[str] = mapped_column(String(32), nullable=False)
    process_step: Mapped[str | None] = mapped_column(String(300))
    hazard: Mapped[str] = mapped_column(Text, nullable=False)  # failure mode / hazard
    effect: Mapped[str | None] = mapped_column(Text)
    cause: Mapped[str | None] = mapped_column(Text)
    initial_scores: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    initial_score: Mapped[int | None] = mapped_column(Integer)
    initial_level: Mapped[str | None] = mapped_column(String(16))
    controls: Mapped[str | None] = mapped_column(Text)
    control_type: Mapped[str | None] = mapped_column(String(32))  # procedural | technical | testing | design
    residual_scores: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    residual_score: Mapped[int | None] = mapped_column(Integer)
    residual_level: Mapped[str | None] = mapped_column(String(16))
    acceptance_status: Mapped[str] = mapped_column(String(24), default="open", nullable=False)  # open | mitigation_required | accepted | rejected
    acceptance_rationale: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_generations.id"))


# ------------------------------------------------------------------ Requirements
SPEC_TYPES = ("URS", "FRS", "SRS", "CS", "DS", "TR")
REQ_CATEGORIES = ("functional", "data_integrity", "security", "regulatory", "performance", "interface", "operational", "technical", "business")


class Requirement(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "requirements"
    __table_args__ = (UniqueConstraint("project_id", "req_code"),)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False, index=True)
    req_code: Mapped[str] = mapped_column(String(32), nullable=False)
    spec_type: Mapped[str] = mapped_column(String(8), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="functional", nullable=False)
    criticality: Mapped[str] = mapped_column(String(8), default="medium", nullable=False)  # high | medium | low
    gxp_impact: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    risk_level: Mapped[str | None] = mapped_column(String(16))
    acceptance_criteria: Mapped[str | None] = mapped_column(Text)
    regulatory_reference: Mapped[str | None] = mapped_column(String(200))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("requirements.id"))
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_generations.id"))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RecordVersion(UUIDPk, TenantScoped, Base):
    """Immutable snapshot of a versioned business record at each committed version."""

    __tablename__ = "record_versions"
    __table_args__ = (UniqueConstraint("entity_type", "entity_id", "version"),)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    change_reason: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# ------------------------------------------------------------------ Traceability
TRACE_ENTITY_TYPES = ("gxp_assessment", "requirement", "risk_item", "test_case", "test_execution", "deviation", "document")


class TraceLink(UUIDPk, TenantScoped, Audited, Base):
    __tablename__ = "trace_links"
    __table_args__ = (UniqueConstraint("source_type", "source_id", "target_type", "target_id"),)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"), index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    link_type: Mapped[str] = mapped_column(String(32), default="traces_to", nullable=False)  # derives | mitigates | verifies | raised_from | documents
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# ------------------------------------------------------------------ Test management
TEST_TYPES = ("IQ", "OQ", "PQ", "functional", "configuration", "security", "integration", "regression", "exploratory", "UAT")
TEST_APPROACHES = ("scripted", "unscripted", "exploratory", "csa_risk_based")


class TestCase(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "test_cases"
    __table_args__ = (UniqueConstraint("project_id", "test_code"),)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False, index=True)
    test_code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    test_type: Mapped[str] = mapped_column(String(16), nullable=False)
    approach: Mapped[str] = mapped_column(String(16), default="scripted", nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    preconditions: Mapped[str | None] = mapped_column(Text)
    steps: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # [{n, instruction, expected}]
    acceptance_criteria: Mapped[str | None] = mapped_column(Text)
    risk_level: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_generations.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


EXECUTION_STATUSES = ("in_progress", "executed", "in_review", "reviewed", "rejected", "voided")


class TestExecution(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "test_executions"
    __table_args__ = (UniqueConstraint("test_case_id", "run_number"),)
    test_case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("test_cases.id"), nullable=False, index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False, index=True)
    test_case_version: Mapped[int] = mapped_column(Integer, nullable=False)
    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    environment: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16), default="in_progress", nullable=False)
    result: Mapped[str | None] = mapped_column(String(24))  # pass | fail | pass_with_deviation
    executed_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_comment: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)


class TestStepResult(UUIDPk, TenantScoped, Audited, Base):
    __tablename__ = "test_step_results"
    __table_args__ = (UniqueConstraint("execution_id", "step_number"),)
    execution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("test_executions.id", ondelete="CASCADE"), nullable=False, index=True)
    step_number: Mapped[int] = mapped_column(Integer, nullable=False)
    instruction: Mapped[str] = mapped_column(Text, nullable=False)
    expected_result: Mapped[str] = mapped_column(Text, nullable=False)
    actual_result: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(8))  # pass | fail | na
    executed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deviation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("deviations.id"))


class Deviation(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    """Phase 2 scope: raise and track deviations from test execution.

    Investigation / CAPA workflow (Open → Investigation → Action Plan → Implementation →
    Effectiveness Check → QA Closure) is Phase 3 and NOT yet implemented.
    """

    __tablename__ = "deviations"
    __table_args__ = (UniqueConstraint("tenant_id", "deviation_code"),)
    deviation_code: Mapped[str] = mapped_column(String(32), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="minor", nullable=False)  # critical | major | minor
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False)
    identified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    identified_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    impact_assessment: Mapped[str | None] = mapped_column(Text)
    root_cause: Mapped[str | None] = mapped_column(Text)
