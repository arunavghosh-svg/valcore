"""Bidirectional traceability engine.

Links are stored once (source -> target) and queried in both directions. The engine
builds requirement-centric trace matrices, graph drill-downs from any record and
gap analyses (orphans, untested critical requirements, unresolved risks, failed tests
without deviations).
"""
from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models import (
    Deviation,
    Document,
    GxPAssessment,
    Requirement,
    RiskAssessment,
    RiskItem,
    TestCase,
    TestExecution,
    TestStepResult,
    TraceLink,
)
from app.services.common import bad_request, conflict
from app.services.risk import is_acceptable

ENTITY_MODELS = {
    "requirement": Requirement,
    "risk_item": RiskItem,
    "test_case": TestCase,
    "test_execution": TestExecution,
    "deviation": Deviation,
    "document": Document,
    "gxp_assessment": GxPAssessment,
}

# Allowed link directions (source -> target) and default link type
ALLOWED = {
    ("gxp_assessment", "requirement"): "derives",
    ("requirement", "requirement"): "derives",
    ("requirement", "risk_item"): "analysed_by",
    ("risk_item", "requirement"): "mitigated_by",
    ("requirement", "test_case"): "verified_by",
    ("risk_item", "test_case"): "verified_by",
    ("test_case", "test_execution"): "executed_as",
    ("test_execution", "deviation"): "raised",
    ("test_case", "deviation"): "raised",
    ("requirement", "deviation"): "impacted_by",
    ("document", "requirement"): "documents",
    ("document", "test_case"): "documents",
    ("document", "risk_item"): "documents",
    ("document", "document"): "references",
}


def label_of(obj) -> str:
    for attr in ("req_code", "risk_code", "test_code", "deviation_code", "doc_number", "assessment_code"):
        if hasattr(obj, attr):
            code = getattr(obj, attr)
            title = getattr(obj, "title", None) or getattr(obj, "hazard", "")
            return f"{code} – {title}"[:200]
    if isinstance(obj, TestExecution):
        return f"Run {obj.run_number} ({obj.result or obj.status})"
    return str(obj.id)


def create_link(db: Session, tenant_id, user_id, source_type, source_id, target_type, target_id, link_type=None, project_id=None) -> TraceLink:
    key = (source_type, target_type)
    if key not in ALLOWED:
        raise bad_request(f"Trace link {source_type} → {target_type} is not allowed")
    if source_type == target_type and source_id == target_id:
        raise bad_request("A record cannot be linked to itself")
    for t, i in ((source_type, source_id), (target_type, target_id)):
        obj = db.get(ENTITY_MODELS[t], i)
        if obj is None or obj.tenant_id != tenant_id:
            raise bad_request(f"{t} {i} not found")
        project_id = project_id or getattr(obj, "project_id", None)
    existing = db.scalar(select(TraceLink).where(TraceLink.source_type == source_type, TraceLink.source_id == source_id, TraceLink.target_type == target_type, TraceLink.target_id == target_id))
    if existing:
        raise conflict("Trace link already exists")
    link = TraceLink(tenant_id=tenant_id, project_id=project_id, source_type=source_type, source_id=source_id, target_type=target_type, target_id=target_id, link_type=link_type or ALLOWED[key], created_by=user_id, created_at=utcnow())
    db.add(link)
    db.flush()
    return link


def _neighbors_index(db: Session, project_id: uuid.UUID | None, tenant_id) -> dict[tuple[str, uuid.UUID], set[tuple[str, uuid.UUID]]]:
    q = select(TraceLink).where(TraceLink.tenant_id == tenant_id)
    if project_id:
        q = q.where(TraceLink.project_id == project_id)
    idx: dict = defaultdict(set)
    for link in db.scalars(q):
        idx[(link.source_type, link.source_id)].add((link.target_type, link.target_id))
        idx[(link.target_type, link.target_id)].add((link.source_type, link.source_id))
    return idx


def neighbors(db: Session, tenant_id, entity_type: str, entity_id: uuid.UUID) -> list[TraceLink]:
    return list(db.scalars(select(TraceLink).where(TraceLink.tenant_id == tenant_id, or_((TraceLink.source_type == entity_type) & (TraceLink.source_id == entity_id), (TraceLink.target_type == entity_type) & (TraceLink.target_id == entity_id)))))


def drilldown(db: Session, tenant_id, entity_type: str, entity_id: uuid.UUID, depth: int = 3) -> dict:
    if entity_type not in ENTITY_MODELS:
        raise bad_request("Unknown entity type")
    root = db.get(ENTITY_MODELS[entity_type], entity_id)
    if root is None or root.tenant_id != tenant_id:
        raise bad_request("Record not found")
    nodes = {(entity_type, entity_id): {"type": entity_type, "id": str(entity_id), "label": label_of(root), "status": getattr(root, "status", None), "depth": 0}}
    edges = []
    frontier = [(entity_type, entity_id)]
    for d in range(1, depth + 1):
        nxt = []
        for t, i in frontier:
            for link in neighbors(db, tenant_id, t, i):
                other = (link.target_type, link.target_id) if (link.source_type, link.source_id) == (t, i) else (link.source_type, link.source_id)
                edges.append({"source": f"{link.source_type}:{link.source_id}", "target": f"{link.target_type}:{link.target_id}", "link_type": link.link_type, "id": str(link.id)})
                if other not in nodes and other[0] in ENTITY_MODELS:
                    obj = db.get(ENTITY_MODELS[other[0]], other[1])
                    if obj is not None:
                        nodes[other] = {"type": other[0], "id": str(other[1]), "label": label_of(obj), "status": getattr(obj, "status", None), "result": getattr(obj, "result", None), "depth": d}
                        nxt.append(other)
        frontier = nxt
    uniq = {e["id"]: e for e in edges}
    return {"root": f"{entity_type}:{entity_id}", "nodes": list(nodes.values()), "edges": list(uniq.values())}


def build_matrix(db: Session, tenant_id, project_id: uuid.UUID) -> dict:
    idx = _neighbors_index(db, project_id, tenant_id)
    reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == project_id, Requirement.status != "obsolete").order_by(Requirement.spec_type, Requirement.req_code)))
    tests = {t.id: t for t in db.scalars(select(TestCase).where(TestCase.project_id == project_id, TestCase.status != "obsolete"))}
    execs_by_test: dict = defaultdict(list)
    for e in db.scalars(select(TestExecution).where(TestExecution.project_id == project_id, TestExecution.status != "voided").order_by(TestExecution.run_number)):
        execs_by_test[e.test_case_id].append(e)
    risk_assessments = {ra.id: ra for ra in db.scalars(select(RiskAssessment).where(RiskAssessment.project_id == project_id))}
    risks = {r.id: r for r in db.scalars(select(RiskItem).where(RiskItem.assessment_id.in_(list(risk_assessments) or [uuid.uuid4()])))}
    devs = {d.id: d for d in db.scalars(select(Deviation).where(Deviation.project_id == project_id))}

    def linked(t, i, want):
        return [oid for (ot, oid) in idx.get((t, i), set()) if ot == want]

    rows = []
    gaps = {"orphaned_requirements": [], "untested_critical_requirements": [], "requirements_without_passed_test": [], "unresolved_risks": [], "risks_without_verification": [], "tests_without_requirement": [], "failed_executions_without_deviation": [], "open_deviations": []}
    for r in reqs:
        r_tests = [tests[t] for t in linked("requirement", r.id, "test_case") if t in tests]
        r_risks = [risks[x] for x in linked("requirement", r.id, "risk_item") if x in risks]
        r_devs = [devs[x] for x in linked("requirement", r.id, "deviation") if x in devs]
        test_cells = []
        verified = False
        for t in r_tests:
            ex = execs_by_test.get(t.id, [])
            latest = ex[-1] if ex else None
            for e in ex:
                for d in linked("test_execution", e.id, "deviation"):
                    if d in devs and devs[d] not in r_devs:
                        r_devs.append(devs[d])
            if latest and latest.status == "reviewed" and latest.result in ("pass", "pass_with_deviation"):
                verified = True
            test_cells.append({"id": str(t.id), "code": t.test_code, "title": t.title, "type": t.test_type, "status": t.status, "latest_result": latest.result if latest else None, "latest_status": latest.status if latest else None})
        row = {
            "requirement": {"id": str(r.id), "code": r.req_code, "title": r.title, "spec_type": r.spec_type, "criticality": r.criticality, "gxp_impact": r.gxp_impact, "status": r.status, "risk_level": r.risk_level},
            "risks": [{"id": str(x.id), "code": x.risk_code, "hazard": x.hazard, "initial_level": x.initial_level, "residual_level": x.residual_level, "acceptance": x.acceptance_status} for x in r_risks],
            "tests": test_cells,
            "deviations": [{"id": str(d.id), "code": d.deviation_code, "status": d.status, "severity": d.severity} for d in r_devs],
            "verified": verified,
        }
        rows.append(row)
        ref = {"id": str(r.id), "code": r.req_code, "title": r.title}
        if not r_tests and not r_risks and not idx.get(("requirement", r.id)):
            gaps["orphaned_requirements"].append(ref)
        if (r.criticality == "high" or (r.risk_level in ("high", "critical"))) and not r_tests:
            gaps["untested_critical_requirements"].append(ref)
        if r_tests and not verified:
            gaps["requirements_without_passed_test"].append(ref)

    for x in risks.values():
        ra = risk_assessments[x.assessment_id]
        acceptable = is_acceptable(ra.methodology_snapshot, x.residual_level)
        if x.acceptance_status != "accepted" and not acceptable:
            gaps["unresolved_risks"].append({"id": str(x.id), "code": x.risk_code, "hazard": x.hazard, "residual_level": x.residual_level, "acceptance": x.acceptance_status})
        if x.initial_level in ("high", "critical") and not linked("risk_item", x.id, "test_case") and not any(linked("requirement", rq, "test_case") for rq in linked("risk_item", x.id, "requirement")):
            gaps["risks_without_verification"].append({"id": str(x.id), "code": x.risk_code, "hazard": x.hazard})
    for t in tests.values():
        if not linked("test_case", t.id, "requirement") and not linked("test_case", t.id, "risk_item"):
            gaps["tests_without_requirement"].append({"id": str(t.id), "code": t.test_code, "title": t.title})
        for e in execs_by_test.get(t.id, []):
            if e.result == "fail":
                has_dev = linked("test_execution", e.id, "deviation") or db.scalar(select(TestStepResult.id).where(TestStepResult.execution_id == e.id, TestStepResult.deviation_id.is_not(None)).limit(1))
                if not has_dev:
                    gaps["failed_executions_without_deviation"].append({"id": str(e.id), "code": t.test_code, "run": e.run_number})
    for d in devs.values():
        if d.status not in ("closed", "cancelled"):
            gaps["open_deviations"].append({"id": str(d.id), "code": d.deviation_code, "title": d.title, "severity": d.severity})

    total = len(reqs)
    tested = sum(1 for r in rows if r["tests"])
    verified = sum(1 for r in rows if r["verified"])
    return {
        "project_id": str(project_id),
        "generated_at": utcnow().isoformat(),
        "summary": {
            "requirements": total,
            "with_tests": tested,
            "verified": verified,
            "test_coverage_pct": round(100 * tested / total, 1) if total else 0.0,
            "verification_pct": round(100 * verified / total, 1) if total else 0.0,
            "risks": len(risks),
            "test_cases": len(tests),
            "gap_count": sum(len(v) for k, v in gaps.items() if k != "open_deviations"),
        },
        "rows": rows,
        "gaps": gaps,
    }
