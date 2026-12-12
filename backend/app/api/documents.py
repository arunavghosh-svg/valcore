"""Controlled documents, approval workflows, e-signatures."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.api.deps import Ctx, check_version, get_or_404, require
from app.models import Document, DocumentVersion, Project, WorkflowInstance, WorkflowTask
from app.services.audit import record_event
from app.services.common import to_dict
from app.services.documents import create_document, export_docx, export_pdf, new_revision, update_draft
from app.services.workflow import ADAPTERS, act_on_task, cancel_workflow, signatures_for, start_workflow

router = APIRouter(tags=["documents & workflow"])


def _version_dict(v: DocumentVersion, with_content=False) -> dict:
    d = to_dict(v, exclude=() if with_content else ("content",))
    d["label"] = v.label
    return d


@router.get("/documents")
def list_documents(project_id: uuid.UUID | None = None, doc_type: str | None = None, status: str | None = None, q: str | None = None, ctx: Ctx = Depends(require("document.read"))):
    stmt = select(Document).where(Document.tenant_id == ctx.tenant_id)
    if project_id:
        stmt = stmt.where(Document.project_id == project_id)
    if doc_type:
        stmt = stmt.where(Document.doc_type_key == doc_type)
    if status:
        stmt = stmt.where(Document.status == status)
    if q:
        stmt = stmt.where(or_(Document.title.ilike(f"%{q}%"), Document.doc_number.ilike(f"%{q}%")))
    out = []
    for d in ctx.db.scalars(stmt.order_by(Document.doc_number)):
        dd = to_dict(d)
        cv = ctx.db.get(DocumentVersion, d.current_version_id) if d.current_version_id else None
        ev = ctx.db.get(DocumentVersion, d.effective_version_id) if d.effective_version_id else None
        dd["current_version"] = _version_dict(cv) if cv else None
        dd["effective_version_label"] = ev.label if ev else None
        out.append(dd)
    return out


class DocumentIn(BaseModel):
    doc_type_key: str
    title: str = Field(min_length=3)
    project_id: uuid.UUID | None = None
    system_id: uuid.UUID | None = None
    content: str | None = None
    template_id: uuid.UUID | None = None


@router.post("/documents", status_code=201)
def create(body: DocumentIn, ctx: Ctx = Depends(require("document.write"))):
    if body.project_id:
        p = get_or_404(ctx.db, Project, body.project_id, ctx.tenant_id, "Project")
        if not ctx.principal.can_access_site(p.site_id):
            raise HTTPException(403, "Project outside your site scope")
    doc, v = create_document(ctx.db, ctx.tenant_id, ctx.user_id, **body.model_dump())
    return {**to_dict(doc), "current_version": _version_dict(v, True)}


@router.get("/documents/{doc_id}")
def get_document(doc_id: uuid.UUID, ctx: Ctx = Depends(require("document.read"))):
    doc = get_or_404(ctx.db, Document, doc_id, ctx.tenant_id, "Document")
    versions = list(ctx.db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == doc.id).order_by(DocumentVersion.major.desc(), DocumentVersion.minor.desc())))
    out = to_dict(doc)
    out["versions"] = []
    for v in versions:
        vd = _version_dict(v, with_content=(v.id == doc.current_version_id))
        vd["signatures"] = [to_dict(s) for s in signatures_for(ctx.db, "document_version", v.id)]
        wf = ctx.db.scalars(select(WorkflowInstance).where(WorkflowInstance.entity_type == "document_version", WorkflowInstance.entity_id == v.id).order_by(WorkflowInstance.created_at.desc())).first()
        vd["workflow"] = _instance_dict(ctx, wf) if wf else None
        out["versions"].append(vd)
    return out


@router.get("/documents/{doc_id}/versions/{vid}")
def get_version(doc_id: uuid.UUID, vid: uuid.UUID, ctx: Ctx = Depends(require("document.read"))):
    v = get_or_404(ctx.db, DocumentVersion, vid, ctx.tenant_id, "Version")
    if v.document_id != doc_id:
        raise HTTPException(404, "Version not found")
    vd = _version_dict(v, True)
    vd["signatures"] = [to_dict(s) for s in signatures_for(ctx.db, "document_version", v.id)]
    return vd


class DraftIn(BaseModel):
    content: str = Field(min_length=1)
    title: str | None = None
    expected_version: int | None = None


@router.put("/documents/{doc_id}/draft")
def save_draft(doc_id: uuid.UUID, body: DraftIn, ctx: Ctx = Depends(require("document.write"))):
    doc = get_or_404(ctx.db, Document, doc_id, ctx.tenant_id, "Document")
    check_version(doc, body.expected_version)
    v = ctx.db.get(DocumentVersion, doc.current_version_id)
    update_draft(ctx.db, v, body.content)
    if body.title and body.title != doc.title:
        doc.title = body.title
    doc.version += 1
    return {**to_dict(doc), "current_version": _version_dict(v, True)}


class RevisionIn(BaseModel):
    change_summary: str
    regenerate_from_template: bool = False


@router.post("/documents/{doc_id}/revisions", status_code=201)
def revise(doc_id: uuid.UUID, body: RevisionIn, ctx: Ctx = Depends(require("document.write"))):
    doc = get_or_404(ctx.db, Document, doc_id, ctx.tenant_id, "Document")
    v = new_revision(ctx.db, doc, ctx.user_id, body.change_summary, body.regenerate_from_template)
    return _version_dict(v, True)


@router.get("/documents/{doc_id}/versions/{vid}/export")
def export(doc_id: uuid.UUID, vid: uuid.UUID, fmt: str = "pdf", ctx: Ctx = Depends(require("document.read"))):
    doc = get_or_404(ctx.db, Document, doc_id, ctx.tenant_id, "Document")
    v = get_or_404(ctx.db, DocumentVersion, vid, ctx.tenant_id, "Version")
    if v.document_id != doc.id:
        raise HTTPException(404, "Version not found")
    if fmt == "docx":
        data, mt = export_docx(ctx.db, doc, v), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif fmt == "pdf":
        data, mt = export_pdf(ctx.db, doc, v), "application/pdf"
    else:
        raise HTTPException(422, "fmt must be pdf or docx")
    record_event(ctx.db, "export", "documents", doc.id, {"version": v.label, "format": fmt})
    return Response(content=data, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{doc.doc_number}_v{v.label}.{fmt}"'})


# ================================================================ workflow
def _instance_dict(ctx: Ctx, inst: WorkflowInstance) -> dict:
    d = to_dict(inst)
    d["tasks"] = [to_dict(t) for t in ctx.db.scalars(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id).order_by(WorkflowTask.step_order, WorkflowTask.created_at))]
    return d


class SubmitIn(BaseModel):
    entity_type: str
    entity_id: uuid.UUID


WRITE_PERM = {"document_version": "document.write", "requirement": "requirement.write", "gxp_assessment": "assessment.write", "risk_assessment": "risk.write", "test_case": "test.write", "test_execution": "test.execute"}


@router.post("/workflows/submit", status_code=201)
def submit(body: SubmitIn, ctx: Ctx = Depends(require("signature.sign"))):
    perm = WRITE_PERM.get(body.entity_type)
    if perm and not ctx.principal.has(perm):
        raise HTTPException(403, f"Missing permission: {perm}")
    inst = start_workflow(ctx.db, ctx.principal, body.entity_type, body.entity_id)
    return _instance_dict(ctx, inst)


class BulkSubmitIn(BaseModel):
    entity_type: str
    entity_ids: list[uuid.UUID]


@router.post("/workflows/submit-bulk", status_code=201)
def submit_bulk(body: BulkSubmitIn, ctx: Ctx = Depends(require("signature.sign"))):
    perm = WRITE_PERM.get(body.entity_type)
    if perm and not ctx.principal.has(perm):
        raise HTTPException(403, f"Missing permission: {perm}")
    return [_instance_dict(ctx, start_workflow(ctx.db, ctx.principal, body.entity_type, i)) for i in body.entity_ids]


@router.get("/workflows/my-tasks")
def my_tasks(ctx: Ctx = Depends(require("signature.sign"))):
    q = select(WorkflowTask, WorkflowInstance).join(WorkflowInstance, WorkflowTask.instance_id == WorkflowInstance.id).where(WorkflowTask.tenant_id == ctx.tenant_id, WorkflowTask.status == "pending", WorkflowInstance.status == "active")
    out = []
    for t, inst in ctx.db.execute(q.order_by(WorkflowTask.due_date)):
        if not set(t.allowed_roles) & ctx.principal.role_keys:
            continue
        d = to_dict(t)
        d["instance"] = {"id": str(inst.id), "title": inst.title, "entity_type": inst.entity_type, "entity_id": str(inst.entity_id), "entity_version": inst.entity_version, "started_by": str(inst.started_by), "project_id": str(inst.project_id) if inst.project_id else None}
        out.append(d)
    return out


@router.get("/workflows")
def list_instances(status: str | None = "active", entity_type: str | None = None, entity_id: uuid.UUID | None = None, ctx: Ctx = Depends(require("document.read"))):
    q = select(WorkflowInstance).where(WorkflowInstance.tenant_id == ctx.tenant_id)
    if status:
        q = q.where(WorkflowInstance.status == status)
    if entity_type:
        q = q.where(WorkflowInstance.entity_type == entity_type)
    if entity_id:
        q = q.where(WorkflowInstance.entity_id == entity_id)
    return [_instance_dict(ctx, i) for i in ctx.db.scalars(q.order_by(WorkflowInstance.created_at.desc()).limit(200))]


@router.get("/workflows/{iid}")
def get_instance(iid: uuid.UUID, ctx: Ctx = Depends(require("document.read"))):
    return _instance_dict(ctx, get_or_404(ctx.db, WorkflowInstance, iid, ctx.tenant_id, "Workflow"))


class SignIn(BaseModel):
    decision: str
    password: str
    totp_code: str | None = None
    comment: str | None = None


@router.post("/workflows/tasks/{task_id}/sign")
def sign(task_id: uuid.UUID, body: SignIn, ctx: Ctx = Depends(require("signature.sign"))):
    task = act_on_task(ctx.db, ctx.principal, task_id, body.decision, body.password, body.totp_code, body.comment)
    inst = ctx.db.get(WorkflowInstance, task.instance_id)
    return _instance_dict(ctx, inst)


class CancelIn(BaseModel):
    reason: str


@router.post("/workflows/{iid}/cancel")
def cancel(iid: uuid.UUID, body: CancelIn, ctx: Ctx = Depends(require("signature.sign"))):
    return _instance_dict(ctx, cancel_workflow(ctx.db, ctx.principal, iid, body.reason))


@router.get("/signatures/{entity_type}/{entity_id}")
def entity_signatures(entity_type: str, entity_id: uuid.UUID, ctx: Ctx = Depends(require("audit.read"))):
    if entity_type not in ADAPTERS:
        raise HTTPException(422, "Unknown entity type")
    return [to_dict(s) for s in signatures_for(ctx.db, entity_type, entity_id)]
