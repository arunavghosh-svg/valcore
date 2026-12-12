"""Test management & execution, evidence attachments, deviations (Phase 2 scope)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import Ctx, check_version, get_or_404, require
from app.core.config import get_settings
from app.core.security import utcnow
from app.models import Attachment, Deviation, Project, TestCase, TestExecution, TestStepResult
from app.models.validation import TEST_APPROACHES, TEST_TYPES
from app.services.audit import record_event
from app.services.common import apply_controlled_update, bad_request, conflict, history, next_code, next_number, snapshot, to_dict
from app.services.storage import storage, store_bytes
from app.services.traceability import create_link, neighbors
from app.services.workflow import signatures_for

router = APIRouter(tags=["test management"])


def _project(ctx: Ctx, pid) -> Project:
    p = get_or_404(ctx.db, Project, pid, ctx.tenant_id, "Project")
    if not ctx.principal.can_access_site(p.site_id):
        raise HTTPException(403, "Project outside your site scope")
    return p


class StepIn(BaseModel):
    instruction: str = Field(min_length=2)
    expected: str = Field(min_length=2)


class TestCaseIn(BaseModel):
    project_id: uuid.UUID
    title: str = Field(min_length=3)
    test_type: str
    approach: str = "scripted"
    objective: str = Field(min_length=5)
    preconditions: str | None = None
    steps: list[StepIn] = []
    acceptance_criteria: str | None = None
    risk_level: str | None = None
    requirement_ids: list[uuid.UUID] = []
    risk_item_ids: list[uuid.UUID] = []


def _validate_tc(test_type, approach, steps):
    if test_type is not None and test_type not in TEST_TYPES:
        raise bad_request(f"test_type must be one of {TEST_TYPES}")
    if approach is not None and approach not in TEST_APPROACHES:
        raise bad_request(f"approach must be one of {TEST_APPROACHES}")
    if approach == "scripted" and steps is not None and not steps:
        raise bad_request("Scripted tests require at least one step")


@router.get("/test-cases")
def list_test_cases(project_id: uuid.UUID, test_type: str | None = None, ctx: Ctx = Depends(require("test.read"))):
    _project(ctx, project_id)
    q = select(TestCase).where(TestCase.tenant_id == ctx.tenant_id, TestCase.project_id == project_id)
    if test_type:
        q = q.where(TestCase.test_type == test_type)
    out = []
    for t in ctx.db.scalars(q.order_by(TestCase.test_code)):
        d = to_dict(t)
        last = ctx.db.scalars(select(TestExecution).where(TestExecution.test_case_id == t.id).order_by(TestExecution.run_number.desc())).first()
        d["latest_execution"] = to_dict(last) if last else None
        d["requirement_count"] = sum(1 for lk in neighbors(ctx.db, ctx.tenant_id, "test_case", t.id) if "requirement" in (lk.source_type, lk.target_type))
        out.append(d)
    return out


@router.post("/test-cases", status_code=201)
def create_test_case(body: TestCaseIn, ctx: Ctx = Depends(require("test.write"))):
    _validate_tc(body.test_type, body.approach, body.steps)
    p = _project(ctx, body.project_id)
    prefix = body.test_type.upper() if body.test_type in ("IQ", "OQ", "PQ", "UAT") else "TC"
    t = TestCase(
        id=uuid.uuid4(), tenant_id=ctx.tenant_id, project_id=p.id, test_code=f"{prefix}-{next_number(ctx.db, ctx.tenant_id, f'test:{p.id}:{prefix}'):03d}",
        title=body.title, test_type=body.test_type, approach=body.approach, objective=body.objective, preconditions=body.preconditions,
        steps=[{"n": i + 1, "instruction": s.instruction, "expected": s.expected} for i, s in enumerate(body.steps)],
        acceptance_criteria=body.acceptance_criteria, risk_level=body.risk_level, created_by=ctx.user_id,
    )
    ctx.db.add(t)
    ctx.db.flush()
    snapshot(ctx.db, t, "test_case", "Created", ctx.user_id)
    for rid in body.requirement_ids:
        create_link(ctx.db, ctx.tenant_id, ctx.user_id, "requirement", rid, "test_case", t.id)
    for rid in body.risk_item_ids:
        create_link(ctx.db, ctx.tenant_id, ctx.user_id, "risk_item", rid, "test_case", t.id)
    return to_dict(t)


@router.get("/test-cases/{tid}")
def get_test_case(tid: uuid.UUID, ctx: Ctx = Depends(require("test.read"))):
    t = get_or_404(ctx.db, TestCase, tid, ctx.tenant_id, "Test case")
    _project(ctx, t.project_id)
    d = to_dict(t)
    d["executions"] = [to_dict(e) for e in ctx.db.scalars(select(TestExecution).where(TestExecution.test_case_id == t.id).order_by(TestExecution.run_number))]
    d["history"] = [to_dict(v) for v in history(ctx.db, "test_case", t.id)]
    d["signatures"] = [to_dict(s) for s in signatures_for(ctx.db, "test_case", t.id)]
    d["links"] = [to_dict(lk) for lk in neighbors(ctx.db, ctx.tenant_id, "test_case", t.id)]
    return d


class TestCaseUpdateIn(BaseModel):
    title: str | None = None
    test_type: str | None = None
    approach: str | None = None
    objective: str | None = None
    preconditions: str | None = None
    steps: list[StepIn] | None = None
    acceptance_criteria: str | None = None
    risk_level: str | None = None
    expected_version: int | None = None
    change_reason: str | None = None


@router.patch("/test-cases/{tid}")
def update_test_case(tid: uuid.UUID, body: TestCaseUpdateIn, ctx: Ctx = Depends(require("test.write"))):
    t = get_or_404(ctx.db, TestCase, tid, ctx.tenant_id, "Test case")
    check_version(t, body.expected_version)
    _validate_tc(body.test_type, body.approach or t.approach, body.steps)
    if ctx.db.scalar(select(TestExecution.id).where(TestExecution.test_case_id == t.id, TestExecution.status == "in_progress").limit(1)):
        raise conflict("A test execution is in progress; complete or void it first")
    changes = body.model_dump(exclude_unset=True, exclude={"expected_version", "change_reason"})
    if "steps" in changes:
        changes["steps"] = [{"n": i + 1, "instruction": s["instruction"], "expected": s["expected"]} for i, s in enumerate(changes["steps"])]
    apply_controlled_update(ctx.db, t, "test_case", changes, reason=body.change_reason, user_id=ctx.user_id)
    return to_dict(t)


# ---------------------------------------------------------------- execution
class ExecutionStartIn(BaseModel):
    environment: str | None = None


@router.post("/test-cases/{tid}/executions", status_code=201)
def start_execution(tid: uuid.UUID, body: ExecutionStartIn, ctx: Ctx = Depends(require("test.execute"))):
    t = get_or_404(ctx.db, TestCase, tid, ctx.tenant_id, "Test case")
    _project(ctx, t.project_id)
    if t.status != "approved":
        raise conflict("Test cases must be approved before formal execution")
    if ctx.db.scalar(select(TestExecution.id).where(TestExecution.test_case_id == t.id, TestExecution.status == "in_progress").limit(1)):
        raise conflict("An execution of this test is already in progress")
    run = (ctx.db.scalar(select(func.max(TestExecution.run_number)).where(TestExecution.test_case_id == t.id)) or 0) + 1
    ex = TestExecution(id=uuid.uuid4(), tenant_id=ctx.tenant_id, test_case_id=t.id, project_id=t.project_id, test_case_version=t.version, run_number=run, environment=body.environment, status="in_progress", executed_by=ctx.user_id, started_at=utcnow())
    ctx.db.add(ex)
    ctx.db.flush()
    steps = t.steps or [{"n": 1, "instruction": t.objective, "expected": t.acceptance_criteria or "Objective met"}]
    for s in steps:
        ctx.db.add(TestStepResult(tenant_id=ctx.tenant_id, execution_id=ex.id, step_number=int(s["n"]), instruction=s["instruction"], expected_result=s["expected"]))
    create_link(ctx.db, ctx.tenant_id, ctx.user_id, "test_case", t.id, "test_execution", ex.id)
    return _exec_dict(ctx, ex)


def _exec_dict(ctx: Ctx, ex: TestExecution) -> dict:
    d = to_dict(ex)
    d["steps"] = [to_dict(s) for s in ctx.db.scalars(select(TestStepResult).where(TestStepResult.execution_id == ex.id).order_by(TestStepResult.step_number))]
    d["attachments"] = [to_dict(a) for a in ctx.db.scalars(select(Attachment).where(Attachment.entity_type.in_(["test_execution", "test_step_result"]), Attachment.entity_id.in_([ex.id] + [uuid.UUID(s["id"]) for s in d["steps"]])))]
    d["signatures"] = [to_dict(s) for s in signatures_for(ctx.db, "test_execution", ex.id)]
    tc = ctx.db.get(TestCase, ex.test_case_id)
    d["test_case"] = {"id": str(tc.id), "test_code": tc.test_code, "title": tc.title, "objective": tc.objective, "preconditions": tc.preconditions, "acceptance_criteria": tc.acceptance_criteria, "test_type": tc.test_type}
    return d


@router.get("/executions/{eid}")
def get_execution(eid: uuid.UUID, ctx: Ctx = Depends(require("test.read"))):
    ex = get_or_404(ctx.db, TestExecution, eid, ctx.tenant_id, "Execution")
    return _exec_dict(ctx, ex)


@router.get("/executions")
def list_executions(project_id: uuid.UUID, ctx: Ctx = Depends(require("test.read"))):
    _project(ctx, project_id)
    out = []
    for ex in ctx.db.scalars(select(TestExecution).where(TestExecution.project_id == project_id).order_by(TestExecution.started_at.desc())):
        d = to_dict(ex)
        tc = ctx.db.get(TestCase, ex.test_case_id)
        d["test_code"], d["test_title"] = tc.test_code, tc.title
        out.append(d)
    return out


class StepResultIn(BaseModel):
    actual_result: str = Field(min_length=1)
    outcome: str  # pass | fail | na


@router.put("/executions/{eid}/steps/{step_number}")
def record_step(eid: uuid.UUID, step_number: int, body: StepResultIn, ctx: Ctx = Depends(require("test.execute"))):
    ex = get_or_404(ctx.db, TestExecution, eid, ctx.tenant_id, "Execution")
    if ex.status != "in_progress":
        raise conflict("Execution is not in progress; recorded results are locked")
    if ex.executed_by != ctx.user_id:
        raise HTTPException(403, "Only the tester who started the execution can record results (attributability)")
    if body.outcome not in ("pass", "fail", "na"):
        raise bad_request("outcome must be pass, fail or na")
    st = ctx.db.scalar(select(TestStepResult).where(TestStepResult.execution_id == ex.id, TestStepResult.step_number == step_number))
    if st is None:
        raise HTTPException(404, "Step not found")
    if st.outcome is not None:
        ctx.db.info["change_reason"] = "Correction of recorded step result (prior value retained in audit trail)"
    st.actual_result, st.outcome, st.executed_by, st.executed_at = body.actual_result, body.outcome, ctx.user_id, utcnow()
    return to_dict(st)


class DeviationFromStepIn(BaseModel):
    title: str = Field(min_length=3)
    description: str = Field(min_length=5)
    severity: str = "minor"


@router.post("/executions/{eid}/steps/{step_number}/deviation", status_code=201)
def raise_step_deviation(eid: uuid.UUID, step_number: int, body: DeviationFromStepIn, ctx: Ctx = Depends(require("deviation.write"))):
    ex = get_or_404(ctx.db, TestExecution, eid, ctx.tenant_id, "Execution")
    st = ctx.db.scalar(select(TestStepResult).where(TestStepResult.execution_id == ex.id, TestStepResult.step_number == step_number))
    if st is None:
        raise HTTPException(404, "Step not found")
    if st.deviation_id:
        raise conflict("A deviation is already linked to this step")
    d = _new_deviation(ctx, ex.project_id, body.title, body.description, body.severity)
    st.deviation_id = d.id
    create_link(ctx.db, ctx.tenant_id, ctx.user_id, "test_execution", ex.id, "deviation", d.id)
    return to_dict(d)


class CompleteIn(BaseModel):
    notes: str | None = None


@router.post("/executions/{eid}/complete")
def complete_execution(eid: uuid.UUID, body: CompleteIn, ctx: Ctx = Depends(require("test.execute"))):
    ex = get_or_404(ctx.db, TestExecution, eid, ctx.tenant_id, "Execution")
    if ex.status != "in_progress":
        raise conflict("Execution is not in progress")
    if ex.executed_by != ctx.user_id:
        raise HTTPException(403, "Only the tester can complete the execution")
    steps = list(ctx.db.scalars(select(TestStepResult).where(TestStepResult.execution_id == ex.id)))
    missing = [s.step_number for s in steps if s.outcome is None]
    if missing:
        raise bad_request(f"Steps without recorded results: {missing}")
    failed = [s for s in steps if s.outcome == "fail"]
    undocumented = [s.step_number for s in failed if s.deviation_id is None]
    if undocumented:
        raise bad_request(f"Failed steps must reference a deviation: {undocumented}")
    ex.result = "fail" if failed else "pass"
    ex.status = "executed"
    ex.completed_at = utcnow()
    ex.notes = body.notes
    ex.version += 1
    return _exec_dict(ctx, ex)


class VoidIn(BaseModel):
    reason: str = Field(min_length=5)


@router.post("/executions/{eid}/void")
def void_execution(eid: uuid.UUID, body: VoidIn, ctx: Ctx = Depends(require("test.review"))):
    ex = get_or_404(ctx.db, TestExecution, eid, ctx.tenant_id, "Execution")
    if ex.status in ("reviewed", "voided", "in_review"):
        raise conflict(f"Execution is {ex.status} and cannot be voided")
    ex.status = "voided"
    ctx.db.info["change_reason"] = body.reason
    record_event(ctx.db, "execution_voided", "test_executions", ex.id, {}, reason=body.reason)
    return to_dict(ex)


# ---------------------------------------------------------------- attachments / evidence
ATTACHABLE = {"test_execution": TestExecution, "test_step_result": TestStepResult, "deviation": Deviation, "test_case": TestCase}


@router.post("/attachments", status_code=201)
async def upload(entity_type: str = Form(...), entity_id: uuid.UUID = Form(...), description: str | None = Form(None), file: UploadFile = File(...), ctx: Ctx = Depends(require("test.execute"))):
    if entity_type not in ATTACHABLE:
        raise bad_request(f"Attachments are supported for {sorted(ATTACHABLE)}")
    obj = get_or_404(ctx.db, ATTACHABLE[entity_type], entity_id, ctx.tenant_id, entity_type)
    ex = obj if isinstance(obj, TestExecution) else (ctx.db.get(TestExecution, obj.execution_id) if isinstance(obj, TestStepResult) else None)
    if ex is not None and ex.status != "in_progress":
        raise conflict("Evidence can only be attached while the execution is in progress")
    data = await file.read()
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise bad_request("File exceeds the maximum upload size")
    if not data:
        raise bad_request("Empty file")
    key, sha = store_bytes(ctx.tenant_id, data, file.content_type or "application/octet-stream")
    a = Attachment(tenant_id=ctx.tenant_id, entity_type=entity_type, entity_id=entity_id, filename=(file.filename or "evidence")[:300], content_type=file.content_type or "application/octet-stream", size_bytes=len(data), sha256=sha, storage_key=key, description=description, uploaded_by=ctx.user_id, uploaded_at=utcnow())
    ctx.db.add(a)
    ctx.db.flush()
    return to_dict(a)


@router.get("/attachments/{aid}")
def download(aid: uuid.UUID, ctx: Ctx = Depends(require("test.read"))):
    import hashlib

    a = get_or_404(ctx.db, Attachment, aid, ctx.tenant_id, "Attachment")
    data = storage().get(a.storage_key)
    if hashlib.sha256(data).hexdigest() != a.sha256:
        raise HTTPException(500, "Integrity check failed: stored evidence does not match its recorded SHA-256")
    return Response(content=data, media_type=a.content_type, headers={"Content-Disposition": f'attachment; filename="{a.filename}"', "X-Content-SHA256": a.sha256})


# ---------------------------------------------------------------- deviations (basic; full CAPA workflow = Phase 3)
def _new_deviation(ctx: Ctx, project_id, title, description, severity) -> Deviation:
    if severity not in ("critical", "major", "minor"):
        raise bad_request("severity must be critical, major or minor")
    d = Deviation(id=uuid.uuid4(), tenant_id=ctx.tenant_id, deviation_code=next_code(ctx.db, ctx.tenant_id, "deviation", "DEV"), project_id=project_id, title=title, description=description, severity=severity, identified_at=utcnow(), identified_by=ctx.user_id)
    ctx.db.add(d)
    ctx.db.flush()
    return d


class DeviationIn(BaseModel):
    project_id: uuid.UUID | None = None
    title: str = Field(min_length=3)
    description: str = Field(min_length=5)
    severity: str = "minor"


@router.get("/deviations")
def list_deviations(project_id: uuid.UUID | None = None, status: str | None = None, ctx: Ctx = Depends(require("deviation.read"))):
    q = select(Deviation).where(Deviation.tenant_id == ctx.tenant_id)
    if project_id:
        q = q.where(Deviation.project_id == project_id)
    if status:
        q = q.where(Deviation.status == status)
    return [to_dict(d) for d in ctx.db.scalars(q.order_by(Deviation.deviation_code.desc()))]


@router.post("/deviations", status_code=201)
def create_deviation(body: DeviationIn, ctx: Ctx = Depends(require("deviation.write"))):
    if body.project_id:
        _project(ctx, body.project_id)
    return to_dict(_new_deviation(ctx, body.project_id, body.title, body.description, body.severity))


class DeviationUpdateIn(BaseModel):
    impact_assessment: str | None = None
    root_cause: str | None = None
    severity: str | None = None
    expected_version: int | None = None


@router.patch("/deviations/{did}")
def update_deviation(did: uuid.UUID, body: DeviationUpdateIn, ctx: Ctx = Depends(require("deviation.write"))):
    d = get_or_404(ctx.db, Deviation, did, ctx.tenant_id, "Deviation")
    check_version(d, body.expected_version)
    if d.status == "closed":
        raise conflict("Closed deviations cannot be edited")
    if body.severity and body.severity not in ("critical", "major", "minor"):
        raise bad_request("Invalid severity")
    for k, v in body.model_dump(exclude_unset=True, exclude={"expected_version"}).items():
        setattr(d, k, v)
    d.version += 1
    return to_dict(d)


@router.get("/deviations/{did}")
def get_deviation(did: uuid.UUID, ctx: Ctx = Depends(require("deviation.read"))):
    d = get_or_404(ctx.db, Deviation, did, ctx.tenant_id, "Deviation")
    out = to_dict(d)
    out["links"] = [to_dict(lk) for lk in neighbors(ctx.db, ctx.tenant_id, "deviation", d.id)]
    out["workflow_note"] = "Investigation, CAPA and QA-closure workflow are scheduled for Phase 3 and are not yet available."
    return out
