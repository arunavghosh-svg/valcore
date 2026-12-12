from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import Audited, TenantScoped, Timestamps, UUIDPk, Versioned

SYSTEM_TYPES = ("application", "infrastructure", "equipment", "instrument", "interface", "facility", "utility")
GAMP_CATEGORIES = ("1", "3", "4", "5", "na")
IMPACT_LEVELS = ("high", "medium", "low", "none", "tbd")
VALIDATION_STATUSES = ("not_assessed", "not_required", "planned", "in_validation", "validated", "requires_revalidation", "retired")
HOSTING = ("on_premise", "saas", "iaas", "paas", "hybrid", "standalone")


class GxPSystem(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "gxp_systems"
    __table_args__ = (UniqueConstraint("tenant_id", "system_code"),)

    system_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    site_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sites.id"))
    system_type: Mapped[str] = mapped_column(String(32), default="application", nullable=False)
    gamp_category: Mapped[str] = mapped_column(String(4), default="na", nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(String(200))
    supplier: Mapped[str | None] = mapped_column(String(200))
    software_version: Mapped[str | None] = mapped_column(String(100))
    hardware_version: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    intended_use: Mapped[str | None] = mapped_column(Text)
    business_process: Mapped[str | None] = mapped_column(String(200))
    department: Mapped[str | None] = mapped_column(String(200))
    gxp_relevant: Mapped[str] = mapped_column(String(8), default="tbd", nullable=False)  # yes | no | tbd
    impact_type: Mapped[str] = mapped_column(String(16), default="tbd", nullable=False)  # direct | indirect | none | tbd
    patient_safety_impact: Mapped[str] = mapped_column(String(8), default="tbd", nullable=False)
    product_quality_impact: Mapped[str] = mapped_column(String(8), default="tbd", nullable=False)
    data_integrity_impact: Mapped[str] = mapped_column(String(8), default="tbd", nullable=False)
    criticality: Mapped[str] = mapped_column(String(8), default="tbd", nullable=False)
    has_electronic_records: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_electronic_signatures: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    hosting_model: Mapped[str] = mapped_column(String(16), default="on_premise", nullable=False)
    infrastructure_dependencies: Mapped[str | None] = mapped_column(Text)
    system_owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    process_owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    validation_status: Mapped[str] = mapped_column(String(32), default="not_assessed", nullable=False)
    last_validated_on: Mapped[date | None] = mapped_column(Date)
    next_periodic_review: Mapped[date | None] = mapped_column(Date)
    # equipment-specific attributes (CQV workspace uses these; full CQV in Phase 4)
    asset_tag: Mapped[str | None] = mapped_column(String(64))
    calibration_due: Mapped[date | None] = mapped_column(Date)
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SystemRelationship(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    __tablename__ = "system_relationships"
    __table_args__ = (UniqueConstraint("source_id", "target_id", "relationship_type"),)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("gxp_systems.id", ondelete="CASCADE"), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("gxp_systems.id", ondelete="CASCADE"), nullable=False)
    # interfaces_with | depends_on | hosted_on | part_of | controls
    relationship_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    data_flow: Mapped[str | None] = mapped_column(String(200))


PROJECT_STATUSES = ("planning", "specification", "risk_assessment", "testing", "reporting", "released", "closed", "on_hold", "cancelled")
PROJECT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planning": ("specification", "on_hold", "cancelled"),
    "specification": ("risk_assessment", "planning", "on_hold", "cancelled"),
    "risk_assessment": ("testing", "specification", "on_hold", "cancelled"),
    "testing": ("reporting", "risk_assessment", "on_hold", "cancelled"),
    "reporting": ("released", "testing", "on_hold"),
    "released": ("closed",),
    "on_hold": ("planning", "specification", "risk_assessment", "testing", "reporting", "cancelled"),
    "closed": (),
    "cancelled": (),
}
VALIDATION_STRATEGIES = ("csv_traditional", "csa_risk_based", "cqv", "equipment_qualification", "process_validation", "cleaning_validation", "method_validation", "hybrid")


class ProjectTemplate(UUIDPk, TenantScoped, Timestamps, Audited, Base):
    __tablename__ = "project_templates"
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    validation_strategy: Mapped[str] = mapped_column(String(32), nullable=False)
    deliverables: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # list of document type keys
    config: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)


class Project(UUIDPk, TenantScoped, Timestamps, Versioned, Audited, Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("tenant_id", "project_code"),)

    project_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    site_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sites.id"))
    department: Mapped[str | None] = mapped_column(String(200))
    business_process: Mapped[str | None] = mapped_column(String(200))
    system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("gxp_systems.id"))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    qa_rep_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    validation_lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    start_date: Mapped[date | None] = mapped_column(Date)
    target_end_date: Mapped[date | None] = mapped_column(Date)
    validation_strategy: Mapped[str] = mapped_column(String(32), default="csv_traditional", nullable=False)
    gxp_classification: Mapped[str | None] = mapped_column(String(64))
    criticality: Mapped[str] = mapped_column(String(8), default="medium", nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(String(32), default="planning", nullable=False)
    template_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project_templates.id"))
