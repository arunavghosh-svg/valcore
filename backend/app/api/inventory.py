"""GxP System Inventory and Validation Project Management."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select

from app.api.deps import Ctx, check_version, get_or_404, require
from app.models import (
    Document,
    GxPAssessment,
    GxPSystem,
    Project,
    ProjectTemplate,
    Requirement,
    RiskAssessment,
    Site,
    SystemRelationship,
    TestCase,
    TestExecution,
    WorkflowInstance,
)
from app.models.inventory import GAMP_CATEGORIES, HOSTING, PROJECT_STATUSES, PROJECT_TRANSITIONS, SYSTEM_TYPES, VALIDATION_STATUSES, VALIDATION_STRATEGIES
from app.services.audit import record_event
from app.services.common import bad_request, conflict, history, next_code, snapshot, to_dict

router = APIRouter(tags=["inventory & projects"])

IMPACT = ("high", "medium", "low", "none", "tbd")


def _site_guard(ctx: Ctx, site_id):
    if not ctx.principal.can_access_site(site_id):
        raise HTTPException(403, "Record belongs to a site outside your role scope")
    if site_id:
        get_or_404(ctx.db, Site, site_id, ctx.tenant_id, "Site")


def _site_filter(ctx: Ctx, q, col):
    if ctx.principal.site_ids is not None:
        q = q.where(or_(col.is_(None), col.in_(ctx.principal.site_ids)))
    return q


# ---------------------------------------------------------------- systems
class SystemIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    site_id: uuid.UUID | None = None
    system_type: str = "application"
    gamp_category: str = "na"
    manufacturer: str | None = None
    supplier: str | None = None
    software_version: str | None = None
    hardware_version: str | None = None
    description: str | None = None
    intended_use: str | None = None
    business_process: str | None = None
    department: str | None = None
    gxp_relevant: str = "tbd"
    impact_type: str = "tbd"
    patient_safety_impact: str = "tbd"
    product_quality_impact: str = "tbd"
    data_integrity_impact: str = "tbd"
    criticality: str = "tbd"
    has_electronic_records: bool = False
    has_electronic_signatures: bool = False
    hosting_model: str = "on_premise"
    infrastructure_dependencies: str | None = None
    system_owner_id: uuid.UUID | None = None
    process_owner_id: uuid.UUID | None = None
    validation_status: str = "not_assessed"
    last_validated_on: date | None = None
    next_periodic_review: date | None = None
    asset_tag: str | None = None
    calibration_due: date | None = None
    attributes: dict = {}

    @field_validator("system_type")
    @classmethod
    def _st(cls, v):
        if v not in SYSTEM_TYPES:
            raise ValueError(f"must be one of {SYSTEM_TYPES}")
        return v

    @field_validator("gamp_category")
    @classmethod
    def _gc(cls, v):
        if v not in GAMP_CATEGORIES:
            raise ValueError(f"must be one of {GAMP_CATEGORIES}")
        return v

    @field_validator("patient_safety_impact", "product_quality_impact", "data_integrity_impact", "criticality")
    @classmethod
    def _imp(cls, v):
        if v not in IMPACT:
            raise ValueError(f"must be one of {IMPACT}")
        return v

    @field_validator("validation_status")
    @classmethod
    def _vs(cls, v):
        if v not in VALIDATION_STATUSES:
            raise ValueError(f"must be one of {VALIDATION_STATUSES}")
        return v

    @field_validator("hosting_model")
    @classmethod
    def _h(cls, v):
        if v not in HOSTING:
            raise ValueError(f"must be one of {HOSTING}")
        return v

    @field_validator("gxp_relevant")
    @classmethod
    def _g(cls, v):
        if v not in ("yes", "no", "tbd"):
            raise ValueError("must be yes, no or tbd")
        return v

    @field_validator("impact_type")
    @classmethod
    def _it(cls, v):
        if v not in ("direct", "indirect", "none", "tbd"):
            raise ValueError("must be direct, indirect, none or tbd")
        return v


class SystemUpdateIn(SystemIn):
    name: str | None = None  # type: ignore[assignment]
    expected_version: int | None = None
    change_reason: str | None = None


@router.get("/systems")
def list_systems(
    q: str | None = None, system_type: str | None = None, validation_status: str | None = None, gxp_relevant: str | None = None,
    site_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("system.read")),
):
    stmt = select(GxPSystem).where(GxPSystem.tenant_id == ctx.tenant_id)
    stmt = _site_filter(ctx, stmt, GxPSystem.site_id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(GxPSystem.name.ilike(like), GxPSystem.system_code.ilike(like), GxPSystem.supplier.ilike(like)))
    for col, val in ((GxPSystem.system_type, system_type), (GxPSystem.validation_status, validation_status), (GxPSystem.gxp_relevant, gxp_relevant), (GxPSystem.site_id, site_id)):
        if val:
            stmt = stmt.where(col == val)
    return [to_dict(s) for s in ctx.db.scalars(stmt.order_by(GxPSystem.system_code))]


@router.post("/systems", status_code=201)
def create_system(body: SystemIn, ctx: Ctx = Depends(require("system.write"))):
    _site_guard(ctx, body.site_id)
    prefix = "EQ" if body.system_type in ("equipment", "instrument", "facility", "utility") else "SYS"
    s = GxPSystem(id=uuid.uuid4(), tenant_id=ctx.tenant_id, system_code=next_code(ctx.db, ctx.tenant_id, f"system:{prefix}", prefix), **body.model_dump())
    ctx.db.add(s)
    ctx.db.flush()
    snapshot(ctx.db, s, "gxp_system", "Created", ctx.user_id)
    return to_dict(s)


@router.get("/systems/{system_id}")
def get_system(system_id: uuid.UUID, ctx: Ctx = Depends(require("system.read"))):
    s = get_or_404(ctx.db, GxPSystem, system_id, ctx.tenant_id, "System")
    _site_guard(ctx, s.site_id)
    rels = ctx.db.scalars(select(SystemRelationship).where(or_(SystemRelationship.source_id == s.id, SystemRelationship.target_id == s.id)))
    rel_out = []
    for r in rels:
        other_id = r.target_id if r.source_id == s.id else r.source_id
        other = ctx.db.get(GxPSystem, other_id)
        rel_out.append({**to_dict(r), "direction": "outgoing" if r.source_id == s.id else "incoming", "other": {"id": str(other.id), "system_code": other.system_code, "name": other.name, "system_type": other.system_type}})
    projects = [to_dict(p) for p in ctx.db.scalars(select(Project).where(Project.system_id == s.id))]
    assessments = [to_dict(a) for a in ctx.db.scalars(select(GxPAssessment).where(GxPAssessment.system_id == s.id).order_by(GxPAssessment.created_at.desc()))]
    return {**to_dict(s), "relationships": rel_out, "projects": projects, "assessments": assessments}


@router.patch("/systems/{system_id}")
def update_system(system_id: uuid.UUID, body: SystemUpdateIn, ctx: Ctx = Depends(require("system.write"))):
    s = get_or_404(ctx.db, GxPSystem, system_id, ctx.tenant_id, "System")
    _site_guard(ctx, s.site_id)
    check_version(s, body.expected_version)
    changes = body.model_dump(exclude_unset=True, exclude={"expected_version", "change_reason"})
    if "site_id" in changes:
        _site_guard(ctx, changes["site_id"])
    if s.validation_status == "validated" and not body.change_reason:
        raise bad_request("Changes to a validated system require a reason for change")
    for k, v in changes.items():
        setattr(s, k, v)
    s.version += 1
    ctx.db.info["change_reason"] = body.change_reason
    ctx.db.flush()
    snapshot(ctx.db, s, "gxp_system", body.change_reason, ctx.user_id)
    return to_dict(s)


@router.get("/systems/{system_id}/history")
def system_history(system_id: uuid.UUID, ctx: Ctx = Depends(require("system.read"))):
    get_or_404(ctx.db, GxPSystem, system_id, ctx.tenant_id, "System")
    return [to_dict(v) for v in history(ctx.db, "gxp_system", system_id)]


class RelationshipIn(BaseModel):
    target_id: uuid.UUID
    relationship_type: str
    description: str | None = None
    data_flow: str | None = None


@router.post("/systems/{system_id}/relationships", status_code=201)
def add_relationship(system_id: uuid.UUID, body: RelationshipIn, ctx: Ctx = Depends(require("system.write"))):
    if body.relationship_type not in ("interfaces_with", "depends_on", "hosted_on", "part_of", "controls"):
        raise bad_request("Invalid relationship type")
    src = get_or_404(ctx.db, GxPSystem, system_id, ctx.tenant_id, "System")
    tgt = get_or_404(ctx.db, GxPSystem, body.target_id, ctx.tenant_id, "Target system")
    if src.id == tgt.id:
        raise bad_request("A system cannot relate to itself")
    if ctx.db.scalar(select(SystemRelationship).where(SystemRelationship.source_id == src.id, SystemRelationship.target_id == tgt.id, SystemRelationship.relationship_type == body.relationship_type)):
        raise conflict("Relationship already exists")
    r = SystemRelationship(tenant_id=ctx.tenant_id, source_id=src.id, **body.model_dump())
    ctx.db.add(r)
    ctx.db.flush()
    return to_dict(r)


@router.delete("/systems/{system_id}/relationships/{rel_id}")
def delete_relationship(system_id: uuid.UUID, rel_id: uuid.UUID, reason: str = Query(..., min_length=5), ctx: Ctx = Depends(require("system.write"))):
    r = get_or_404(ctx.db, SystemRelationship, rel_id, ctx.tenant_id, "Relationship")
    if system_id not in (r.source_id, r.target_id):
        raise HTTPException(404, "Relationship not found")
    ctx.db.info["change_reason"] = reason
    ctx.db.delete(r)
    return {"ok": True}


# ---------------------------------------------------------------- projects
class ProjectIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    description: str | None = None
    site_id: uuid.UUID | None = None
    department: str | None = None
    business_process: str | None = None
    system_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    qa_rep_id: uuid.UUID | None = None
    validation_lead_id: uuid.UUID | None = None
    start_date: date | None = None
    target_end_date: date | None = None
    validation_strategy: str = "csv_traditional"
    gxp_classification: str | None = None
    criticality: str = "medium"
    template_id: uuid.UUID | None = None

    @field_validator("validation_strategy")
    @classmethod
    def _vs(cls, v):
        if v not in VALIDATION_STRATEGIES:
            raise ValueError(f"must be one of {VALIDATION_STRATEGIES}")
        return v

    @field_validator("criticality")
    @classmethod
    def _c(cls, v):
        if v not in ("high", "medium", "low"):
            raise ValueError("must be high, medium or low")
        return v


class ProjectUpdateIn(ProjectIn):
    name: str | None = None  # type: ignore[assignment]
    validation_strategy: str | None = None  # type: ignore[assignment]
    criticality: str | None = None  # type: ignore[assignment]
    expected_version: int | None = None
    change_reason: str | None = None


def _check_project_refs(ctx: Ctx, body):
    if body.start_date and body.target_end_date and body.target_end_date < body.start_date:
        raise bad_request("Target end date must be after the start date")
    if body.system_id:
        get_or_404(ctx.db, GxPSystem, body.system_id, ctx.tenant_id, "System")
    if body.template_id:
        get_or_404(ctx.db, ProjectTemplate, body.template_id, ctx.tenant_id, "Template")
    _site_guard(ctx, body.site_id)


@router.get("/projects")
def list_projects(status: str | None = None, q: str | None = None, ctx: Ctx = Depends(require("project.read"))):
    stmt = _site_filter(ctx, select(Project).where(Project.tenant_id == ctx.tenant_id), Project.site_id)
    if status:
        stmt = stmt.where(Project.lifecycle_status == status)
    if q:
        stmt = stmt.where(or_(Project.name.ilike(f"%{q}%"), Project.project_code.ilike(f"%{q}%")))
    out = []
    for p in ctx.db.scalars(stmt.order_by(Project.project_code)):
        d = to_dict(p)
        d["progress"] = project_progress(ctx, p.id)
        out.append(d)
    return out


def project_progress(ctx: Ctx, project_id: uuid.UUID) -> dict:
    db = ctx.db
    reqs = db.scalar(select(func.count()).where(Requirement.project_id == project_id, Requirement.status != "obsolete")) or 0
    reqs_ok = db.scalar(select(func.count()).where(Requirement.project_id == project_id, Requirement.status == "approved")) or 0
    tcs = db.scalar(select(func.count()).where(TestCase.project_id == project_id, TestCase.status != "obsolete")) or 0
    reviewed = db.scalar(select(func.count(func.distinct(TestExecution.test_case_id))).where(TestExecution.project_id == project_id, TestExecution.status == "reviewed")) or 0
    docs = db.scalar(select(func.count()).where(Document.project_id == project_id)) or 0
    docs_ok = db.scalar(select(func.count()).where(Document.project_id == project_id, Document.effective_version_id.is_not(None))) or 0
    parts = [(reqs_ok, reqs), (reviewed, tcs), (docs_ok, docs)]
    denom = sum(1 for _, t in parts if t)
    pct = round(100 * sum(a / t for a, t in parts if t) / denom, 1) if denom else 0.0
    return {"requirements": reqs, "requirements_approved": reqs_ok, "test_cases": tcs, "tests_reviewed": reviewed, "documents": docs, "documents_approved": docs_ok, "completion_pct": pct}


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, ctx: Ctx = Depends(require("project.write"))):
    _check_project_refs(ctx, body)
    data = body.model_dump()
    if body.template_id:
        tpl = ctx.db.get(ProjectTemplate, body.template_id)
        data["validation_strategy"] = tpl.validation_strategy
    p = Project(id=uuid.uuid4(), tenant_id=ctx.tenant_id, project_code=next_code(ctx.db, ctx.tenant_id, "project", "VP"), **data)
    ctx.db.add(p)
    ctx.db.flush()
    snapshot(ctx.db, p, "project", "Created", ctx.user_id)
    return to_dict(p)


@router.get("/projects/{project_id}")
def get_project(project_id: uuid.UUID, ctx: Ctx = Depends(require("project.read"))):
    p = get_or_404(ctx.db, Project, project_id, ctx.tenant_id, "Project")
    _site_guard(ctx, p.site_id)
    d = to_dict(p)
    d["progress"] = project_progress(ctx, p.id)
    d["allowed_transitions"] = list(PROJECT_TRANSITIONS.get(p.lifecycle_status, ()))
    d["system"] = to_dict(ctx.db.get(GxPSystem, p.system_id)) if p.system_id else None
    d["risk_assessments"] = [to_dict(r) for r in ctx.db.scalars(select(RiskAssessment).where(RiskAssessment.project_id == p.id))]
    d["assessments"] = [to_dict(a) for a in ctx.db.scalars(select(GxPAssessment).where(GxPAssessment.project_id == p.id))]
    d["active_workflows"] = [to_dict(w) for w in ctx.db.scalars(select(WorkflowInstance).where(WorkflowInstance.project_id == p.id, WorkflowInstance.status == "active"))]
    return d


@router.patch("/projects/{project_id}")
def update_project(project_id: uuid.UUID, body: ProjectUpdateIn, ctx: Ctx = Depends(require("project.write"))):
    p = get_or_404(ctx.db, Project, project_id, ctx.tenant_id, "Project")
    _site_guard(ctx, p.site_id)
    check_version(p, body.expected_version)
    if p.lifecycle_status in ("closed", "cancelled"):
        raise conflict(f"Project is {p.lifecycle_status}")
    _check_project_refs(ctx, body)
    for k, v in body.model_dump(exclude_unset=True, exclude={"expected_version", "change_reason"}).items():
        setattr(p, k, v)
    p.version += 1
    ctx.db.info["change_reason"] = body.change_reason
    ctx.db.flush()
    snapshot(ctx.db, p, "project", body.change_reason, ctx.user_id)
    return to_dict(p)


class TransitionIn(BaseModel):
    to_status: str
    reason: str | None = None


@router.post("/projects/{project_id}/transition")
def transition_project(project_id: uuid.UUID, body: TransitionIn, ctx: Ctx = Depends(require("project.write"))):
    p = get_or_404(ctx.db, Project, project_id, ctx.tenant_id, "Project")
    _site_guard(ctx, p.site_id)
    if body.to_status not in PROJECT_STATUSES:
        raise bad_request("Unknown lifecycle status")
    if body.to_status not in PROJECT_TRANSITIONS.get(p.lifecycle_status, ()):
        raise conflict(f"Transition {p.lifecycle_status} → {body.to_status} is not allowed")
    if body.to_status == "released":
        # Release gate: evidence-based, not a hardcoded approval — a signed VSR must exist.
        ok = ctx.db.scalar(select(Document).where(Document.project_id == p.id, Document.doc_type_key.in_(["VSR", "FVR"]), Document.effective_version_id.is_not(None)))
        if not ok:
            raise conflict("Release requires an approved Validation Summary/Final Validation Report for this project")
    if body.to_status in ("cancelled", "on_hold") and not body.reason:
        raise bad_request("A reason is required")
    old = p.lifecycle_status
    p.lifecycle_status = body.to_status
    p.version += 1
    ctx.db.info["change_reason"] = body.reason
    if body.to_status == "released" and p.system_id:
        sys = ctx.db.get(GxPSystem, p.system_id)
        sys.validation_status = "validated"
        sys.last_validated_on = date.today()
        sys.version += 1
    record_event(ctx.db, "project_transition", "projects", p.id, {"from": old, "to": body.to_status}, reason=body.reason)
    return to_dict(p)


@router.get("/project-templates")
def list_templates(ctx: Ctx = Depends(require("project.read"))):
    return [to_dict(t) for t in ctx.db.scalars(select(ProjectTemplate).where(ProjectTemplate.tenant_id == ctx.tenant_id).order_by(ProjectTemplate.name))]


class ProjectTemplateIn(BaseModel):
    name: str
    description: str | None = None
    validation_strategy: str
    deliverables: list[str] = []
    config: dict = {}


@router.post("/project-templates", status_code=201)
def create_template(body: ProjectTemplateIn, ctx: Ctx = Depends(require("config.manage"))):
    if body.validation_strategy not in VALIDATION_STRATEGIES:
        raise bad_request("Invalid validation strategy")
    t = ProjectTemplate(tenant_id=ctx.tenant_id, **body.model_dump())
    ctx.db.add(t)
    ctx.db.flush()
    return to_dict(t)
