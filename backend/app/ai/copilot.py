"""AI Validation Copilot with governance controls.

Governance implemented here:
* every interaction is persisted (model, provider, prompt key + version, timestamp,
  inputs, retrieved sources, raw output, citation check, reviewer decision);
* AI output is never applied automatically: a human with ``ai.review`` accepts or
  rejects it, and accepted content is created only as DRAFT records flagged with the
  generation id, which must then pass the normal approval workflow with human
  e-signatures;
* citations are validated against the retrieved controlled sources; invalid source ids
  are removed (and reported) and regulatory-looking references that do not appear in
  any retrieved source are flagged as unverified;
* rule-based checks (completeness, traceability gaps) are labelled ``engine=rules``.
"""
from __future__ import annotations

import json
import re
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.prompts import GOVERNANCE_PREAMBLE, PROMPTS
from app.ai.providers import AINotConfigured, AIProviderError, get_provider
from app.ai.rag import retrieve
from app.api.deps import Principal
from app.core.security import utcnow
from app.models import (
    AIGeneration,
    Document,
    DocumentType,
    DocumentVersion,
    GxPAssessment,
    GxPSystem,
    Project,
    ProjectTemplate,
    Requirement,
    RiskAssessment,
    RiskItem,
    TestCase,
    TestExecution,
)
from app.services.audit import record_event
from app.services.common import bad_request, conflict, next_number, snapshot
from app.services.risk import score
from app.services.traceability import build_matrix, create_link

_SRC = re.compile(r"\[(S\d+)\]")
_REG_MENTION = re.compile(r"(21\s*CFR\s*(?:Part\s*)?\d+(?:\.\d+)?(?:\([a-z0-9]+\))*|Annex\s*\d+(?:\s*§?\s*\d+(?:\.\d+)?)?|ICH\s*Q\d+(?:\(R\d\))?|GAMP\s*5|EU\s*GMP\s*Chapter\s*\d+)", re.I)


def _fmt_sources(sources: list[dict]) -> str:
    if not sources:
        return "(no controlled sources retrieved)"
    return "\n\n".join(f"[{s['source_id']}] {s['reference']} — {s['title']} (v{s['source_version']}, {s['source_type']})\n{s['text']}" for s in sources)


def _parse_json(text: str) -> dict:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start >= 0 and end > start:
            return json.loads(t[start : end + 1])
        raise


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s.lower())


def check_citations(output: dict, raw: str, sources: list[dict]) -> tuple[dict, dict]:
    valid = {s["source_id"] for s in sources}
    used = set(_SRC.findall(raw))
    invalid = sorted(used - valid)
    removed = 0

    def clean(o):
        nonlocal removed
        if isinstance(o, dict):
            out = {}
            for k, v in o.items():
                if k in ("citations", "cited_sources") and isinstance(v, list):
                    kept = [c for c in v if c in valid]
                    removed += len(v) - len(kept)
                    out[k] = kept
                else:
                    out[k] = clean(v)
            return out
        if isinstance(o, list):
            return [clean(x) for x in o]
        if isinstance(o, str) and invalid:
            for bad in invalid:
                o = o.replace(f"[{bad}]", "[citation removed: not a controlled source]")
            return o
        return o

    cleaned = clean(output)
    corpus = _norm(" ".join(f"{s['reference']} {s['text']}" for s in sources))
    mentions = sorted({m.strip() for m in _REG_MENTION.findall(raw)})
    unverified = [m for m in mentions if _norm(m) not in corpus]
    return cleaned, {
        "valid_source_ids": sorted(valid), "cited": sorted(used & valid), "invalid_citations": invalid,
        "removed_citation_entries": removed, "regulatory_mentions": mentions, "unverified_regulatory_mentions": unverified,
        "passed": not invalid and not unverified,
    }


def _new_generation(principal: Principal, task: str, engine: str, provider: str, model: str, prompt_key: str, prompt_version: str, project_id, inp: dict, sources: list) -> AIGeneration:
    return AIGeneration(id=uuid.uuid4(), tenant_id=principal.tenant_id, task=task, engine=engine, provider=provider, model=model, prompt_key=prompt_key, prompt_version=prompt_version, project_id=project_id, input=inp, sources=sources, requested_by=principal.user_id, created_at=utcnow(), status="pending_review")


def run_llm_task(db: Session, principal: Principal, *, task: str, prompt_key: str, variables: dict, sources: list[dict], project_id=None, inp: dict) -> AIGeneration:
    tpl = PROMPTS[prompt_key]
    user_prompt = tpl["user"].format(**variables, sources=_fmt_sources(sources))
    try:
        provider = get_provider()
    except AINotConfigured as exc:
        gen = _new_generation(principal, task, "llm", "none", "none", prompt_key, tpl["version"], project_id, inp, sources)
        gen.status, gen.error = "failed", str(exc)
        db.add(gen)
        db.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI provider not configured: {exc}") from exc
    gen = _new_generation(principal, task, "llm", provider.name, getattr(provider, "model", "unknown"), prompt_key, tpl["version"], project_id, inp, sources)
    db.add(gen)
    try:
        res = provider.complete(GOVERNANCE_PREAMBLE, user_prompt)
        gen.model, gen.usage, gen.output_text = res.model, res.usage, res.text
        parsed = _parse_json(res.text)
    except (AIProviderError, json.JSONDecodeError, ValueError) as exc:
        gen.status = "failed"
        gen.error = f"{type(exc).__name__}: {exc}"
        record_event(db, "ai_generation_failed", "ai_generations", gen.id, {"task": task, "error": gen.error})
        db.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"AI generation failed: {gen.error} (generation {gen.id} recorded)") from exc
    cleaned, check = check_citations(parsed, res.text, sources)
    gen.output = cleaned
    gen.citation_check = check
    if task == "regulatory_qa" and sources:
        cited = [s for s in sources if s["source_id"] in check["cited"]]
        base = sum(s["term_coverage"] for s in cited) / len(cited) if cited else 0.0
        gen.confidence = round(base * (1.0 if check["passed"] else 0.5) * (0.5 if parsed.get("insufficient_sources") else 1.0), 2)
        gen.confidence_basis = "Heuristic: query-term coverage of cited controlled sources, penalised for invalid/unverified citations. Not a probability of correctness."
    else:
        gen.confidence = None
        gen.confidence_basis = "No numeric confidence: not meaningful for generative drafting. Mandatory human review applies."
    record_event(db, "ai_generation", "ai_generations", gen.id, {"task": task, "provider": gen.provider, "model": gen.model, "prompt": f"{prompt_key}@{tpl['version']}", "citation_check_passed": check["passed"]})
    db.flush()
    return gen


# ---------------------------------------------------------------- task builders
def generate_urs(db, principal, project_id, description: str) -> AIGeneration:
    project = _project(db, principal, project_id)
    system = db.get(GxPSystem, project.system_id) if project.system_id else None
    sys_desc = f"{system.name} ({system.system_type}, GAMP cat {system.gamp_category}); intended use: {system.intended_use}" if system else "Not specified"
    sources = retrieve(db, principal.tenant_id, f"{description} requirements audit trail data integrity electronic records access", k=6)
    return run_llm_task(db, principal, task="urs_generation", prompt_key="urs_generation", variables={"system": sys_desc, "description": description}, sources=sources, project_id=project.id, inp={"description": description})


def generate_tests(db, principal, project_id, requirement_ids: list[uuid.UUID] | None) -> AIGeneration:
    project = _project(db, principal, project_id)
    q = select(Requirement).where(Requirement.project_id == project.id, Requirement.status == "approved")
    if requirement_ids:
        q = q.where(Requirement.id.in_(requirement_ids))
    reqs = list(db.scalars(q.order_by(Requirement.req_code)))
    if not reqs:
        raise bad_request("Test generation requires APPROVED requirements")
    text = "\n".join(f"{r.req_code} [{r.criticality}, risk {r.risk_level or 'n/a'}]: {r.description} | Acceptance: {r.acceptance_criteria or '-'}" for r in reqs)
    return run_llm_task(db, principal, task="test_generation", prompt_key="test_generation", variables={"strategy": project.validation_strategy, "requirements": text}, sources=[], project_id=project.id, inp={"requirement_ids": [str(r.id) for r in reqs]})


def recommend_risks(db, principal, risk_assessment_id) -> AIGeneration:
    ra = db.get(RiskAssessment, risk_assessment_id)
    if ra is None or ra.tenant_id != principal.tenant_id:
        raise HTTPException(404, "Risk assessment not found")
    system = db.get(GxPSystem, ra.system_id) if ra.system_id else None
    reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == ra.project_id))) if ra.project_id else []
    text = "\n".join(f"{r.req_code}: {r.description}" for r in reqs[:60]) or (ra.scope or "")
    m = ra.methodology_snapshot
    meth = json.dumps({"type": m["method_type"], "dimensions": [{"key": d["key"], "label": d.get("label"), "values": [s["value"] for s in d["scale"]]} for d in m["dimensions"]]})
    sources = retrieve(db, principal.tenant_id, f"risk management {ra.scope or ''} {system.name if system else ''}", k=5)
    return run_llm_task(db, principal, task="risk_recommendation", prompt_key="risk_recommendation", variables={"methodology": meth, "system": system.name if system else "n/a", "requirements": text}, sources=sources, project_id=ra.project_id, inp={"risk_assessment_id": str(ra.id)})


def regulatory_qa(db, principal, question: str) -> AIGeneration:
    sources = retrieve(db, principal.tenant_id, question, k=6, source_types=["regulation", "guidance", "standard", "sop", "policy"])
    return run_llm_task(db, principal, task="regulatory_qa", prompt_key="regulatory_qa", variables={"question": question}, sources=sources, inp={"question": question})


def consistency_check(db, principal, document_id) -> AIGeneration:
    doc = db.get(Document, document_id)
    if doc is None or doc.tenant_id != principal.tenant_id:
        raise HTTPException(404, "Document not found")
    v = db.get(DocumentVersion, doc.current_version_id)
    reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == doc.project_id))) if doc.project_id else []
    return run_llm_task(db, principal, task="consistency_check", prompt_key="consistency_check", variables={"doc_number": doc.doc_number, "version": v.label, "content": v.content[:60000], "requirements": "\n".join(f"{r.req_code}: {r.description}" for r in reqs[:100]) or "(none)"}, sources=[], project_id=doc.project_id, inp={"document_id": str(doc.id), "version": v.label})


DEFAULT_DELIVERABLES = {
    "csv_traditional": ["VP", "URS", "FRS", "RA", "IQ", "OQ", "PQ", "TM", "VSR"],
    "csa_risk_based": ["VP", "URS", "RA", "TM", "VSR"],
    "cqv": ["VP", "URS", "DQ", "IQ", "OQ", "PQ", "VSR"],
}


def completeness_check(db: Session, principal: Principal, project_id) -> AIGeneration:
    """Deterministic validation package completeness check (rules engine, no LLM)."""
    project = _project(db, principal, project_id)
    checks: list[dict] = []

    def add(key, label, ok, detail, severity="major"):
        checks.append({"key": key, "label": label, "passed": bool(ok), "detail": detail, "severity": severity})

    assessments = list(db.scalars(select(GxPAssessment).where(GxPAssessment.project_id == project.id)))
    add("gxp_assessment", "Approved GxP assessment", any(a.status == "approved" for a in assessments), f"{len(assessments)} assessment(s); approved: {sum(a.status == 'approved' for a in assessments)}")
    ras = list(db.scalars(select(RiskAssessment).where(RiskAssessment.project_id == project.id)))
    add("risk_assessment", "Approved risk assessment", any(r.status == "approved" for r in ras), f"{len(ras)} risk assessment(s)")
    reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id, Requirement.status != "obsolete")))
    approved_reqs = [r for r in reqs if r.status == "approved"]
    add("requirements", "All requirements approved", reqs and len(approved_reqs) == len(reqs), f"{len(approved_reqs)}/{len(reqs)} approved")
    ai_unapproved = [r.req_code for r in reqs if r.ai_generation_id and r.status != "approved"]
    add("ai_content_reviewed", "AI-assisted records approved by humans", not ai_unapproved, f"Unapproved AI-assisted: {', '.join(ai_unapproved) or 'none'}", "minor")
    tcs = list(db.scalars(select(TestCase).where(TestCase.project_id == project.id, TestCase.status != "obsolete")))
    add("test_cases", "All test cases approved before execution", tcs and all(t.status == "approved" for t in tcs), f"{sum(t.status == 'approved' for t in tcs)}/{len(tcs)} approved")
    execs = list(db.scalars(select(TestExecution).where(TestExecution.project_id == project.id, TestExecution.status != "voided")))
    unrev = [e for e in execs if e.status != "reviewed"]
    add("executions_reviewed", "All test executions reviewed", execs and not unrev, f"{len(execs) - len(unrev)}/{len(execs)} reviewed")
    m = build_matrix(db, principal.tenant_id, project.id)
    g = m["gaps"]
    add("critical_tested", "All critical requirements have tests", not g["untested_critical_requirements"], f"{len(g['untested_critical_requirements'])} untested critical requirement(s)")
    add("requirements_verified", "All tested requirements verified by a reviewed pass", not g["requirements_without_passed_test"], f"{len(g['requirements_without_passed_test'])} without reviewed pass")
    add("risks_resolved", "No unresolved residual risks", not g["unresolved_risks"], f"{len(g['unresolved_risks'])} unresolved")
    add("deviations_closed", "All deviations closed", not g["open_deviations"], f"{len(g['open_deviations'])} open")
    add("failed_tests_documented", "Every failed execution has a deviation", not g["failed_executions_without_deviation"], f"{len(g['failed_executions_without_deviation'])} undocumented failure(s)")
    tpl = db.get(ProjectTemplate, project.template_id) if project.template_id else None
    deliverables = (tpl.deliverables if tpl else None) or DEFAULT_DELIVERABLES.get(project.validation_strategy, DEFAULT_DELIVERABLES["csv_traditional"])
    known_types = {d.key for d in db.scalars(select(DocumentType).where(DocumentType.tenant_id == principal.tenant_id))}
    docs = list(db.scalars(select(Document).where(Document.project_id == project.id)))
    for key in deliverables:
        if key not in known_types:
            continue
        matching = [d for d in docs if d.doc_type_key == key]
        add(f"doc_{key}", f"Approved deliverable: {key}", any(d.effective_version_id for d in matching), f"{len(matching)} document(s); approved: {sum(1 for d in matching if d.effective_version_id)}")
    passed = sum(c["passed"] for c in checks)
    out = {"checks": checks, "passed": passed, "total": len(checks), "completeness_pct": round(100 * passed / len(checks), 1) if checks else 0, "trace_summary": m["summary"]}
    gen = _new_generation(principal, "completeness_check", "rules", "valcore", "rules-engine", "completeness_rules", "1.0", project.id, {"project_id": str(project.id)}, [])
    gen.output = out
    gen.output_text = json.dumps(out)
    gen.confidence = 1.0
    gen.confidence_basis = "Deterministic rule evaluation over current records."
    gen.citation_check = {"passed": True, "note": "No citations (rules engine)"}
    db.add(gen)
    record_event(db, "ai_generation", "ai_generations", gen.id, {"task": "completeness_check", "engine": "rules"})
    db.flush()
    return gen


def _project(db, principal, project_id) -> Project:
    p = db.get(Project, project_id)
    if p is None or p.tenant_id != principal.tenant_id:
        raise HTTPException(404, "Project not found")
    if not principal.can_access_site(p.site_id):
        raise HTTPException(403, "Project outside your site scope")
    return p


# ---------------------------------------------------------------- human review
def _req_code(db, tenant_id, project_id, spec_type) -> str:
    return f"{spec_type}-{next_number(db, tenant_id, f'req:{project_id}:{spec_type}'):03d}"


def _test_code(db, tenant_id, project_id, test_type) -> str:
    prefix = test_type.upper()[:4] if test_type in ("IQ", "OQ", "PQ", "UAT") else "TC"
    return f"{prefix}-{next_number(db, tenant_id, f'test:{project_id}:{prefix}'):03d}"


def review_generation(db: Session, principal: Principal, gen_id, decision: str, comment: str | None, selected: list[int] | None, risk_assessment_id=None) -> AIGeneration:
    gen = db.get(AIGeneration, gen_id)
    if gen is None or gen.tenant_id != principal.tenant_id:
        raise HTTPException(404, "AI generation not found")
    if gen.status != "pending_review":
        raise conflict(f"Generation is {gen.status}; it can only be reviewed once")
    if decision not in ("accept", "reject"):
        raise bad_request("decision must be accept or reject")
    if decision == "reject" and not (comment and comment.strip()):
        raise bad_request("A comment is required when rejecting AI output")
    now = utcnow()
    gen.reviewed_by, gen.reviewed_at, gen.review_comment = principal.user_id, now, comment
    if decision == "reject":
        gen.status = "rejected"
        record_event(db, "ai_output_rejected", "ai_generations", gen.id, {"task": gen.task})
        return gen

    applied: list[dict] = []
    out = gen.output or {}
    if gen.task == "urs_generation":
        items = out.get("requirements", [])
        idxs = selected if selected is not None else list(range(len(items)))
        for i in idxs:
            if not 0 <= i < len(items):
                raise bad_request(f"Invalid selection index {i}")
            it = items[i]
            r = Requirement(id=uuid.uuid4(), tenant_id=principal.tenant_id, project_id=gen.project_id, req_code=_req_code(db, principal.tenant_id, gen.project_id, "URS"), spec_type="URS", title=str(it.get("title", "Untitled"))[:300], description=str(it.get("description", "")), category=it.get("category") if it.get("category") in ("functional", "data_integrity", "security", "regulatory", "performance", "interface", "operational", "technical", "business") else "functional", criticality=it.get("criticality") if it.get("criticality") in ("high", "medium", "low") else "medium", gxp_impact=bool(it.get("gxp_impact", True)), acceptance_criteria=it.get("acceptance_criteria"), status="draft", ai_generation_id=gen.id, created_by=principal.user_id, owner_id=principal.user_id)
            db.add(r)
            db.flush()
            snapshot(db, r, "requirement", "Created from accepted AI suggestion", principal.user_id)
            applied.append({"type": "requirement", "id": str(r.id), "code": r.req_code})
    elif gen.task == "test_generation":
        items = out.get("test_cases", [])
        idxs = selected if selected is not None else list(range(len(items)))
        codes = {r.req_code: r for r in db.scalars(select(Requirement).where(Requirement.project_id == gen.project_id))}
        for i in idxs:
            if not 0 <= i < len(items):
                raise bad_request(f"Invalid selection index {i}")
            it = items[i]
            ttype = it.get("test_type") if it.get("test_type") in ("IQ", "OQ", "PQ", "functional", "configuration", "security", "integration", "regression", "exploratory", "UAT") else "functional"
            t = TestCase(id=uuid.uuid4(), tenant_id=principal.tenant_id, project_id=gen.project_id, test_code=_test_code(db, principal.tenant_id, gen.project_id, ttype), title=str(it.get("title", "Untitled"))[:300], test_type=ttype, approach=it.get("approach") if it.get("approach") in ("scripted", "unscripted", "exploratory", "csa_risk_based") else "scripted", objective=str(it.get("objective", "")), preconditions=it.get("preconditions"), steps=[{"n": n + 1, "instruction": s.get("instruction", ""), "expected": s.get("expected", "")} for n, s in enumerate(it.get("steps", []))], acceptance_criteria=it.get("acceptance_criteria"), risk_level=it.get("risk_level"), status="draft", created_by=principal.user_id, ai_generation_id=gen.id)
            db.add(t)
            db.flush()
            snapshot(db, t, "test_case", "Created from accepted AI suggestion", principal.user_id)
            for code in it.get("requirement_codes", []):
                if code in codes:
                    create_link(db, principal.tenant_id, principal.user_id, "requirement", codes[code].id, "test_case", t.id)
            applied.append({"type": "test_case", "id": str(t.id), "code": t.test_code})
    elif gen.task == "risk_recommendation":
        ra_id = risk_assessment_id or (gen.input or {}).get("risk_assessment_id")
        ra = db.get(RiskAssessment, uuid.UUID(str(ra_id))) if ra_id else None
        if ra is None or ra.tenant_id != principal.tenant_id:
            raise bad_request("Target risk assessment not found")
        if ra.status != "draft":
            raise conflict("Risk items can only be added to a draft risk assessment")
        items = out.get("risks", [])
        idxs = selected if selected is not None else list(range(len(items)))
        codes = {r.req_code: r for r in db.scalars(select(Requirement).where(Requirement.project_id == ra.project_id))} if ra.project_id else {}
        for i in idxs:
            if not 0 <= i < len(items):
                raise bad_request(f"Invalid selection index {i}")
            it = items[i]
            scores = it.get("suggested_initial_scores") or {}
            try:
                s_val, lvl = score(ra.methodology_snapshot, scores)
            except HTTPException:
                scores, s_val, lvl = {}, None, None  # suggestion not valid for methodology: leave unscored for the team
            n = next_number(db, principal.tenant_id, f"risk:{ra.id}")
            ri = RiskItem(id=uuid.uuid4(), tenant_id=principal.tenant_id, assessment_id=ra.id, project_id=ra.project_id, risk_code=f"R-{n:03d}", process_step=it.get("process_step"), hazard=str(it.get("hazard", "")), effect=it.get("effect"), cause=it.get("cause"), initial_scores=scores, initial_score=s_val, initial_level=lvl, controls=it.get("suggested_controls"), control_type=it.get("control_type"), acceptance_status="open", ai_generation_id=gen.id)
            db.add(ri)
            db.flush()
            for code in it.get("related_requirement_codes", []):
                if code in codes:
                    create_link(db, principal.tenant_id, principal.user_id, "requirement", codes[code].id, "risk_item", ri.id)
            applied.append({"type": "risk_item", "id": str(ri.id), "code": ri.risk_code})
    total = {"urs_generation": len(out.get("requirements", [])), "test_generation": len(out.get("test_cases", [])), "risk_recommendation": len(out.get("risks", []))}.get(gen.task)
    gen.status = "partially_accepted" if (total is not None and len(applied) < total) else "accepted"
    gen.applied_records = applied
    record_event(db, "ai_output_accepted", "ai_generations", gen.id, {"task": gen.task, "applied": len(applied), "status": gen.status})
    db.flush()
    return gen
