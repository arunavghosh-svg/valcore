"""AI Copilot governance: provenance, citation control, human review, no auto-approval."""
from __future__ import annotations

import json

import pytest

from app.ai.providers import LLMProvider, LLMResult, set_provider_override
from tests.conftest import ok


class StubProvider(LLMProvider):
    """Deterministic test double standing in for a real LLM (unit tests only)."""

    name = "stub"
    model = "stub-model-1"

    def __init__(self, payload: dict):
        self.payload = payload
        self.calls: list[tuple[str, str]] = []

    def complete(self, system, user):
        self.calls.append((system, user))
        return LLMResult(text=json.dumps(self.payload), provider=self.name, model=self.model, usage={"input_tokens": 1, "output_tokens": 1})


@pytest.fixture(autouse=True)
def _reset():
    yield
    set_provider_override(None)


@pytest.fixture()
def proj(tenants, login):
    a, _ = tenants
    eng = login(a, "validation_engineer")
    p = ok(eng.post("/projects", {"name": "AI project"}), 201)
    return a, eng, p


def test_unconfigured_provider_fails_honestly_and_is_recorded(proj):
    a, eng, p = proj
    r = eng.post("/ai/urs", {"project_id": p["id"], "description": "Samples are logged, tested and released by QC analysts with e-signatures."})
    assert r.status_code == 503
    gens = ok(eng.get("/ai/generations"))
    assert gens[0]["status"] == "failed" and "provider is configured" in gens[0]["error"].lower()


def test_urs_generation_provenance_citation_guard_and_review(proj, login):
    a, eng, p = proj
    stub = StubProvider({
        "requirements": [
            {"title": "Audit trail", "description": "The system shall record a time-stamped audit trail of GxP record changes [S1].", "category": "data_integrity", "criticality": "high", "gxp_impact": True, "acceptance_criteria": "Audit entry shows user, time, old/new value", "citations": ["S1", "S99"]},
            {"title": "Unique accounts", "description": "The system shall require unique user accounts per 21 CFR 11.999 [S42].", "category": "security", "criticality": "high", "gxp_impact": True, "acceptance_criteria": "Duplicate IDs rejected", "citations": ["S42"]},
        ],
        "assumptions": [], "open_questions": [],
    })
    set_provider_override(stub)
    g = ok(eng.post("/ai/urs", {"project_id": p["id"], "description": "QC results are entered, reviewed and approved with audit trail and electronic signatures."}))
    assert g["status"] == "pending_review" and g["ai_generated"] is True
    assert g["provider"] == "stub" and g["model"] == "stub-model-1" and g["prompt_key"] == "urs_generation" and g["prompt_version"]
    assert g["sources"], "retrieval should supply controlled sources"
    cc = g["citation_check"]
    assert "S42" in cc["invalid_citations"] and cc["removed_citation_entries"] >= 2 and cc["passed"] is False
    assert any("11.999" in m for m in cc["unverified_regulatory_mentions"])
    assert g["output"]["requirements"][0]["citations"] == ["S1"]
    assert "[S42]" not in g["output"]["requirements"][1]["description"]
    assert g["confidence"] is None and "human review" in g["confidence_basis"].lower()
    assert "never approve" in stub.calls[0][0].lower()
    # role without ai.review cannot accept
    assert login(a, "test_executor").post(f"/ai/generations/{g['id']}/review", {"decision": "accept"}).status_code == 403
    # partial acceptance → DRAFT records flagged as AI-assisted
    rev = ok(eng.post(f"/ai/generations/{g['id']}/review", {"decision": "accept", "selected_indices": [0], "comment": "Second item rejected – invalid citation"}))
    assert rev["status"] == "partially_accepted" and len(rev["applied_records"]) == 1
    reqs = ok(eng.get(f"/requirements?project_id={p['id']}"))
    assert len(reqs) == 1 and reqs[0]["status"] == "draft" and reqs[0]["ai_generation_id"] == g["id"]
    assert eng.post(f"/ai/generations/{g['id']}/review", {"decision": "accept"}).status_code == 409
    audit = ok(login(a, "auditor").get(f"/audit?entity_type=ai_generations&entity_id={g['id']}"))["items"]
    assert {"ai_generation", "ai_output_accepted"} <= {e["action"] for e in audit}


def test_reject_requires_comment(proj):
    a, eng, p = proj
    set_provider_override(StubProvider({"answer": "Audit trails must be computer-generated [S1].", "cited_sources": ["S1"], "insufficient_sources": False}))
    g = ok(eng.post("/ai/regulatory", {"question": "What must an audit trail record under Part 11?"}))
    assert g["confidence"] is not None and g["citation_check"]["passed"] is True
    assert eng.post(f"/ai/generations/{g['id']}/review", {"decision": "reject"}).status_code == 422
    assert ok(eng.post(f"/ai/generations/{g['id']}/review", {"decision": "reject", "comment": "Not needed"}))["status"] == "rejected"


def test_malformed_model_output_is_not_treated_as_success(proj):
    a, eng, p = proj

    class Broken(StubProvider):
        def complete(self, system, user):
            return LLMResult(text="I cannot produce JSON today", provider="stub", model="stub")

    set_provider_override(Broken({}))
    r = eng.post("/ai/urs", {"project_id": p["id"], "description": "A description of a GxP process that is long enough."})
    assert r.status_code == 502
    assert ok(eng.get("/ai/generations"))[0]["status"] == "failed"


def test_test_generation_requires_approved_requirements(proj):
    a, eng, p = proj
    ok(eng.post("/requirements", {"project_id": p["id"], "title": "Req", "description": "The system shall do X."}), 201)
    assert eng.post("/ai/tests", {"project_id": p["id"]}).status_code == 422


def test_completeness_check_is_rule_based(proj):
    a, eng, p = proj
    g = ok(eng.post("/ai/completeness", {"project_id": p["id"]}))
    assert g["engine"] == "rules" and g["status"] == "pending_review"
    assert g["output"]["completeness_pct"] < 100 and any(not c["passed"] for c in g["output"]["checks"])
