"""GxP assessments, quality risk management, requirements and traceability."""
from __future__ import annotations

import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Ctx, check_version, get_or_404, require
from app.core.security import utcnow
from app.models import (
    AssessmentTemplate,
    GxPAssessment,
    GxPSystem,
    Project,
    Requirement,
    RiskAssessment,
    RiskItem,
    RiskMethodology,
    TraceLink,
)
from app.models.validation import REQ_CATEGORIES, SPEC_TYPES
from app.services.audit import record_event
from app.services.common import apply_controlled_update, bad_request, conflict, history, next_code, next_number, snapshot, to_dict
from app.services.risk import evaluate_assessment, is_acceptable, score
from app.services.traceability import build_matrix, create_link, drilldown, neighbors
from app.services.workflow import reauthenticate, signatures_for

router = APIRouter(tags=["validation core"])


def _project(ctx: Ctx, project_id) -> Project:
    p = get_or_404(ctx.db, Project, project_id, ctx.tenant_id, "Project")
    if not ctx.principal.can_access_site(p.site_id):
        raise HTTPException(403, "Project outside your site scope")
    return p


# ================================================================ GxP assessment
class AssessmentIn(BaseModel):
    title: str = Field(min_length=3)
    system_id: uuid.UUID
    project_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None


@router.get("/assessments")
def list_assessments(system_id: uuid.UUID | None = None, project_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("assessment.read"))):
    q = select(GxPAssessment).where(GxPAssessment.tenant_id == ctx.tenant_id)
    if system_id:
        q = q.where(GxPAssessment.system_id == system_id)
    if project_id:
        q = q.where(GxPAssessment.project_id == project_id)
    out = []
    for a in ctx.db.scalars(q.order_by(GxPAssessment.assessment_code.desc())):
        d = to_dict(a, exclude=("template_snapshot",))
        d["system_name"] = ctx.db.get(GxPSystem, a.system_id).name
        out.append(d)
    return out


@router.post("/assessments", status_code=201)
def create_assessment(body: AssessmentIn, ctx: Ctx = Depends(require("assessment.write"))):
    sys = get_or_404(ctx.db, GxPSystem, body.system_id, ctx.tenant_id, "System")
    if body.project_id:
        _project(ctx, body.project_id)
    if body.template_id:
        tpl = get_or_404(ctx.db, AssessmentTemplate, body.template_id, ctx.tenant_id, "Template")
    else:
        tpl = ctx.db.scalars(select(AssessmentTemplate).where(AssessmentTemplate.tenant_id == ctx.tenant_id, AssessmentTemplate.status == "active").order_by(AssessmentTemplate.template_version.desc())).first()
    if tpl is None or tpl.status != "active":
        raise bad_request("No active assessment template configured")
    a = GxPAssessment(id=uuid.uuid4(), tenant_id=ctx.tenant_id, assessment_code=next_code(ctx.db, ctx.tenant_id, "gxpa", "GXPA"), title=body.title, system_id=sys.id, project_id=body.project_id, template_id=tpl.id, template_snapshot={"key": tpl.key, "name": tpl.name, "template_version": tpl.template_version, "questions": tpl.questions, "scoring": tpl.scoring}, author_id=ctx.user_id)
    ctx.db.add(a)
    ctx.db.flush()
    snapshot(ctx.db, a, "gxp_assessment", "Created", ctx.user_id)
    return to_dict(a)


@router.get("/assessments/{aid}")
def get_assessment(aid: uuid.UUID, ctx: Ctx = Depends(require("assessment.read"))):
    a = get_or_404(ctx.db, GxPAssessment, aid, ctx.tenant_id, "Assessment")
    d = to_dict(a)
    d["system"] = to_dict(ctx.db.get(GxPSystem, a.system_id))
    d["signatures"] = [to_dict(s) for s in signatures_for(ctx.db, "gxp_assessment", a.id)]
    d["history"] = [to_dict(v) for v in history(ctx.db, "gxp_assessment", a.id)]
    return d


class AssessmentUpdateIn(BaseModel):
    answers: dict | None = None
    rationale: str | None = None
    title: str | None = None
    expected_version: int | None = None
    change_reason: str | None = None


@router.patch("/assessments/{aid}")
def update_assessment(aid: uuid.UUID, body: AssessmentUpdateIn, ctx: Ctx = Depends(require("assessment.write"))):
    a = get_or_404(ctx.db, GxPAssessment, aid, ctx.tenant_id, "Assessment")
    check_version(a, body.expected_version)
    changes = body.model_dump(exclude_unset=True, exclude={"expected_version", "change_reason"})
    if "answers" in changes:
        valid = {q["key"]: {o["value"] for o in q.get("options", [])} for q in a.template_snapshot["questions"]}
        for k, v in changes["answers"].items():
            if k not in valid:
                raise bad_request(f"Unknown question '{k}'")
            if v not in valid[k] and v not in (None, ""):
                raise bad_request(f"Invalid answer '{v}' for '{k}'")
        changes["answers"] = {**(a.answers or {}), **changes["answers"]}
        changes["result"] = {}  # must be re-evaluated
    apply_controlled_update(ctx.db, a, "gxp_assessment", changes, reason=body.change_reason, user_id=ctx.user_id)
    return to_dict(a)


@router.post("/assessments/{aid}/evaluate")
def evaluate(aid: uuid.UUID, ctx: Ctx = Depends(require("assessment.write"))):
    a = get_or_404(ctx.db, GxPAssessment, aid, ctx.tenant_id, "Assessment")
    if a.status != "draft":
        raise conflict("Only draft assessments can be evaluated")
    result = evaluate_assessment(a.template_snapshot, a.answers or {})
    a.result = result
    a.version += 1
    ctx.db.flush()
    snapshot(ctx.db, a, "gxp_assessment", "Evaluated", ctx.user_id)
    return to_dict(a)


# ================================================================ Risk management
class RiskAssessmentIn(BaseModel):
    title: str = Field(min_length=3)
    assessment_type: str = "system_risk"
    project_id: uuid.UUID | None = None
    system_id: uuid.UUID | None = None
    methodology_id: uuid.UUID
    scope: str | None = None


@router.get("/risk-assessments")
def list_risk_assessments(project_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("risk.read"))):
    q = select(RiskAssessment).where(RiskAssessment.tenant_id == ctx.tenant_id)
    if project_id:
        q = q.where(RiskAssessment.project_id == project_id)
    out = []
    for ra in ctx.db.scalars(q.order_by(RiskAssessment.assessment_code.desc())):
        d = to_dict(ra, exclude=("methodology_snapshot",))
        items = list(ctx.db.scalars(select(RiskItem).where(RiskItem.assessment_id == ra.id)))
        d["item_count"] = len(items)
        d["level_counts"] = {lv: sum(1 for i in items if (i.residual_level or i.initial_level) == lv) for lv in ("low", "medium", "high", "critical")}
        d["methodology_name"] = ra.methodology_snapshot.get("name")
        out.append(d)
    return out


@router.post("/risk-assessments", status_code=201)
def create_risk_assessment(body: RiskAssessmentIn, ctx: Ctx = Depends(require("risk.write"))):
    m = get_or_404(ctx.db, RiskMethodology, body.methodology_id, ctx.tenant_id, "Methodology")
    if m.status != "active":
        raise bad_request("Methodology is not active")
    if body.project_id:
        _project(ctx, body.project_id)
    if body.system_id:
        get_or_404(ctx.db, GxPSystem, body.system_id, ctx.tenant_id, "System")
    ra = RiskAssessment(id=uuid.uuid4(), tenant_id=ctx.tenant_id, assessment_code=next_code(ctx.db, ctx.tenant_id, "ra", "RA"), author_id=ctx.user_id, methodology_snapshot=to_dict(m, exclude=("tenant_id", "created_at", "updated_at")), **body.model_dump())
    ctx.db.add(ra)
    ctx.db.flush()
    return to_dict(ra)


@router.get("/risk-assessments/{ra_id}")
def get_risk_assessment(ra_id: uuid.UUID, ctx: Ctx = Depends(require("risk.read"))):
    ra = get_or_404(ctx.db, RiskAssessment, ra_id, ctx.tenant_id, "Risk assessment")
    d = to_dict(ra)
    items = []
    for i in ctx.db.scalars(select(RiskItem).where(RiskItem.assessment_id == ra.id).order_by(RiskItem.risk_code)):
        di = to_dict(i)
        di["acceptable"] = is_acceptable(ra.methodology_snapshot, i.residual_level or i.initial_level)
        di["links"] = [to_dict(lk) for lk in neighbors(ctx.db, ctx.tenant_id, "risk_item", i.id)]
        items.append(di)
    d["items"] = items
    d["signatures"] = [to_dict(s) for s in signatures_for(ctx.db, "risk_assessment", ra.id)]
    return d


class RiskItemIn(BaseModel):
    process_step: str | None = None
    hazard: str = Field(min_length=3)
    effect: str | None = None
    cause: str | None = None
    initial_scores: dict = {}
    controls: str | None = None
    control_type: str | None = None
    residual_scores: dict = {}
    owner_id: uuid.UUID | None = None
    requirement_ids: list[uuid.UUID] = []


class RiskItemUpdateIn(BaseModel):
    process_step: str | None = None
    hazard: str | None = None
    effect: str | None = None
    cause: str | None = None
    initial_scores: dict | None = None
    controls: str | None = None
    control_type: str | None = None
    residual_scores: dict | None = None
    owner_id: uuid.UUID | None = None
    expected_version: int | None = None


def _draft_ra(ctx, ra_id) -> RiskAssessment:
    ra = get_or_404(ctx.db, RiskAssessment, ra_id, ctx.tenant_id, "Risk assessment")
    if ra.status != "draft":
        raise conflict(f"Risk assessment is {ra.status}; items can only change while draft")
    return ra


def _apply_scores(ra: RiskAssessment, item: RiskItem):
    item.initial_score, item.initial_level = score(ra.methodology_snapshot, item.initial_scores) if item.initial_scores else (None, None)
    item.residual_score, item.residual_level = score(ra.methodology_snapshot, item.residual_scores) if item.residual_scores else (None, None)
    lvl = item.residual_level or item.initial_level
    if item.acceptance_status in (None, "open", "mitigation_required"):  # None: new item before INSERT defaults apply
        item.acceptance_status = "open" if lvl is None or is_acceptable(ra.methodology_snapshot, lvl) else "mitigation_required"


@router.post("/risk-assessments/{ra_id}/items", status_code=201)
def add_risk_item(ra_id: uuid.UUID, body: RiskItemIn, ctx: Ctx = Depends(require("risk.write"))):
    ra = _draft_ra(ctx, ra_id)
    n = next_number(ctx.db, ctx.tenant_id, f"risk:{ra.id}")
    data = body.model_dump(exclude={"requirement_ids"})
    item = RiskItem(id=uuid.uuid4(), tenant_id=ctx.tenant_id, assessment_id=ra.id, project_id=ra.project_id, risk_code=f"R-{n:03d}", **data)
    _apply_scores(ra, item)
    ctx.db.add(item)
    ctx.db.flush()
    for rid in body.requirement_ids:
        create_link(ctx.db, ctx.tenant_id, ctx.user_id, "requirement", rid, "risk_item", item.id)
    return to_dict(item)


@router.patch("/risk-items/{item_id}")
def update_risk_item(item_id: uuid.UUID, body: RiskItemUpdateIn, ctx: Ctx = Depends(require("risk.write"))):
    item = get_or_404(ctx.db, RiskItem, item_id, ctx.tenant_id, "Risk item")
    ra = _draft_ra(ctx, item.assessment_id)
    check_version(item, body.expected_version)
    for k, v in body.model_dump(exclude_unset=True, exclude={"expected_version"}).items():
        setattr(item, k, v)
    if item.acceptance_status in ("accepted", "rejected"):
        item.acceptance_status, item.accepted_by, item.accepted_at = "open", None, None  # re-acceptance required after change
    _apply_scores(ra, item)
    item.version += 1
    return to_dict(item)


class RiskAcceptIn(BaseModel):
    decision: str  # accepted | rejected
    rationale: str = Field(min_length=10)
    password: str
    totp_code: str | None = None


@router.post("/risk-items/{item_id}/acceptance")
def accept_risk(item_id: uuid.UUID, body: RiskAcceptIn, ctx: Ctx = Depends(require("risk.accept"))):
    """Residual risk acceptance is a documented human decision with re-authentication."""
    item = get_or_404(ctx.db, RiskItem, item_id, ctx.tenant_id, "Risk item")
    _draft_ra(ctx, item.assessment_id)
    if body.decision not in ("accepted", "rejected"):
        raise bad_request("decision must be accepted or rejected")
    if item.initial_level is None:
        raise bad_request("Score the risk before deciding on acceptance")
    reauthenticate(ctx.db, ctx.principal, body.password, body.totp_code)
    item.acceptance_status = body.decision
    item.acceptance_rationale = body.rationale
    item.accepted_by = ctx.user_id
    item.accepted_at = utcnow()
    item.version += 1
    record_event(ctx.db, "risk_acceptance", "risk_items", item.id, {"decision": body.decision, "level": item.residual_level or item.initial_level}, reason=body.rationale)
    return to_dict(item)


@router.get("/risk-register")
def risk_register(project_id: uuid.UUID | None = None, level: str | None = None, ctx: Ctx = Depends(require("risk.read"))):
    q = select(RiskItem, RiskAssessment).join(RiskAssessment, RiskItem.assessment_id == RiskAssessment.id).where(RiskItem.tenant_id == ctx.tenant_id)
    if project_id:
        q = q.where(RiskItem.project_id == project_id)
    out = []
    for i, ra in ctx.db.execute(q.order_by(RiskAssessment.assessment_code, RiskItem.risk_code)):
        if level and (i.residual_level or i.initial_level) != level:
            continue
        d = to_dict(i)
        d["assessment_code"], d["assessment_title"], d["assessment_status"] = ra.assessment_code, ra.title, ra.status
        out.append(d)
    return out


# ================================================================ Requirements
class RequirementIn(BaseModel):
    project_id: uuid.UUID
    spec_type: str = "URS"
    title: str = Field(min_length=3, max_length=300)
    description: str = Field(min_length=5)
    category: str = "functional"
    criticality: str = "medium"
    gxp_impact: bool = True
    risk_level: str | None = None
    acceptance_criteria: str | None = None
    regulatory_reference: str | None = None
    owner_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None


def _validate_req(body):
    if getattr(body, "spec_type", None) is not None and body.spec_type not in SPEC_TYPES:
        raise bad_request(f"spec_type must be one of {SPEC_TYPES}")
    if getattr(body, "category", None) is not None and body.category not in REQ_CATEGORIES:
        raise bad_request(f"category must be one of {REQ_CATEGORIES}")
    if getattr(body, "criticality", None) is not None and body.criticality not in ("high", "medium", "low"):
        raise bad_request("criticality must be high, medium or low")


@router.get("/requirements")
def list_requirements(project_id: uuid.UUID, spec_type: str | None = None, status: str | None = None, q: str | None = None, ctx: Ctx = Depends(require("requirement.read"))):
    _project(ctx, project_id)
    stmt = select(Requirement).where(Requirement.tenant_id == ctx.tenant_id, Requirement.project_id == project_id)
    if spec_type:
        stmt = stmt.where(Requirement.spec_type == spec_type)
    if status:
        stmt = stmt.where(Requirement.status == status)
    if q:
        stmt = stmt.where(Requirement.title.ilike(f"%{q}%") | Requirement.description.ilike(f"%{q}%") | Requirement.req_code.ilike(f"%{q}%"))
    out = []
    for r in ctx.db.scalars(stmt.order_by(Requirement.spec_type, Requirement.req_code)):
        d = to_dict(r)
        links = neighbors(ctx.db, ctx.tenant_id, "requirement", r.id)
        d["link_counts"] = {t: sum(1 for lk in links if (lk.target_type if lk.source_id == r.id else lk.source_type) == t) for t in ("risk_item", "test_case", "deviation", "requirement")}
        out.append(d)
    return out


@router.post("/requirements", status_code=201)
def create_requirement(body: RequirementIn, ctx: Ctx = Depends(require("requirement.write"))):
    _validate_req(body)
    p = _project(ctx, body.project_id)
    if p.lifecycle_status in ("closed", "cancelled", "released"):
        raise conflict(f"Project is {p.lifecycle_status}; use change control to add requirements")
    if body.parent_id:
        parent = get_or_404(ctx.db, Requirement, body.parent_id, ctx.tenant_id, "Parent requirement")
        if parent.project_id != p.id:
            raise bad_request("Parent requirement belongs to another project")
    code = f"{body.spec_type}-{next_number(ctx.db, ctx.tenant_id, f'req:{p.id}:{body.spec_type}'):03d}"
    r = Requirement(id=uuid.uuid4(), tenant_id=ctx.tenant_id, req_code=code, created_by=ctx.user_id, **body.model_dump())
    ctx.db.add(r)
    ctx.db.flush()
    snapshot(ctx.db, r, "requirement", "Created", ctx.user_id)
    if body.parent_id:
        create_link(ctx.db, ctx.tenant_id, ctx.user_id, "requirement", body.parent_id, "requirement", r.id)
    return to_dict(r)


@router.get("/requirements/{rid}")
def get_requirement(rid: uuid.UUID, ctx: Ctx = Depends(require("requirement.read"))):
    r = get_or_404(ctx.db, Requirement, rid, ctx.tenant_id, "Requirement")
    _project(ctx, r.project_id)
    d = to_dict(r)
    d["history"] = [to_dict(v) for v in history(ctx.db, "requirement", r.id)]
    d["signatures"] = [to_dict(s) for s in signatures_for(ctx.db, "requirement", r.id)]
    d["trace"] = drilldown(ctx.db, ctx.tenant_id, "requirement", r.id, depth=3)
    return d


class RequirementUpdateIn(BaseModel):
    title: str | None = None
    description: str | None = None
    category: str | None = None
    criticality: str | None = None
    gxp_impact: bool | None = None
    risk_level: str | None = None
    acceptance_criteria: str | None = None
    regulatory_reference: str | None = None
    owner_id: uuid.UUID | None = None
    expected_version: int | None = None
    change_reason: str | None = None


@router.patch("/requirements/{rid}")
def update_requirement(rid: uuid.UUID, body: RequirementUpdateIn, ctx: Ctx = Depends(require("requirement.write"))):
    _validate_req(body)
    r = get_or_404(ctx.db, Requirement, rid, ctx.tenant_id, "Requirement")
    _project(ctx, r.project_id)
    check_version(r, body.expected_version)
    apply_controlled_update(ctx.db, r, "requirement", body.model_dump(exclude_unset=True, exclude={"expected_version", "change_reason"}), reason=body.change_reason, user_id=ctx.user_id)
    return to_dict(r)


class ObsoleteIn(BaseModel):
    reason: str = Field(min_length=5)


@router.post("/requirements/{rid}/obsolete")
def obsolete_requirement(rid: uuid.UUID, body: ObsoleteIn, ctx: Ctx = Depends(require("requirement.write"))):
    """Requirements are never deleted; they are made obsolete with a reason."""
    r = get_or_404(ctx.db, Requirement, rid, ctx.tenant_id, "Requirement")
    if r.status == "in_review":
        raise conflict("Cancel the active workflow first")
    r.status = "obsolete"
    r.version += 1
    ctx.db.info["change_reason"] = body.reason
    ctx.db.flush()
    snapshot(ctx.db, r, "requirement", body.reason, ctx.user_id)
    return to_dict(r)


# ================================================================ Traceability
class TraceIn(BaseModel):
    source_type: str
    source_id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    link_type: str | None = None


@router.post("/trace/links", status_code=201)
def add_link(body: TraceIn, ctx: Ctx = Depends(require("trace.write"))):
    return to_dict(create_link(ctx.db, ctx.tenant_id, ctx.user_id, body.source_type, body.source_id, body.target_type, body.target_id, body.link_type))


@router.delete("/trace/links/{link_id}")
def remove_link(link_id: uuid.UUID, reason: str = Query(..., min_length=5), ctx: Ctx = Depends(require("trace.write"))):
    link = get_or_404(ctx.db, TraceLink, link_id, ctx.tenant_id, "Trace link")
    ctx.db.info["change_reason"] = reason
    ctx.db.delete(link)
    return {"ok": True}


@router.get("/trace/matrix")
def trace_matrix(project_id: uuid.UUID, ctx: Ctx = Depends(require("trace.read"))):
    _project(ctx, project_id)
    return build_matrix(ctx.db, ctx.tenant_id, project_id)


@router.get("/trace/matrix.xlsx")
def trace_matrix_xlsx(project_id: uuid.UUID, ctx: Ctx = Depends(require("trace.read"))):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    p = _project(ctx, project_id)
    m = build_matrix(ctx.db, ctx.tenant_id, project_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "Traceability"
    ws.append([f"Requirements Traceability Matrix – {p.project_code} {p.name}", "", "", f"Generated {m['generated_at']} (uncontrolled copy)"])
    ws.append([])
    hdr = ["Requirement", "Title", "Type", "Criticality", "Status", "Risks", "Test cases", "Latest results", "Deviations", "Verified"]
    ws.append(hdr)
    for c in ws[3]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDE6F3")
    for r in m["rows"]:
        q = r["requirement"]
        ws.append([q["code"], q["title"], q["spec_type"], q["criticality"], q["status"], ", ".join(x["code"] for x in r["risks"]), ", ".join(t["code"] for t in r["tests"]), ", ".join(f"{t['code']}:{t['latest_result'] or 'n/e'}" for t in r["tests"]), ", ".join(d["code"] for d in r["deviations"]), "Yes" if r["verified"] else "No"])
    gs = wb.create_sheet("Gaps")
    gs.append(["Gap category", "Item", "Detail"])
    for k, items in m["gaps"].items():
        for it in items:
            gs.append([k, it.get("code"), it.get("title") or it.get("hazard") or ""])
    buf = io.BytesIO()
    wb.save(buf)
    record_event(ctx.db, "export", "projects", p.id, {"format": "xlsx", "report": "traceability_matrix"})
    return StreamingResponse(io.BytesIO(buf.getvalue()), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{p.project_code}-RTM.xlsx"'})


@router.get("/trace/drilldown/{entity_type}/{entity_id}")
def trace_drilldown(entity_type: str, entity_id: uuid.UUID, depth: int = Query(3, ge=1, le=5), ctx: Ctx = Depends(require("trace.read"))):
    return drilldown(ctx.db, ctx.tenant_id, entity_type, entity_id, depth)
