"""Administration: users, roles, sites, configuration, audit trail, platform tenants."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select

from app.api.deps import Ctx, get_ctx, get_or_404, require
from app.core.db import new_session
from app.core.permissions import DEFAULT_SIGNATURE_MEANINGS, PERMISSIONS
from app.core.security import hash_password, password_policy_errors, utcnow
from app.models import (
    AssessmentTemplate,
    AuditEvent,
    DocumentTemplate,
    DocumentType,
    RiskMethodology,
    Role,
    Site,
    Tenant,
    User,
    UserRole,
    UserSession,
    WorkflowDefinition,
)
from app.services.audit import record_event, verify_chain
from app.services.common import bad_request, conflict, to_dict
from app.services.provisioning import provision_tenant
from app.services.risk import validate_methodology
from app.services.workflow import validate_steps

router = APIRouter(tags=["administration"])


def _user_dict(u: User) -> dict:
    d = to_dict(u, exclude=("password_hash", "mfa_secret"))
    d["roles"] = [{"assignment_id": str(ra.id), "role_key": ra.role.key, "role_name": ra.role.name, "site_id": str(ra.site_id) if ra.site_id else None} for ra in u.role_assignments]
    return d


# ---------------------------------------------------------------- users
@router.get("/admin/users")
def list_users(ctx: Ctx = Depends(require("users.manage"))):
    return [_user_dict(u) for u in ctx.db.scalars(select(User).where(User.tenant_id == ctx.tenant_id).order_by(User.full_name))]


@router.get("/users/directory")
def user_directory(ctx: Ctx = Depends(get_ctx)):
    """Minimal list for pickers (owner, reviewer...)."""
    return [{"id": str(u.id), "full_name": u.full_name, "email": u.email, "roles": [ra.role.key for ra in u.role_assignments]} for u in ctx.db.scalars(select(User).where(User.tenant_id == ctx.tenant_id, User.is_active.is_(True)).order_by(User.full_name))]


class RoleAssignIn(BaseModel):
    role_key: str
    site_id: uuid.UUID | None = None


class UserIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    job_title: str | None = None
    password: str
    roles: list[RoleAssignIn] = []


def _assign_roles(ctx: Ctx, user: User, roles: list[RoleAssignIn]):
    for ra in list(user.role_assignments):
        ctx.db.delete(ra)
    ctx.db.flush()
    for r in roles:
        role = ctx.db.scalar(select(Role).where(Role.tenant_id == ctx.tenant_id, Role.key == r.role_key))
        if role is None:
            raise bad_request(f"Unknown role '{r.role_key}'")
        if r.site_id:
            get_or_404(ctx.db, Site, r.site_id, ctx.tenant_id)
        # Site administrators may only grant roles scoped to their own sites
        if ctx.principal.site_ids is not None and (r.site_id is None or r.site_id not in ctx.principal.site_ids):
            raise HTTPException(403, "You can only assign roles within your site scope")
        if not set(role.permissions) <= ctx.principal.permissions:
            raise HTTPException(403, f"You cannot grant role '{role.key}' with permissions you do not hold")
        ctx.db.add(UserRole(tenant_id=ctx.tenant_id, user_id=user.id, role_id=role.id, site_id=r.site_id))
    ctx.db.flush()
    ctx.db.refresh(user)


@router.post("/admin/users", status_code=201)
def create_user(body: UserIn, ctx: Ctx = Depends(require("users.manage"))):
    errs = password_policy_errors(body.password)
    if errs:
        raise bad_request("Password " + "; ".join(errs))
    if ctx.db.scalar(select(User).where(User.tenant_id == ctx.tenant_id, User.email == body.email.lower())):
        raise conflict("A user with this e-mail already exists")
    u = User(id=uuid.uuid4(), tenant_id=ctx.tenant_id, email=body.email.lower(), full_name=body.full_name, job_title=body.job_title, password_hash=hash_password(body.password), password_changed_at=utcnow())
    ctx.db.add(u)
    ctx.db.flush()
    _assign_roles(ctx, u, body.roles)
    return _user_dict(u)


class UserUpdateIn(BaseModel):
    full_name: str | None = None
    job_title: str | None = None
    is_active: bool | None = None
    roles: list[RoleAssignIn] | None = None
    reset_password: str | None = None
    unlock: bool = False


@router.patch("/admin/users/{user_id}")
def update_user(user_id: uuid.UUID, body: UserUpdateIn, ctx: Ctx = Depends(require("users.manage"))):
    u = get_or_404(ctx.db, User, user_id, ctx.tenant_id, "User")
    if u.id == ctx.user_id and body.is_active is False:
        raise bad_request("You cannot deactivate your own account")
    for f in ("full_name", "job_title", "is_active"):
        v = getattr(body, f)
        if v is not None:
            setattr(u, f, v)
    if body.is_active is False:
        for s in ctx.db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))):
            s.revoked_at = utcnow()
    if body.reset_password:
        errs = password_policy_errors(body.reset_password)
        if errs:
            raise bad_request("Password " + "; ".join(errs))
        u.password_hash = hash_password(body.reset_password)
        u.password_changed_at = utcnow()
        record_event(ctx.db, "password_reset_by_admin", "users", u.id, {})
    if body.unlock:
        u.failed_logins, u.locked_until = 0, None
    if body.roles is not None:
        if u.id == ctx.user_id:
            raise bad_request("You cannot change your own role assignments")
        _assign_roles(ctx, u, body.roles)
    return _user_dict(u)


# ---------------------------------------------------------------- roles
@router.get("/admin/permissions")
def permissions(ctx: Ctx = Depends(get_ctx)):
    return [{"key": k, "description": v} for k, v in PERMISSIONS.items()]


@router.get("/admin/roles")
def list_roles(ctx: Ctx = Depends(get_ctx)):
    return [to_dict(r) for r in ctx.db.scalars(select(Role).where(Role.tenant_id == ctx.tenant_id).order_by(Role.name))]


class RoleIn(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{2,63}$")
    name: str
    description: str | None = None
    permissions: list[str]


@router.post("/admin/roles", status_code=201)
def create_role(body: RoleIn, ctx: Ctx = Depends(require("roles.manage"))):
    unknown = set(body.permissions) - set(PERMISSIONS)
    if unknown:
        raise bad_request(f"Unknown permissions: {sorted(unknown)}")
    if ctx.db.scalar(select(Role).where(Role.tenant_id == ctx.tenant_id, Role.key == body.key)):
        raise conflict("Role key already exists")
    r = Role(tenant_id=ctx.tenant_id, key=body.key, name=body.name, description=body.description, permissions=sorted(set(body.permissions)))
    ctx.db.add(r)
    ctx.db.flush()
    return to_dict(r)


class RoleUpdateIn(BaseModel):
    name: str | None = None
    description: str | None = None
    permissions: list[str] | None = None


@router.patch("/admin/roles/{role_id}")
def update_role(role_id: uuid.UUID, body: RoleUpdateIn, ctx: Ctx = Depends(require("roles.manage"))):
    r = get_or_404(ctx.db, Role, role_id, ctx.tenant_id, "Role")
    if body.permissions is not None:
        unknown = set(body.permissions) - set(PERMISSIONS)
        if unknown:
            raise bad_request(f"Unknown permissions: {sorted(unknown)}")
        if r.key == "org_admin" and not {"roles.manage", "users.manage"} <= set(body.permissions):
            raise bad_request("The Organisation Administrator role must retain roles.manage and users.manage")
        r.permissions = sorted(set(body.permissions))
    if body.name:
        r.name = body.name
    if body.description is not None:
        r.description = body.description
    return to_dict(r)


# ---------------------------------------------------------------- sites
@router.get("/sites")
def list_sites(ctx: Ctx = Depends(get_ctx)):
    return [to_dict(s) for s in ctx.db.scalars(select(Site).where(Site.tenant_id == ctx.tenant_id).order_by(Site.code))]


class SiteIn(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str
    site_type: str = "manufacturing"
    address: str | None = None


@router.post("/sites", status_code=201)
def create_site(body: SiteIn, ctx: Ctx = Depends(require("sites.manage"))):
    if ctx.principal.site_ids is not None:
        raise HTTPException(403, "Only organisation-wide administrators can create sites")
    if ctx.db.scalar(select(Site).where(Site.tenant_id == ctx.tenant_id, Site.code == body.code)):
        raise conflict("Site code already exists")
    s = Site(tenant_id=ctx.tenant_id, **body.model_dump())
    ctx.db.add(s)
    ctx.db.flush()
    return to_dict(s)


# ---------------------------------------------------------------- tenant settings
@router.get("/admin/settings")
def get_settings_(ctx: Ctx = Depends(get_ctx)):
    t = ctx.db.get(Tenant, ctx.tenant_id)
    st = dict(t.settings or {})
    st["signature_meanings"] = {**DEFAULT_SIGNATURE_MEANINGS, **(st.get("signature_meanings") or {})}
    return {"name": t.name, "slug": t.slug, "settings": st}


class SettingsIn(BaseModel):
    sod_author_cannot_approve: bool | None = None
    sod_distinct_signers: bool | None = None
    data_retention_years: int | None = Field(default=None, ge=1, le=100)
    signature_meanings: dict[str, str] | None = None


@router.put("/admin/settings")
def put_settings(body: SettingsIn, ctx: Ctx = Depends(require("tenant.admin"))):
    t = ctx.db.get(Tenant, ctx.tenant_id)
    st = dict(t.settings or {})
    before = dict(st)
    for k, v in body.model_dump(exclude_none=True).items():
        if k == "signature_meanings":
            unknown = set(v) - set(DEFAULT_SIGNATURE_MEANINGS)
            if unknown:
                raise bad_request(f"Unknown signature meanings: {sorted(unknown)}")
        st[k] = v
    t.settings = st
    record_event(ctx.db, "tenant_settings_changed", "tenants", t.id, {"before": before, "after": st})
    return {"settings": st}


# ---------------------------------------------------------------- configuration
@router.get("/config/document-types")
def doc_types(ctx: Ctx = Depends(get_ctx)):
    return [to_dict(d) for d in ctx.db.scalars(select(DocumentType).where(DocumentType.tenant_id == ctx.tenant_id).order_by(DocumentType.key))]


@router.get("/config/document-templates")
def doc_templates(ctx: Ctx = Depends(get_ctx)):
    return [to_dict(d) for d in ctx.db.scalars(select(DocumentTemplate).where(DocumentTemplate.tenant_id == ctx.tenant_id).order_by(DocumentTemplate.doc_type_key, DocumentTemplate.template_version))]


class TemplateIn(BaseModel):
    doc_type_key: str
    name: str
    body: str = Field(min_length=20)


@router.post("/config/document-templates", status_code=201)
def new_template_version(body: TemplateIn, ctx: Ctx = Depends(require("config.manage"))):
    """Templates are versioned: a new version retires the previous active one."""
    if not ctx.db.scalar(select(DocumentType).where(DocumentType.tenant_id == ctx.tenant_id, DocumentType.key == body.doc_type_key)):
        raise bad_request("Unknown document type")
    latest = ctx.db.scalar(select(func.max(DocumentTemplate.template_version)).where(DocumentTemplate.tenant_id == ctx.tenant_id, DocumentTemplate.doc_type_key == body.doc_type_key)) or 0
    for t in ctx.db.scalars(select(DocumentTemplate).where(DocumentTemplate.tenant_id == ctx.tenant_id, DocumentTemplate.doc_type_key == body.doc_type_key, DocumentTemplate.status == "active")):
        t.status = "retired"
    t = DocumentTemplate(tenant_id=ctx.tenant_id, doc_type_key=body.doc_type_key, name=body.name, body=body.body, template_version=latest + 1)
    ctx.db.add(t)
    ctx.db.flush()
    return to_dict(t)


@router.get("/config/workflows")
def list_workflows(ctx: Ctx = Depends(get_ctx)):
    return [to_dict(w) for w in ctx.db.scalars(select(WorkflowDefinition).where(WorkflowDefinition.tenant_id == ctx.tenant_id).order_by(WorkflowDefinition.entity_type, WorkflowDefinition.name))]


class WorkflowIn(BaseModel):
    name: str
    entity_type: str
    doc_type_key: str | None = None
    site_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    steps: list[dict]
    due_days: int = Field(default=10, ge=1, le=365)


@router.post("/config/workflows", status_code=201)
def create_workflow(body: WorkflowIn, ctx: Ctx = Depends(require("workflow.manage"))):
    from app.services.workflow import ADAPTERS

    if body.entity_type not in ADAPTERS:
        raise bad_request(f"entity_type must be one of {sorted(ADAPTERS)}")
    validate_steps(body.steps)
    roles = {r.key for r in ctx.db.scalars(select(Role).where(Role.tenant_id == ctx.tenant_id))}
    for s in body.steps:
        bad = set(s["roles"]) - roles
        if bad:
            raise bad_request(f"Unknown roles in step '{s['name']}': {sorted(bad)}")
    w = WorkflowDefinition(tenant_id=ctx.tenant_id, **body.model_dump())
    ctx.db.add(w)
    ctx.db.flush()
    return to_dict(w)


class WorkflowUpdateIn(BaseModel):
    steps: list[dict] | None = None
    is_active: bool | None = None
    due_days: int | None = None


@router.patch("/config/workflows/{wf_id}")
def update_workflow(wf_id: uuid.UUID, body: WorkflowUpdateIn, ctx: Ctx = Depends(require("workflow.manage"))):
    """Running instances keep their definition snapshot; changes apply to new submissions."""
    w = get_or_404(ctx.db, WorkflowDefinition, wf_id, ctx.tenant_id, "Workflow")
    if body.steps is not None:
        validate_steps(body.steps)
        w.steps = body.steps
        w.definition_version += 1
    if body.is_active is not None:
        w.is_active = body.is_active
    if body.due_days is not None:
        w.due_days = body.due_days
    return to_dict(w)


@router.get("/config/assessment-templates")
def assessment_templates(ctx: Ctx = Depends(get_ctx)):
    return [to_dict(t) for t in ctx.db.scalars(select(AssessmentTemplate).where(AssessmentTemplate.tenant_id == ctx.tenant_id).order_by(AssessmentTemplate.key, AssessmentTemplate.template_version))]


@router.get("/config/risk-methodologies")
def risk_methodologies(ctx: Ctx = Depends(get_ctx)):
    return [to_dict(m) for m in ctx.db.scalars(select(RiskMethodology).where(RiskMethodology.tenant_id == ctx.tenant_id).order_by(RiskMethodology.name))]


class MethodologyIn(BaseModel):
    name: str
    description: str | None = None
    method_type: str
    dimensions: list[dict]
    levels: list[dict] = []
    matrix: dict = {}
    acceptance_rule: dict = {"max_acceptable_level": "low"}


@router.post("/config/risk-methodologies", status_code=201)
def create_methodology(body: MethodologyIn, ctx: Ctx = Depends(require("config.manage"))):
    validate_methodology(body.method_type, body.dimensions, body.levels, body.matrix)
    m = RiskMethodology(tenant_id=ctx.tenant_id, **body.model_dump())
    ctx.db.add(m)
    ctx.db.flush()
    return to_dict(m)


# ---------------------------------------------------------------- audit trail
@router.get("/audit")
def audit_trail(
    entity_type: str | None = None, entity_id: str | None = None, user_id: uuid.UUID | None = None, action: str | None = None,
    limit: int = Query(100, le=1000), offset: int = 0, ctx: Ctx = Depends(require("audit.read")),
):
    q = select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant_id)
    if entity_type:
        q = q.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        q = q.where(AuditEvent.entity_id == entity_id)
    if user_id:
        q = q.where(AuditEvent.user_id == user_id)
    if action:
        q = q.where(AuditEvent.action == action)
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    rows = ctx.db.scalars(q.order_by(AuditEvent.seq.desc()).limit(limit).offset(offset))
    return {"total": total, "items": [to_dict(e) for e in rows]}


@router.get("/audit/verify")
def audit_verify(ctx: Ctx = Depends(require("audit.read"))):
    return verify_chain(ctx.db, ctx.tenant_id)


# ---------------------------------------------------------------- platform (SaaS super admin)
class TenantIn(BaseModel):
    name: str
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,62}$")
    admin_email: EmailStr
    admin_name: str
    admin_password: str


@router.post("/platform/tenants", status_code=201)
def create_tenant(body: TenantIn, ctx: Ctx = Depends(get_ctx)):
    if not ctx.principal.user.is_super_admin:
        raise HTTPException(403, "SaaS Super Administrator only")
    errs = password_policy_errors(body.admin_password)
    if errs:
        raise bad_request("Password " + "; ".join(errs))
    db = new_session(user_id=ctx.user_id, user_name=ctx.principal.user.full_name)
    try:
        if db.scalar(select(Tenant).where(Tenant.slug == body.slug)):
            raise conflict("Organisation slug already in use")
        tenant, admin = provision_tenant(db, name=body.name, slug=body.slug, admin_email=body.admin_email, admin_name=body.admin_name, admin_password=body.admin_password)
        record_event(db, "tenant_provisioned", "tenants", tenant.id, {"by_platform_admin": str(ctx.user_id)}, tenant_id=tenant.id)
        db.commit()
        return {"id": str(tenant.id), "slug": tenant.slug, "admin_user_id": str(admin.id)}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/platform/tenants")
def list_tenants(ctx: Ctx = Depends(get_ctx)):
    if not ctx.principal.user.is_super_admin:
        raise HTTPException(403, "SaaS Super Administrator only")
    return [{"id": str(t.id), "name": t.name, "slug": t.slug, "status": t.status} for t in ctx.db.scalars(select(Tenant).order_by(Tenant.name))]
