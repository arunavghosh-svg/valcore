"""Configurable approval workflow engine with Part 11-style electronic signatures.

Supported: sequential steps, parallel steps (same ``order``), conditional steps,
multiple approvers per step (``min_approvals``), rejection -> rework, due dates,
segregation of duties, re-authentication at signing, record-hash binding.
Not yet implemented (explicitly): delegation, automatic escalation, reminder e-mails.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Callable

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.permissions import DEFAULT_SIGNATURE_MEANINGS
from app.core.security import canonical_hash, utcnow, verify_password, verify_totp
from app.models import (
    Document,
    DocumentVersion,
    ElectronicSignature,
    GxPAssessment,
    GxPSystem,
    Project,
    Requirement,
    RiskAssessment,
    RiskItem,
    Tenant,
    TestCase,
    TestExecution,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowTask,
)
from app.services.audit import record_event
from app.services.common import bad_request, conflict, record_hash


# ---------------------------------------------------------------- entity adapters
@dataclass
class Adapter:
    model: type
    submit_from: tuple[str, ...]
    in_review_status: str
    approved_status: str
    rejected_status: str
    author_attr: str
    title: Callable[[Session, Any], str]
    version_label: Callable[[Any], str]
    content_hash: Callable[[Any], str]
    context: Callable[[Session, Any], dict]
    validate_submit: Callable[[Session, Any], None] | None = None
    on_submit: Callable[[Session, Any], None] | None = None
    on_approve: Callable[[Session, Any, Principal], None] | None = None
    on_reject: Callable[[Session, Any], None] | None = None


def _project_site(db: Session, project_id) -> uuid.UUID | None:
    if not project_id:
        return None
    p = db.get(Project, project_id)
    return p.site_id if p else None


# -- documents
def _doc_ctx(db, v: DocumentVersion) -> dict:
    d = db.get(Document, v.document_id)
    return {"project_id": d.project_id, "site_id": _project_site(db, d.project_id), "doc_type_key": d.doc_type_key, "attrs": {"doc_type_key": d.doc_type_key, "major": v.major}}


def _doc_submit(db, v: DocumentVersion):
    d = db.get(Document, v.document_id)
    if d.effective_version_id is None:
        d.status = "in_review"


def _doc_approve(db, v: DocumentVersion, principal: Principal):
    d = db.get(Document, v.document_id)
    now = utcnow()
    v.locked = True
    v.approved_at = now
    if d.effective_version_id and d.effective_version_id != v.id:
        prev = db.get(DocumentVersion, d.effective_version_id)
        if prev:
            prev.status = "superseded"
    d.effective_version_id = v.id
    d.current_version_id = v.id
    d.status = "approved"
    d.effective_date = now.date()
    d.version += 1
    from app.ai.rag import index_approved_document  # local import to avoid cycle

    index_approved_document(db, d, v)


def _doc_reject(db, v: DocumentVersion):
    d = db.get(Document, v.document_id)
    if d.effective_version_id is None:
        d.status = "draft"


def _doc_validate(db, v: DocumentVersion):
    if not v.content or len(v.content.strip()) < 20:
        raise bad_request("Document content is empty")


# -- assessments
def _assess_approve(db, a: GxPAssessment, principal):
    a.approved_at = utcnow()
    sys = db.get(GxPSystem, a.system_id)
    r = a.result or {}
    if sys and r:
        sys.gxp_relevant = "yes" if r.get("gxp_relevant") else "no"
        for f in ("impact_type", "patient_safety_impact", "product_quality_impact", "data_integrity_impact", "criticality"):
            if r.get(f):
                setattr(sys, f, r[f])
        if "has_electronic_records" in r:
            sys.has_electronic_records = bool(r["has_electronic_records"])
        if "has_electronic_signatures" in r:
            sys.has_electronic_signatures = bool(r["has_electronic_signatures"])
        if not r.get("gxp_relevant"):
            sys.validation_status = "not_required"
        elif sys.validation_status in ("not_assessed", "not_required"):
            sys.validation_status = "planned"
        sys.version += 1


def _assess_validate(db, a: GxPAssessment):
    if not a.result:
        raise bad_request("Assessment has not been evaluated")
    if not a.rationale or len(a.rationale.strip()) < 10:
        raise bad_request("A documented rationale is required before submitting the assessment")


# -- risk
def _risk_validate(db, ra: RiskAssessment):
    items = list(db.scalars(select(RiskItem).where(RiskItem.assessment_id == ra.id)))
    if not items:
        raise bad_request("Risk assessment has no risk items")
    unscored = [i.risk_code for i in items if i.initial_level is None]
    if unscored:
        raise bad_request(f"Risk items without initial scoring: {', '.join(unscored)}")
    open_items = [i.risk_code for i in items if i.residual_level is None and i.acceptance_status not in ("accepted",)]
    if open_items:
        raise bad_request(f"Risk items without residual risk evaluation: {', '.join(open_items)}")


def _approve_timestamp(db, obj, principal):
    obj.approved_at = utcnow()


def _exec_approve(db, ex: TestExecution, principal):
    ex.reviewer_id = principal.user_id
    ex.reviewed_at = utcnow()


ADAPTERS: dict[str, Adapter] = {
    "document_version": Adapter(
        model=DocumentVersion, submit_from=("draft",), in_review_status="in_review", approved_status="approved",
        rejected_status="draft", author_attr="created_by",
        title=lambda db, v: f"{db.get(Document, v.document_id).doc_number} v{v.major}.{v.minor} – {db.get(Document, v.document_id).title}",
        version_label=lambda v: f"{v.major}.{v.minor}",
        content_hash=lambda v: v.content_hash,
        context=_doc_ctx, validate_submit=_doc_validate, on_submit=_doc_submit, on_approve=_doc_approve, on_reject=_doc_reject,
    ),
    "requirement": Adapter(
        model=Requirement, submit_from=("draft",), in_review_status="in_review", approved_status="approved",
        rejected_status="draft", author_attr="created_by",
        title=lambda db, r: f"{r.req_code} – {r.title}", version_label=lambda r: str(r.version),
        content_hash=lambda r: record_hash(r),
        context=lambda db, r: {"project_id": r.project_id, "site_id": _project_site(db, r.project_id), "doc_type_key": r.spec_type, "attrs": {"criticality": r.criticality, "gxp_impact": r.gxp_impact, "spec_type": r.spec_type, "ai_generated": r.ai_generation_id is not None}},
        on_approve=_approve_timestamp,
    ),
    "gxp_assessment": Adapter(
        model=GxPAssessment, submit_from=("draft",), in_review_status="in_review", approved_status="approved",
        rejected_status="draft", author_attr="author_id",
        title=lambda db, a: f"{a.assessment_code} – {a.title}", version_label=lambda a: str(a.version),
        content_hash=lambda a: record_hash(a),
        context=lambda db, a: {"project_id": a.project_id, "site_id": _project_site(db, a.project_id), "doc_type_key": None, "attrs": {"gxp_relevant": (a.result or {}).get("gxp_relevant"), "criticality": (a.result or {}).get("criticality")}},
        validate_submit=_assess_validate, on_approve=_assess_approve,
    ),
    "risk_assessment": Adapter(
        model=RiskAssessment, submit_from=("draft",), in_review_status="in_review", approved_status="approved",
        rejected_status="draft", author_attr="author_id",
        title=lambda db, r: f"{r.assessment_code} – {r.title}", version_label=lambda r: str(r.version),
        content_hash=lambda r: canonical_hash({"ra": record_hash(r), "items": sorted(record_hash(i) for i in db_items(r))}),
        context=lambda db, r: {"project_id": r.project_id, "site_id": _project_site(db, r.project_id), "doc_type_key": None, "attrs": {"assessment_type": r.assessment_type}},
        validate_submit=_risk_validate, on_approve=_approve_timestamp,
    ),
    "test_case": Adapter(
        model=TestCase, submit_from=("draft",), in_review_status="in_review", approved_status="approved",
        rejected_status="draft", author_attr="created_by",
        title=lambda db, t: f"{t.test_code} – {t.title}", version_label=lambda t: str(t.version),
        content_hash=lambda t: record_hash(t),
        context=lambda db, t: {"project_id": t.project_id, "site_id": _project_site(db, t.project_id), "doc_type_key": t.test_type, "attrs": {"test_type": t.test_type, "risk_level": t.risk_level, "approach": t.approach}},
        on_approve=_approve_timestamp,
    ),
    "test_execution": Adapter(
        model=TestExecution, submit_from=("executed",), in_review_status="in_review", approved_status="reviewed",
        rejected_status="rejected", author_attr="executed_by",
        title=lambda db, e: f"{db.get(TestCase, e.test_case_id).test_code} run {e.run_number} – execution review",
        version_label=lambda e: f"run-{e.run_number}",
        content_hash=lambda e: _exec_hash(e),
        context=lambda db, e: {"project_id": e.project_id, "site_id": _project_site(db, e.project_id), "doc_type_key": None, "attrs": {"result": e.result}},
        on_approve=_exec_approve,
    ),
}


def db_items(ra: RiskAssessment):
    from sqlalchemy.orm import object_session

    return list(object_session(ra).scalars(select(RiskItem).where(RiskItem.assessment_id == ra.id)))


def _exec_hash(e: TestExecution) -> str:
    from sqlalchemy.orm import object_session

    from app.models import TestStepResult

    steps = object_session(e).scalars(select(TestStepResult).where(TestStepResult.execution_id == e.id).order_by(TestStepResult.step_number))
    return canonical_hash({"exec": record_hash(e, exclude=("updated_at", "created_at", "status", "version", "reviewer_id", "reviewed_at", "review_comment")), "steps": [record_hash(s) for s in steps]})


# ---------------------------------------------------------------- conditions
def evaluate_condition(cond: dict | None, attrs: dict) -> bool:
    if not cond:
        return True
    val = attrs.get(cond.get("field"))
    op, target = cond.get("op", "eq"), cond.get("value")
    if op == "eq":
        return val == target
    if op == "ne":
        return val != target
    if op == "in":
        return val in (target or [])
    if op == "not_in":
        return val not in (target or [])
    if op == "truthy":
        return bool(val)
    raise bad_request(f"Unsupported workflow condition operator: {op}")


def validate_steps(steps: list[dict]) -> None:
    if not steps:
        raise bad_request("A workflow needs at least one step")
    for s in steps:
        for f in ("order", "name", "meaning", "roles"):
            if f not in s:
                raise bad_request(f"Workflow step missing '{f}'")
        if not isinstance(s["roles"], list) or not s["roles"]:
            raise bad_request("Each workflow step needs at least one role")
        if int(s.get("min_approvals", 1)) < 1:
            raise bad_request("min_approvals must be >= 1")
        if s.get("condition"):
            evaluate_condition(s["condition"], {})


# ---------------------------------------------------------------- resolution
def resolve_definition(db: Session, tenant_id, entity_type: str, ctx: dict) -> WorkflowDefinition:
    defs = db.scalars(select(WorkflowDefinition).where(WorkflowDefinition.tenant_id == tenant_id, WorkflowDefinition.entity_type == entity_type, WorkflowDefinition.is_active.is_(True)))
    best, best_score = None, -1
    for d in defs:
        score = 0
        if d.project_id:
            if d.project_id != ctx.get("project_id"):
                continue
            score += 8
        if d.site_id:
            if d.site_id != ctx.get("site_id"):
                continue
            score += 4
        if d.doc_type_key:
            if d.doc_type_key != ctx.get("doc_type_key"):
                continue
            score += 2
        if score > best_score:
            best, best_score = d, score
    if best is None:
        raise bad_request(f"No active approval workflow is configured for '{entity_type}'. An administrator must configure one.")
    return best


def _get_adapter(entity_type: str) -> Adapter:
    if entity_type not in ADAPTERS:
        raise bad_request(f"Entity type '{entity_type}' does not support approval workflows")
    return ADAPTERS[entity_type]


def _active_instance(db, entity_type, entity_id) -> WorkflowInstance | None:
    return db.scalar(select(WorkflowInstance).where(WorkflowInstance.entity_type == entity_type, WorkflowInstance.entity_id == entity_id, WorkflowInstance.status == "active"))


def start_workflow(db: Session, principal: Principal, entity_type: str, entity_id: uuid.UUID) -> WorkflowInstance:
    ad = _get_adapter(entity_type)
    obj = db.get(ad.model, entity_id)
    if obj is None or obj.tenant_id != principal.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found")
    if obj.status not in ad.submit_from:
        raise conflict(f"Record must be in status {ad.submit_from} to submit (current: {obj.status})")
    if _active_instance(db, entity_type, entity_id):
        raise conflict("An approval workflow is already active for this record")
    if ad.validate_submit:
        ad.validate_submit(db, obj)
    ctx = ad.context(db, obj)
    if ctx.get("site_id") and not principal.can_access_site(ctx["site_id"]):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Record belongs to a site outside your role scope")
    definition = resolve_definition(db, principal.tenant_id, entity_type, ctx)
    now = utcnow()
    inst = WorkflowInstance(
        id=uuid.uuid4(), tenant_id=principal.tenant_id, definition_id=definition.id,
        definition_snapshot={"name": definition.name, "version": definition.definition_version, "steps": definition.steps},
        entity_type=entity_type, entity_id=entity_id, entity_version=ad.version_label(obj),
        record_hash=ad.content_hash(obj), status="active", started_by=principal.user_id,
        due_date=(now + timedelta(days=definition.due_days)).date(), project_id=ctx.get("project_id"),
        title=ad.title(db, obj),
    )
    db.add(inst)
    orders: set[int] = set()
    for step in sorted(definition.steps, key=lambda s: s["order"]):
        active = evaluate_condition(step.get("condition"), ctx.get("attrs", {}))
        for _ in range(int(step.get("min_approvals", 1))):
            db.add(WorkflowTask(
                tenant_id=principal.tenant_id, instance_id=inst.id, step_order=int(step["order"]), step_name=step["name"],
                meaning=step["meaning"], allowed_roles=step["roles"], min_approvals=int(step.get("min_approvals", 1)),
                status="waiting" if active else "skipped", due_date=inst.due_date,
            ))
        if active:
            orders.add(int(step["order"]))
    if not orders:
        raise bad_request("All workflow steps were skipped by their conditions; at least one approval is required")
    inst.current_order = min(orders)
    db.flush()
    for t in db.scalars(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.step_order == inst.current_order, WorkflowTask.status == "waiting")):
        t.status = "pending"
    obj.status = ad.in_review_status
    if ad.on_submit:
        ad.on_submit(db, obj)
    record_event(db, "workflow_submitted", entity_type, entity_id, {"workflow": definition.name, "instance_id": inst.id, "record_hash": inst.record_hash})
    db.flush()
    return inst


def cancel_workflow(db: Session, principal: Principal, instance_id: uuid.UUID, reason: str) -> WorkflowInstance:
    inst = db.get(WorkflowInstance, instance_id)
    if inst is None or inst.tenant_id != principal.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workflow not found")
    if inst.status != "active":
        raise conflict("Workflow is not active")
    if inst.started_by != principal.user_id and not principal.has("workflow.manage"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the submitter or a workflow manager can cancel")
    if not reason or len(reason.strip()) < 5:
        raise bad_request("A cancellation reason is required")
    ad = _get_adapter(inst.entity_type)
    obj = db.get(ad.model, inst.entity_id)
    inst.status = "cancelled"
    inst.completed_at = utcnow()
    for t in db.scalars(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.status.in_(["waiting", "pending"]))):
        t.status = "cancelled"
    obj.status = ad.submit_from[0]
    if ad.on_reject:
        ad.on_reject(db, obj)
    record_event(db, "workflow_cancelled", inst.entity_type, inst.entity_id, {"instance_id": inst.id}, reason=reason)
    return inst


# ---------------------------------------------------------------- signing
def _meaning_text(db: Session, tenant_id, meaning: str) -> str:
    tenant = db.get(Tenant, tenant_id)
    meanings = {**DEFAULT_SIGNATURE_MEANINGS, **((tenant.settings or {}).get("signature_meanings") or {})}
    if meaning not in meanings:
        raise bad_request(f"Unknown signature meaning '{meaning}'")
    return meanings[meaning]


def reauthenticate(db: Session, principal: Principal, password: str | None, totp_code: str | None) -> str:
    """Signing requires the signer to re-enter credentials (21 CFR 11.200(a))."""
    user = principal.user
    if not password or not verify_password(password, user.password_hash):
        record_event(db, "signature_auth_failed", "users", user.id, {})
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Signature authentication failed")
    if user.mfa_enabled:
        if not verify_totp(user.mfa_secret or "", totp_code):
            record_event(db, "signature_auth_failed", "users", user.id, {"factor": "totp"})
            db.commit()
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Signature authentication failed (MFA code)")
        return "password+totp"
    return "password"


def act_on_task(db: Session, principal: Principal, task_id: uuid.UUID, decision: str, password: str | None, totp_code: str | None, comment: str | None) -> WorkflowTask:
    if decision not in ("approved", "rejected"):
        raise bad_request("decision must be 'approved' or 'rejected'")
    task = db.get(WorkflowTask, task_id)
    if task is None or task.tenant_id != principal.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    inst = db.get(WorkflowInstance, task.instance_id)
    if task.status != "pending" or inst.status != "active":
        raise conflict("Task is not awaiting action")
    if not principal.has("signature.sign"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not authorised to sign")
    if not (set(task.allowed_roles) & principal.role_keys):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"This step requires one of the roles: {', '.join(task.allowed_roles)}")
    record_site = _project_site(db, inst.project_id) if inst.project_id else None
    if record_site and not principal.can_access_site(record_site):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role assignment does not cover the site this record belongs to")
    if decision == "rejected" and not (comment and comment.strip()):
        raise bad_request("A comment is required when rejecting")

    ad = _get_adapter(inst.entity_type)
    obj = db.get(ad.model, inst.entity_id)
    tenant = db.get(Tenant, principal.tenant_id)
    settings_ = tenant.settings or {}
    # Segregation of duties (configurable; default on)
    if settings_.get("sod_author_cannot_approve", True) and task.meaning != "author" and getattr(obj, ad.author_attr, None) == principal.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Segregation of duties: the author/executor of a record cannot sign it as reviewer or approver")
    if settings_.get("sod_distinct_signers", True):
        already = db.scalar(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.completed_by == principal.user_id, WorkflowTask.status == "approved"))
        if already:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Segregation of duties: you have already signed another step of this workflow")

    # Content binding: the record must be exactly what was submitted
    current_hash = ad.content_hash(obj)
    if current_hash != inst.record_hash:
        raise conflict("The record changed after submission; the workflow must be restarted")

    auth_method = reauthenticate(db, principal, password, totp_code)
    now = utcnow()
    meaning_text = _meaning_text(db, principal.tenant_id, task.meaning)
    sig = ElectronicSignature(
        id=uuid.uuid4(), tenant_id=principal.tenant_id, signer_id=principal.user_id, signer_name=principal.user.full_name,
        signer_email=principal.user.email, meaning=task.meaning, meaning_text=meaning_text, decision=decision,
        entity_type=inst.entity_type, entity_id=inst.entity_id, entity_version=inst.entity_version,
        record_hash=current_hash, comment=comment, workflow_task_id=task.id, auth_method=auth_method, signed_at=now,
        signature_hash="", extra={"workflow": inst.definition_snapshot.get("name"), "step": task.step_name},
    )
    sig.signature_hash = canonical_hash({"signer": str(sig.signer_id), "meaning": sig.meaning, "decision": decision, "entity": inst.entity_type, "id": str(inst.entity_id), "version": inst.entity_version, "record_hash": current_hash, "at": now.isoformat()})
    db.add(sig)
    task.status = decision
    task.completed_by = principal.user_id
    task.completed_at = now
    task.comment = comment
    task.signature_id = sig.id
    record_event(db, "electronic_signature", inst.entity_type, inst.entity_id, {"meaning": task.meaning, "decision": decision, "signature_id": sig.id, "record_hash": current_hash})

    if decision == "rejected":
        inst.status = "rejected"
        inst.completed_at = now
        for t in db.scalars(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.status.in_(["waiting", "pending"]), WorkflowTask.id != task.id)):
            t.status = "cancelled"
        obj.status = ad.rejected_status
        if ad.on_reject:
            ad.on_reject(db, obj)
        db.flush()
        return task

    db.flush()
    pending_same = db.scalar(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.step_order == inst.current_order, WorkflowTask.status == "pending"))
    if pending_same is None:
        nxt = db.scalars(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.step_order > inst.current_order, WorkflowTask.status == "waiting").order_by(WorkflowTask.step_order)).all()
        if nxt:
            inst.current_order = nxt[0].step_order
            for t in nxt:
                if t.step_order == inst.current_order:
                    t.status = "pending"
        else:
            inst.status = "completed"
            inst.completed_at = now
            obj.status = ad.approved_status
            if ad.on_approve:
                ad.on_approve(db, obj, principal)
            record_event(db, "record_approved", inst.entity_type, inst.entity_id, {"instance_id": inst.id, "version": inst.entity_version})
    db.flush()
    return task


def signatures_for(db: Session, entity_type: str, entity_id: uuid.UUID) -> list[ElectronicSignature]:
    return list(db.scalars(select(ElectronicSignature).where(ElectronicSignature.entity_type == entity_type, ElectronicSignature.entity_id == entity_id).order_by(ElectronicSignature.signed_at)))
