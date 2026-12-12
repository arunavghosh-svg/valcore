"""AI Validation Copilot and controlled knowledge base."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.ai import copilot
from app.ai.providers import provider_status
from app.ai.rag import add_knowledge, retrieve
from app.api.deps import Ctx, get_or_404, require
from app.models import AIGeneration, KnowledgeDocument
from app.services.common import bad_request, to_dict

router = APIRouter(prefix="/ai", tags=["ai copilot"])

GOVERNANCE = [
    "AI never approves or signs GxP records; approval requires human electronic signatures through the workflow engine.",
    "AI output is stored with provider, model, prompt version, timestamp, inputs and retrieved sources.",
    "Accepted AI output is created only as DRAFT records flagged as AI-assisted.",
    "Regulatory citations are validated against the controlled knowledge base; unverifiable citations are removed or flagged.",
    "Every AI interaction, acceptance and rejection is written to the audit trail.",
]


@router.get("/status")
def status(ctx: Ctx = Depends(require("ai.use"))):
    return {**provider_status(), "governance": GOVERNANCE, "rule_based_tasks_available": ["completeness_check", "trace_gaps"]}


def _gen(g: AIGeneration) -> dict:
    d = to_dict(g)
    d["ai_generated"] = True
    return d


class UrsIn(BaseModel):
    project_id: uuid.UUID
    description: str = Field(min_length=30)


@router.post("/urs")
def urs(body: UrsIn, ctx: Ctx = Depends(require("ai.use"))):
    return _gen(copilot.generate_urs(ctx.db, ctx.principal, body.project_id, body.description))


class TestsIn(BaseModel):
    project_id: uuid.UUID
    requirement_ids: list[uuid.UUID] | None = None


@router.post("/tests")
def tests(body: TestsIn, ctx: Ctx = Depends(require("ai.use"))):
    return _gen(copilot.generate_tests(ctx.db, ctx.principal, body.project_id, body.requirement_ids))


class RisksIn(BaseModel):
    risk_assessment_id: uuid.UUID


@router.post("/risks")
def risks(body: RisksIn, ctx: Ctx = Depends(require("ai.use"))):
    return _gen(copilot.recommend_risks(ctx.db, ctx.principal, body.risk_assessment_id))


class QuestionIn(BaseModel):
    question: str = Field(min_length=10)


@router.post("/regulatory")
def regulatory(body: QuestionIn, ctx: Ctx = Depends(require("ai.use"))):
    return _gen(copilot.regulatory_qa(ctx.db, ctx.principal, body.question))


class DocIn(BaseModel):
    document_id: uuid.UUID


@router.post("/consistency")
def consistency(body: DocIn, ctx: Ctx = Depends(require("ai.use"))):
    return _gen(copilot.consistency_check(ctx.db, ctx.principal, body.document_id))


class ProjectIn(BaseModel):
    project_id: uuid.UUID


@router.post("/completeness")
def completeness(body: ProjectIn, ctx: Ctx = Depends(require("ai.use"))):
    return _gen(copilot.completeness_check(ctx.db, ctx.principal, body.project_id))


@router.get("/generations")
def generations(project_id: uuid.UUID | None = None, status: str | None = None, ctx: Ctx = Depends(require("ai.use"))):
    q = select(AIGeneration).where(AIGeneration.tenant_id == ctx.tenant_id)
    if project_id:
        q = q.where(AIGeneration.project_id == project_id)
    if status:
        q = q.where(AIGeneration.status == status)
    return [_gen(g) for g in ctx.db.scalars(q.order_by(AIGeneration.created_at.desc()).limit(200))]


@router.get("/generations/{gid}")
def generation(gid: uuid.UUID, ctx: Ctx = Depends(require("ai.use"))):
    return _gen(get_or_404(ctx.db, AIGeneration, gid, ctx.tenant_id, "Generation"))


class ReviewIn(BaseModel):
    decision: str
    comment: str | None = None
    selected_indices: list[int] | None = None
    risk_assessment_id: uuid.UUID | None = None


@router.post("/generations/{gid}/review")
def review(gid: uuid.UUID, body: ReviewIn, ctx: Ctx = Depends(require("ai.review"))):
    return _gen(copilot.review_generation(ctx.db, ctx.principal, gid, body.decision, body.comment, body.selected_indices, body.risk_assessment_id))


# ---------------------------------------------------------------- knowledge base
@router.get("/knowledge")
def knowledge(source_type: str | None = None, ctx: Ctx = Depends(require("ai.use"))):
    q = select(KnowledgeDocument).where(or_(KnowledgeDocument.tenant_id == ctx.tenant_id, KnowledgeDocument.tenant_id.is_(None)))
    if source_type:
        q = q.where(KnowledgeDocument.source_type == source_type)
    return [{**to_dict(k, exclude=("content",)), "scope": "platform" if k.tenant_id is None else "organisation", "content_preview": k.content[:300]} for k in ctx.db.scalars(q.order_by(KnowledgeDocument.source_type, KnowledgeDocument.reference))]


class KnowledgeIn(BaseModel):
    source_type: str
    reference: str
    title: str
    source_version: str
    content: str = Field(min_length=50)
    authority: str | None = None
    url: str | None = None
    effective_date: date | None = None
    content_note: str | None = None


@router.post("/knowledge", status_code=201)
def add_kb(body: KnowledgeIn, ctx: Ctx = Depends(require("kb.manage"))):
    if body.source_type not in ("regulation", "guidance", "standard", "sop", "policy", "template"):
        raise bad_request("Invalid source type")
    if ctx.db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.tenant_id == ctx.tenant_id, KnowledgeDocument.reference == body.reference, KnowledgeDocument.source_version == body.source_version)):
        raise HTTPException(409, "This reference/version already exists; add a new version instead")
    kd = add_knowledge(ctx.db, tenant_id=ctx.tenant_id, **body.model_dump())
    return to_dict(kd)


class RetireIn(BaseModel):
    reason: str = Field(min_length=5)


@router.post("/knowledge/{kid}/retire")
def retire_kb(kid: uuid.UUID, body: RetireIn, ctx: Ctx = Depends(require("kb.manage"))):
    kd = get_or_404(ctx.db, KnowledgeDocument, kid, ctx.tenant_id, "Knowledge document")
    kd.status = "retired"
    ctx.db.info["change_reason"] = body.reason
    return to_dict(kd, exclude=("content",))


@router.get("/knowledge/search")
def search(q: str, ctx: Ctx = Depends(require("ai.use"))):
    return retrieve(ctx.db, ctx.tenant_id, q, k=8)
