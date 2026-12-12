"""End-to-end validation lifecycle: assessment → requirements → risk → tests → documents."""
from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db import new_session
from app.services.common import bad_request  # noqa: F401
from app.services.risk import evaluate_assessment, score
from app.services.provisioning import FMEA, GXP_QUESTIONS, GXP_SCORING, MATRIX
from tests.conftest import PASSWORD, Api, ok, sign_pending


@pytest.fixture()
def team(tenants, login):
    a, b = tenants
    apis = {k: login(a, k) for k in ["validation_engineer", "validation_manager", "qa_manager", "qa_reviewer", "test_executor", "system_owner", "auditor", "document_author", "admin"]}
    return a, apis


@pytest.fixture()
def project(team):
    a, api = team
    eng = api["validation_engineer"]
    sys = ok(eng.post("/systems", {"name": "LIMS", "gxp_relevant": "yes", "system_type": "application", "gamp_category": "4"}), 201)
    p = ok(eng.post("/projects", {"name": "LIMS validation", "system_id": sys["id"], "criticality": "high"}), 201)
    return p, sys


def signers(api):
    return {"validation_manager": api["validation_manager"], "system_owner": api["system_owner"], "qa_manager": api["qa_manager"], "qa_reviewer": api["qa_reviewer"], "validation_engineer": api["validation_engineer"]}


# ---------------------------------------------------------------- pure logic
def test_fmea_and_matrix_scoring_are_configurable():
    assert score(FMEA, {"S": 5, "O": 4, "D": 4}) == (80, "critical")
    assert score(FMEA, {"S": 2, "O": 3, "D": 2}) == (12, "low")
    assert score(MATRIX, {"impact": 3, "probability": 2})[1] == "high"
    with pytest.raises(Exception):
        score(FMEA, {"S": 9, "O": 1, "D": 1})
    with pytest.raises(Exception):
        score(FMEA, {"S": 1, "O": 1})


def test_gxp_assessment_rules():
    tpl = {"questions": GXP_QUESTIONS, "scoring": GXP_SCORING, "template_version": 1}
    yes = {q["key"]: q["options"][0]["value"] for q in GXP_QUESTIONS}
    r = evaluate_assessment(tpl, yes)
    assert r["gxp_relevant"] and r["criticality"] == "high" and r["impact_type"] == "direct" and r["has_electronic_signatures"]
    no = {q["key"]: q["options"][-1]["value"] for q in GXP_QUESTIONS}
    r = evaluate_assessment(tpl, no)
    assert r["gxp_relevant"] is False and r["criticality"] == "none" and r["impact_type"] == "none"
    with pytest.raises(Exception):
        evaluate_assessment(tpl, {"gxp_records": "yes"})


# ---------------------------------------------------------------- GxP assessment workflow
def test_gxp_assessment_approval_updates_inventory(team, project):
    a, api = team
    p, sys = project
    eng = api["validation_engineer"]
    ga = ok(eng.post("/assessments", {"title": "GxP assessment", "system_id": sys["id"], "project_id": p["id"]}), 201)
    answers = {q["key"]: q["options"][0]["value"] for q in GXP_QUESTIONS}
    ok(eng.patch(f"/assessments/{ga['id']}", {"answers": answers, "rationale": "Direct impact LIMS used for release."}))
    # cannot submit before evaluation
    assert eng.post("/workflows/submit", {"entity_type": "gxp_assessment", "entity_id": ga["id"]}).status_code == 422
    ok(eng.post(f"/assessments/{ga['id']}/evaluate"))
    inst = ok(eng.post("/workflows/submit", {"entity_type": "gxp_assessment", "entity_id": ga["id"]}), 201)
    inst = sign_pending(signers(api), inst)
    assert inst["status"] == "completed"
    s = ok(eng.get(f"/systems/{sys['id']}"))
    assert s["impact_type"] == "direct" and s["criticality"] == "high" and s["validation_status"] == "planned"
    g = ok(eng.get(f"/assessments/{ga['id']}"))
    assert g["status"] == "approved" and len(g["signatures"]) == 2
    assert {x["meaning"] for x in g["signatures"]} == {"approver", "qa_approval"}


# ---------------------------------------------------------------- requirements & signatures
def _req(eng, p, **kw):
    body = {"project_id": p["id"], "title": "Audit trail", "description": "The system shall record an audit trail.", "criticality": "high", **kw}
    return ok(eng.post("/requirements", body), 201)


def test_requirement_workflow_sod_reauth_and_controlled_change(team, project):
    a, api = team
    p, _ = project
    eng, vm = api["validation_engineer"], api["validation_manager"]
    r = _req(eng, p)
    assert r["req_code"] == "URS-001"
    inst = ok(eng.post("/workflows/submit", {"entity_type": "requirement", "entity_id": r["id"]}), 201)
    task = [t for t in inst["tasks"] if t["status"] == "pending"][0]
    # wrong password → no signature
    assert vm.post(f"/workflows/tasks/{task['id']}/sign", {"decision": "approved", "password": "bad"}).status_code == 401
    # user without the step role
    assert api["test_executor"].post(f"/workflows/tasks/{task['id']}/sign", {"decision": "approved", "password": PASSWORD}).status_code in (403,)
    # editing while in review is blocked
    assert eng.patch(f"/requirements/{r['id']}", {"title": "changed"}).status_code == 409
    inst = sign_pending(signers(api), inst)
    assert inst["status"] == "completed"
    r2 = ok(eng.get(f"/requirements/{r['id']}"))
    assert r2["status"] == "approved"
    # approved record: change needs a reason and returns to draft (re-approval), history preserved
    assert eng.patch(f"/requirements/{r['id']}", {"description": "The system shall record a secure audit trail."}).status_code == 422
    r3 = ok(eng.patch(f"/requirements/{r['id']}", {"description": "The system shall record a secure audit trail.", "change_reason": "Clarified per QA review"}))
    assert r3["status"] == "draft" and r3["version"] == 2
    hist = ok(eng.get(f"/requirements/{r['id']}"))["history"]
    assert [h["version"] for h in hist] == [1, 2] and hist[0]["snapshot"]["description"].startswith("The system shall record an audit")


def test_author_cannot_approve_own_record(team, project):
    a, api = team
    p, _ = project
    vm = api["validation_manager"]
    r = _req(vm, p)
    inst = ok(vm.post("/workflows/submit", {"entity_type": "requirement", "entity_id": r["id"]}), 201)
    task = [t for t in inst["tasks"] if t["status"] == "pending"][0]
    res = vm.post(f"/workflows/tasks/{task['id']}/sign", {"decision": "approved", "password": PASSWORD})
    assert res.status_code == 403 and "Segregation of duties" in res.json()["detail"]


def test_conditional_step_skipped_for_non_gxp(team, project):
    a, api = team
    p, _ = project
    r = _req(api["validation_engineer"], p, gxp_impact=False)
    inst = ok(api["validation_engineer"].post("/workflows/submit", {"entity_type": "requirement", "entity_id": r["id"]}), 201)
    assert [t["status"] for t in inst["tasks"]].count("skipped") == 1


def test_rejection_returns_to_draft(team, project):
    a, api = team
    p, _ = project
    r = _req(api["validation_engineer"], p)
    inst = ok(api["validation_engineer"].post("/workflows/submit", {"entity_type": "requirement", "entity_id": r["id"]}), 201)
    t = [t for t in inst["tasks"] if t["status"] == "pending"][0]
    assert api["system_owner"].post(f"/workflows/tasks/{t['id']}/sign", {"decision": "rejected", "password": PASSWORD}).status_code == 422  # comment required
    inst = ok(api["system_owner"].post(f"/workflows/tasks/{t['id']}/sign", {"decision": "rejected", "password": PASSWORD, "comment": "Not testable"}))
    assert inst["status"] == "rejected"
    assert ok(api["validation_engineer"].get(f"/requirements/{r['id']}"))["status"] == "draft"


# ---------------------------------------------------------------- risk
def test_risk_assessment_scoring_acceptance_and_approval(team, project):
    a, api = team
    p, sys = project
    eng = api["validation_engineer"]
    meth = [m for m in ok(eng.get("/config/risk-methodologies")) if m["method_type"] == "product"][0]
    ra = ok(eng.post("/risk-assessments", {"title": "FMEA", "project_id": p["id"], "system_id": sys["id"], "methodology_id": meth["id"]}), 201)
    req = _req(eng, p)
    item = ok(eng.post(f"/risk-assessments/{ra['id']}/items", {"hazard": "Audit trail disabled", "initial_scores": {"S": 5, "O": 3, "D": 4}, "residual_scores": {"S": 5, "O": 2, "D": 2}, "requirement_ids": [req["id"]]}), 201)
    assert item["initial_level"] == "high" and item["residual_level"] == "medium" and item["acceptance_status"] == "mitigation_required"
    assert eng.post(f"/risk-assessments/{ra['id']}/items", {"hazard": "bad", "initial_scores": {"S": 7, "O": 1, "D": 1}}).status_code == 422
    # unresolved risk shows as a traceability gap
    gaps = ok(eng.get(f"/trace/matrix?project_id={p['id']}"))["gaps"]
    assert any(g["id"] == item["id"] for g in gaps["unresolved_risks"])
    # acceptance requires risk.accept + re-authentication
    assert eng.post(f"/risk-items/{item['id']}/acceptance", {"decision": "accepted", "rationale": "Acceptable residual", "password": PASSWORD}).status_code == 403
    assert api["system_owner"].post(f"/risk-items/{item['id']}/acceptance", {"decision": "accepted", "rationale": "Acceptable residual", "password": "nope"}).status_code == 401
    ok(api["system_owner"].post(f"/risk-items/{item['id']}/acceptance", {"decision": "accepted", "rationale": "Acceptable with procedural controls", "password": PASSWORD}))
    inst = ok(eng.post("/workflows/submit", {"entity_type": "risk_assessment", "entity_id": ra["id"]}), 201)
    assert sign_pending(signers(api), inst)["status"] == "completed"
    assert eng.post(f"/risk-assessments/{ra['id']}/items", {"hazard": "late add"}).status_code == 409


# ---------------------------------------------------------------- tests & traceability
def _approved_test(api, p, req_ids, risk="high"):
    eng = api["validation_engineer"]
    tc = ok(eng.post("/test-cases", {"project_id": p["id"], "title": "Verify audit trail", "test_type": "OQ", "objective": "Verify audit trail entries", "steps": [{"instruction": "Change a value", "expected": "Reason prompted"}, {"instruction": "Open audit trail", "expected": "Old/new value shown"}], "risk_level": risk, "requirement_ids": req_ids}), 201)
    assert tc["test_code"] == "OQ-001" or tc["test_code"].startswith("OQ-")
    inst = ok(eng.post("/workflows/submit", {"entity_type": "test_case", "entity_id": tc["id"]}), 201)
    sign_pending(signers(api), inst)
    return tc


def test_execution_rules_deviation_and_trace_matrix(team, project):
    a, api = team
    p, _ = project
    eng, tester = api["validation_engineer"], api["test_executor"]
    req = _req(eng, p)
    req_unt = _req(eng, p, title="Untested critical")
    tc = ok(eng.post("/test-cases", {"project_id": p["id"], "title": "Draft", "test_type": "OQ", "objective": "Not yet approved", "steps": [{"instruction": "x x", "expected": "y y"}]}), 201)
    assert tester.post(f"/test-cases/{tc['id']}/executions", {}).status_code == 409  # must be approved first
    tc = _approved_test(api, p, [req["id"]])
    ex = ok(tester.post(f"/test-cases/{tc['id']}/executions", {"environment": "VAL"}), 201)
    assert eng.put(f"/executions/{ex['id']}/steps/1", {"actual_result": "ok", "outcome": "pass"}).status_code == 403  # attributability
    ok(tester.put(f"/executions/{ex['id']}/steps/1", {"actual_result": "Reason dialog shown", "outcome": "pass"}))
    ok(tester.put(f"/executions/{ex['id']}/steps/2", {"actual_result": "Old value missing", "outcome": "fail"}))
    assert tester.post(f"/executions/{ex['id']}/complete", {}).status_code == 422  # failed step w/o deviation
    dev = ok(tester.post(f"/executions/{ex['id']}/steps/2/deviation", {"title": "Old value not shown", "description": "Audit trail lacks old value", "severity": "major"}), 201)
    # evidence upload
    up = tester.c.post("/api/attachments", headers=tester.h, data={"entity_type": "test_execution", "entity_id": ex["id"]}, files={"file": ("screenshot.png", b"\x89PNGfakebytes", "image/png")})
    att = ok(up, 201)
    dl = tester.c.get(f"/api/attachments/{att['id']}", headers=tester.h)
    assert dl.status_code == 200 and dl.headers["x-content-sha256"] == att["sha256"]
    done = ok(tester.post(f"/executions/{ex['id']}/complete", {}))
    assert done["result"] == "fail" and done["status"] == "executed"
    assert tester.put(f"/executions/{ex['id']}/steps/1", {"actual_result": "edit", "outcome": "pass"}).status_code == 409  # locked
    # executor cannot review own execution; QA step added for failures
    inst = ok(tester.post("/workflows/submit", {"entity_type": "test_execution", "entity_id": ex["id"]}), 201)
    assert sum(1 for t in inst["tasks"] if t["status"] != "skipped") == 2
    sign_pending({"validation_manager": api["validation_manager"], "qa_reviewer": api["qa_reviewer"]}, inst)
    m = ok(eng.get(f"/trace/matrix?project_id={p['id']}"))
    row = [r for r in m["rows"] if r["requirement"]["id"] == req["id"]][0]
    assert row["tests"][0]["latest_result"] == "fail" and row["verified"] is False
    assert row["deviations"][0]["id"] == dev["id"]
    assert any(g["id"] == req_unt["id"] for g in m["gaps"]["untested_critical_requirements"])
    assert any(g["id"] == req["id"] for g in m["gaps"]["requirements_without_passed_test"])
    dd = ok(eng.get(f"/trace/drilldown/requirement/{req['id']}?depth=4"))
    assert {n["type"] for n in dd["nodes"]} >= {"requirement", "test_case", "test_execution", "deviation"}
    x = eng.get(f"/trace/matrix.xlsx?project_id={p['id']}")
    assert x.status_code == 200 and x.content[:2] == b"PK"


# ---------------------------------------------------------------- documents
def test_document_lifecycle_lock_and_revision(team, project):
    a, api = team
    p, _ = project
    eng = api["validation_engineer"]
    _req(eng, p)
    doc = ok(eng.post("/documents", {"doc_type_key": "URS", "title": "URS", "project_id": p["id"]}), 201)
    assert doc["doc_number"].startswith("VAL-URS-") and "URS-001" in doc["current_version"]["content"]
    ok(eng.put(f"/documents/{doc['id']}/draft", {"content": doc["current_version"]["content"] + "\n\nAdded paragraph for review."}))
    vid = doc["current_version"]["id"]
    inst = ok(eng.post("/workflows/submit", {"entity_type": "document_version", "entity_id": vid}), 201)
    assert eng.put(f"/documents/{doc['id']}/draft", {"content": "tamper while in review"}).status_code == 409
    inst = sign_pending(signers(api), inst)
    assert inst["status"] == "completed"
    d = ok(eng.get(f"/documents/{doc['id']}"))
    assert d["status"] == "approved" and d["versions"][0]["locked"] is True
    # approved version cannot be changed – not via API ...
    assert eng.put(f"/documents/{doc['id']}/draft", {"content": "overwrite"}).status_code == 409
    # ... nor directly in the database (trigger)
    db = new_session(tenant_id=a["id"])
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE document_versions SET content='x' WHERE id=:i"), {"i": vid})
    db.rollback()
    db.close()
    # new revision preserves the approved one
    assert eng.post(f"/documents/{doc['id']}/revisions", {"change_summary": ""}).status_code == 422
    v2 = ok(eng.post(f"/documents/{doc['id']}/revisions", {"change_summary": "Add stability requirements"}), 201)
    assert v2["major"] == 2 and v2["status"] == "draft"
    d = ok(eng.get(f"/documents/{doc['id']}"))
    assert [v["label"] for v in d["versions"]] == ["2.0", "1.0"] and d["effective_version_id"] == vid
    pdf = eng.get(f"/documents/{doc['id']}/versions/{vid}/export?fmt=pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    docx = eng.get(f"/documents/{doc['id']}/versions/{vid}/export?fmt=docx")
    assert docx.status_code == 200 and docx.content[:2] == b"PK"
    # approved document became retrievable knowledge
    kb = ok(eng.get("/ai/knowledge?source_type=validation_document"))
    assert any(k["reference"] == doc["doc_number"] for k in kb)


def test_parallel_workflow_steps(team, project):
    a, api = team
    p, _ = project
    eng = api["validation_engineer"]
    doc = ok(eng.post("/documents", {"doc_type_key": "VSR", "title": "VSR", "project_id": p["id"]}), 201)
    inst = ok(eng.post("/workflows/submit", {"entity_type": "document_version", "entity_id": doc["current_version"]["id"]}), 201)
    pending = [t for t in inst["tasks"] if t["status"] == "pending"]
    assert len(pending) == 2 and {t["meaning"] for t in pending} == {"reviewer", "approver"}
    inst = ok(api["system_owner"].post(f"/workflows/tasks/{[t for t in pending if t['meaning']=='approver'][0]['id']}/sign", {"decision": "approved", "password": PASSWORD}))
    assert inst["current_order"] == 1  # still waiting for parallel reviewer
    t = [t for t in inst["tasks"] if t["status"] == "pending"][0]
    inst = ok(api["validation_manager"].post(f"/workflows/tasks/{t['id']}/sign", {"decision": "approved", "password": PASSWORD}))
    t = [t for t in inst["tasks"] if t["status"] == "pending"][0]
    assert t["meaning"] == "qa_approval"
    inst = ok(api["qa_manager"].post(f"/workflows/tasks/{t['id']}/sign", {"decision": "approved", "password": PASSWORD}))
    # final release: qa_manager already signed QA step and system_owner signed step 1 → SoD distinct signers blocks both
    pending = [t for t in inst["tasks"] if t["status"] == "pending"]
    assert pending and pending[0]["meaning"] == "final_release"
    r = api["qa_manager"].post(f"/workflows/tasks/{pending[0]['id']}/sign", {"decision": "approved", "password": PASSWORD})
    assert r.status_code == 403


def test_project_release_gate(team, project):
    a, api = team
    p, _ = project
    eng = api["validation_engineer"]
    for st in ["specification", "risk_assessment", "testing", "reporting"]:
        ok(eng.post(f"/projects/{p['id']}/transition", {"to_status": st}))
    r = eng.post(f"/projects/{p['id']}/transition", {"to_status": "released"})
    assert r.status_code == 409 and "Validation Summary" in r.json()["detail"]
    assert eng.post(f"/projects/{p['id']}/transition", {"to_status": "planning"}).status_code == 409


def test_dashboard_and_optimistic_locking(team, project):
    a, api = team
    p, sys = project
    eng = api["validation_engineer"]
    k = ok(eng.get("/dashboard"))["kpis"]
    assert k["total_projects"] == 1 and k["outstanding_capas"] is None
    assert eng.patch(f"/systems/{sys['id']}", {"software_version": "9", "expected_version": 99}).status_code == 409


def test_site_scoped_signer_cannot_sign_other_site_record(team, client):
    """A signer whose role is scoped to site 2 must not sign a record belonging to site 1."""
    a, api = team
    eng = api["validation_engineer"]
    p = ok(eng.post("/projects", {"name": "Site-1 project", "site_id": str(a["site_id"]), "criticality": "high"}), 201)
    r = _req(eng, p)
    inst = ok(eng.post("/workflows/submit", {"entity_type": "requirement", "entity_id": r["id"]}), 201)
    task = [t for t in inst["tasks"] if t["status"] == "pending"][0]
    email = f"scoped.owner@{a['slug']}.example.com"
    ok(api["admin"].post("/admin/users", {"email": email, "full_name": "Scoped Owner", "password": PASSWORD, "roles": [{"role_key": "system_owner", "site_id": str(a["site2_id"])}]}), 201)
    tok = ok(client.post("/api/auth/login", json={"organisation": a["slug"], "email": email, "password": PASSWORD}))["access_token"]
    scoped = Api(client, tok)
    r2 = scoped.post(f"/workflows/tasks/{task['id']}/sign", {"decision": "approved", "password": PASSWORD})
    assert r2.status_code == 403 and "site" in r2.json()["detail"]
    ok(api["system_owner"].post(f"/workflows/tasks/{task['id']}/sign", {"decision": "approved", "password": PASSWORD}))  # unscoped owner may sign
