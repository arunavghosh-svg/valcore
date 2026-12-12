"""Tenant provisioning: default roles and *configurable* starter configuration.

Everything created here is ordinary tenant data that an Organisation Administrator can
change (workflows, methodologies, questionnaires, templates, document types).
"""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.db import set_session_tenant
from app.core.permissions import DEFAULT_ROLES
from app.core.security import hash_password, utcnow
from app.models import (
    AssessmentTemplate,
    DocumentTemplate,
    DocumentType,
    Role,
    RiskMethodology,
    Tenant,
    User,
    UserRole,
    WorkflowDefinition,
)

DOC_TYPES = [
    ("VMP", "Validation Master Plan", None), ("VP", "Validation Plan", None), ("GXPA", "GxP Assessment Report", "gxp_assessment"),
    ("RA", "System Risk Assessment", "risk_register"), ("DIRA", "Data Integrity Risk Assessment", None), ("SA", "Supplier Assessment", None),
    ("URS", "User Requirements Specification", "requirements"), ("FRS", "Functional Requirements Specification", "requirements"),
    ("DS", "Design Specification", "requirements"), ("CS", "Configuration Specification", "requirements"),
    ("DQ", "Design Qualification", None), ("IQ", "Installation Qualification Protocol", "test_cases"), ("OQ", "Operational Qualification Protocol", "test_cases"),
    ("PQ", "Performance Qualification Protocol", "test_cases"), ("TS", "Test Script", "test_cases"), ("TM", "Traceability Matrix", "trace_matrix"),
    ("VSR", "Validation Summary Report", "test_summary"), ("FVR", "Final Validation Report", "test_summary"), ("PRR", "Periodic Review Report", None),
]

TEMPLATES: dict[str, str] = {
    "VP": """# Validation Plan – {{project.name}}

Document: {{doc.number}} · Project: {{project.code}} · Date: {{date}}

## 1. Purpose
This plan defines the validation approach, deliverables and responsibilities for {{system.name}}.

## 2. System description
{{section:system_profile}}

## 3. GxP assessment outcome
{{section:gxp_assessment}}

## 4. Validation strategy
Strategy: {{project.strategy}}. The extent of specification and testing is scaled to the outcome of the risk assessment (critical thinking, risk-based approach).

## 5. Deliverables
- User Requirements Specification
- Risk Assessment
- Test protocols (IQ/OQ/PQ or risk-based testing as applicable)
- Traceability Matrix
- Validation Summary Report

## 6. Roles and responsibilities
| Role | Responsibility |
|---|---|
| Validation Lead | Plans and coordinates validation activities |
| System Owner | Accountable for the system and its validated state |
| Quality Assurance | Independent review and approval |

## 7. Acceptance criteria
The system is considered fit for intended use when all critical requirements are verified, all deviations are closed or justified, and residual risks are accepted.
""",
    "URS": """# User Requirements Specification – {{system.name}}

Document: {{doc.number}} · Project: {{project.code}} · Date: {{date}}

## 1. Introduction
This URS defines the user requirements for {{system.name}} for its intended use: {{system.intended_use}}

## 2. Requirements
{{section:requirements:URS}}
""",
    "FRS": """# Functional Requirements Specification – {{system.name}}

Document: {{doc.number}} · Date: {{date}}

{{section:requirements:FRS}}
""",
    "RA": """# System Risk Assessment – {{system.name}}

Document: {{doc.number}} · Project: {{project.code}} · Date: {{date}}

## 1. Scope
Risk assessment of GxP functions of {{system.name}} using the configured methodology.

## 2. Risk register
{{section:risk_register}}
""",
    "GXPA": """# GxP Assessment – {{system.name}}

Document: {{doc.number}} · Date: {{date}}

{{section:system_profile}}

## Assessment outcome
{{section:gxp_assessment}}
""",
    "IQ": """# Installation Qualification Protocol – {{system.name}}

Document: {{doc.number}} · Project: {{project.code}}

## Test cases
{{section:test_cases:IQ}}
""",
    "OQ": """# Operational Qualification Protocol – {{system.name}}

Document: {{doc.number}} · Project: {{project.code}}

## Test cases
{{section:test_cases:OQ}}
""",
    "PQ": """# Performance Qualification Protocol – {{system.name}}

Document: {{doc.number}} · Project: {{project.code}}

## Test cases
{{section:test_cases:PQ}}
""",
    "TM": """# Requirements Traceability Matrix – {{project.name}}

Document: {{doc.number}} · Generated: {{date}}

{{section:trace_matrix}}
""",
    "VSR": """# Validation Summary Report – {{project.name}}

Document: {{doc.number}} · Date: {{date}}

## 1. System
{{section:system_profile}}

## 2. Test execution summary
{{section:test_summary}}

## 3. Traceability
{{section:trace_matrix}}

## 4. Deviations
{{section:deviations}}

## 5. Conclusion
[To be completed by the Validation Lead: state whether the system is fit for its intended use, with reference to the evidence above.]
""",
}

WORKFLOW_DEFAULTS = [
    ("Document approval (standard)", "document_version", None, [
        {"order": 1, "name": "Technical review", "meaning": "reviewer", "roles": ["validation_manager", "validation_engineer", "system_owner"], "min_approvals": 1},
        {"order": 2, "name": "QA approval", "meaning": "qa_approval", "roles": ["qa_manager", "qa_reviewer"], "min_approvals": 1},
    ]),
    ("Validation report approval", "document_version", "VSR", [
        {"order": 1, "name": "Technical review", "meaning": "reviewer", "roles": ["validation_manager"], "min_approvals": 1},
        {"order": 1, "name": "System owner approval", "meaning": "approver", "roles": ["system_owner"], "min_approvals": 1},
        {"order": 2, "name": "QA approval", "meaning": "qa_approval", "roles": ["qa_manager"], "min_approvals": 1},
        {"order": 3, "name": "Release for GxP use", "meaning": "final_release", "roles": ["qa_manager", "system_owner"], "min_approvals": 1},
    ]),
    ("Requirement approval", "requirement", None, [
        {"order": 1, "name": "Business approval", "meaning": "approver", "roles": ["system_owner", "validation_manager"], "min_approvals": 1},
        {"order": 2, "name": "QA approval", "meaning": "qa_approval", "roles": ["qa_manager", "qa_reviewer"], "min_approvals": 1, "condition": {"field": "gxp_impact", "op": "eq", "value": True}},
    ]),
    ("GxP assessment approval", "gxp_assessment", None, [
        {"order": 1, "name": "System owner approval", "meaning": "approver", "roles": ["system_owner", "validation_manager"], "min_approvals": 1},
        {"order": 2, "name": "QA approval", "meaning": "qa_approval", "roles": ["qa_manager", "qa_reviewer"], "min_approvals": 1},
    ]),
    ("Risk assessment approval", "risk_assessment", None, [
        {"order": 1, "name": "Risk owner review", "meaning": "reviewer", "roles": ["system_owner", "validation_manager"], "min_approvals": 1},
        {"order": 2, "name": "QA approval", "meaning": "qa_approval", "roles": ["qa_manager"], "min_approvals": 1},
    ]),
    ("Test case pre-approval", "test_case", None, [
        {"order": 1, "name": "Technical review", "meaning": "reviewer", "roles": ["validation_manager", "validation_engineer"], "min_approvals": 1},
        {"order": 2, "name": "QA approval", "meaning": "qa_approval", "roles": ["qa_manager", "qa_reviewer"], "min_approvals": 1, "condition": {"field": "risk_level", "op": "in", "value": ["high", "critical"]}},
    ]),
    ("Test execution review", "test_execution", None, [
        {"order": 1, "name": "Execution review", "meaning": "reviewer", "roles": ["validation_manager", "validation_engineer", "qa_reviewer"], "min_approvals": 1},
        {"order": 2, "name": "QA review of failures", "meaning": "qa_approval", "roles": ["qa_manager", "qa_reviewer"], "min_approvals": 1, "condition": {"field": "result", "op": "in", "value": ["fail", "pass_with_deviation"]}},
    ]),
]

GXP_QUESTIONS = [
    {"key": "gxp_records", "text": "Does the system create, modify, store or transmit records required by GxP regulations?", "category": "GxP relevance", "options": [{"value": "yes", "label": "Yes", "score": 3}, {"value": "no", "label": "No", "score": 0}]},
    {"key": "gxp_decision", "text": "Is the system used to support GxP decisions (e.g. batch release, product disposition, clinical decisions)?", "category": "GxP relevance", "options": [{"value": "yes", "label": "Yes", "score": 3}, {"value": "no", "label": "No", "score": 0}]},
    {"key": "patient_safety", "text": "Could a failure of the system plausibly impact patient safety?", "category": "Impact", "options": [{"value": "yes", "label": "Yes", "score": 4}, {"value": "no", "label": "No", "score": 0}]},
    {"key": "product_quality", "text": "Could a failure impact product quality?", "category": "Impact", "options": [{"value": "yes", "label": "Yes", "score": 3}, {"value": "no", "label": "No", "score": 0}]},
    {"key": "data_integrity", "text": "Could a failure compromise the integrity of GxP data (ALCOA+)?", "category": "Impact", "options": [{"value": "yes", "label": "Yes", "score": 3}, {"value": "no", "label": "No", "score": 0}]},
    {"key": "regulatory_submission", "text": "Is data from the system used in regulatory submissions or inspections?", "category": "Regulatory", "options": [{"value": "yes", "label": "Yes", "score": 2}, {"value": "no", "label": "No", "score": 0}]},
    {"key": "e_records", "text": "Does the system maintain electronic records in place of paper records?", "category": "Part 11 / Annex 11", "options": [{"value": "yes", "label": "Yes", "score": 1}, {"value": "no", "label": "No", "score": 0}]},
    {"key": "e_signatures", "text": "Are electronic signatures applied within the system?", "category": "Part 11 / Annex 11", "options": [{"value": "yes", "label": "Yes", "score": 1}, {"value": "no", "label": "No", "score": 0}]},
    {"key": "process_criticality", "text": "Business process criticality", "category": "Business", "options": [{"value": "high", "label": "High", "score": 2}, {"value": "medium", "label": "Medium", "score": 1}, {"value": "low", "label": "Low", "score": 0}]},
    {"key": "customisation", "text": "Degree of configuration / customisation", "category": "Complexity", "options": [{"value": "custom", "label": "Custom developed", "score": 2}, {"value": "configured", "label": "Configured product", "score": 1}, {"value": "standard", "label": "Standard / non-configured", "score": 0}]},
]

GXP_SCORING = {
    "gxp_trigger_questions": ["gxp_records", "gxp_decision", "patient_safety", "product_quality", "data_integrity"],
    "thresholds": [{"min": 0, "criticality": "low"}, {"min": 7, "criticality": "medium"}, {"min": 13, "criticality": "high"}],
    "field_rules": {
        "patient_safety_impact": {"question": "patient_safety", "map": {"yes": "high", "no": "none"}},
        "product_quality_impact": {"question": "product_quality", "map": {"yes": "high", "no": "none"}},
        "data_integrity_impact": {"question": "data_integrity", "map": {"yes": "high", "no": "low"}},
    },
    "impact_type_rule": {"direct_if_any": ["patient_safety", "product_quality", "gxp_decision"]},
    "er_question": "e_records",
    "es_question": "e_signatures",
    "approach_recommendation": {
        "high": "Full lifecycle validation with scripted testing of high-risk functions (GAMP 5 / CSA: scripted assurance for high process risk).",
        "medium": "Risk-based validation; scripted testing for high-risk functions, unscripted/exploratory testing elsewhere.",
        "low": "Lean CSA approach: leverage supplier evidence, unscripted testing, record-of-assurance.",
        "none": "Not GxP relevant: document rationale; no GxP validation required.",
    },
}

FMEA = {
    "name": "FMEA – Severity × Occurrence × Detectability (1–5)",
    "method_type": "product",
    "dimensions": [
        {"key": "S", "label": "Severity", "scale": [{"value": v, "label": l} for v, l in [(1, "Negligible"), (2, "Minor"), (3, "Moderate"), (4, "Major"), (5, "Critical")]]},
        {"key": "O", "label": "Occurrence", "scale": [{"value": v, "label": l} for v, l in [(1, "Remote"), (2, "Unlikely"), (3, "Occasional"), (4, "Likely"), (5, "Frequent")]]},
        {"key": "D", "label": "Detectability", "scale": [{"value": v, "label": l} for v, l in [(1, "Almost certain"), (2, "High"), (3, "Moderate"), (4, "Low"), (5, "Undetectable")]]},
    ],
    "levels": [{"level": "low", "min": 1, "max": 18}, {"level": "medium", "min": 19, "max": 47}, {"level": "high", "min": 48, "max": 79}, {"level": "critical", "min": 80, "max": 125}],
    "acceptance_rule": {"max_acceptable_level": "low"},
}

MATRIX = {
    "name": "Impact × Probability matrix (GAMP-style, 3×3)",
    "method_type": "matrix",
    "dimensions": [
        {"key": "impact", "label": "Impact", "scale": [{"value": 1, "label": "Low"}, {"value": 2, "label": "Medium"}, {"value": 3, "label": "High"}]},
        {"key": "probability", "label": "Probability", "scale": [{"value": 1, "label": "Low"}, {"value": 2, "label": "Medium"}, {"value": 3, "label": "High"}]},
    ],
    "matrix": {"1": {"1": "low", "2": "low", "3": "medium"}, "2": {"1": "low", "2": "medium", "3": "high"}, "3": {"1": "medium", "2": "high", "3": "high"}},
    "levels": [],
    "acceptance_rule": {"max_acceptable_level": "low"},
}


def provision_tenant(db: Session, *, name: str, slug: str, admin_email: str, admin_name: str, admin_password: str) -> tuple[Tenant, User]:
    tenant = Tenant(id=uuid.uuid4(), name=name, slug=slug.lower(), status="active", settings={"sod_author_cannot_approve": True, "sod_distinct_signers": True, "data_retention_years": 15})
    db.add(tenant)
    db.flush()
    set_session_tenant(db, tenant.id)
    roles = {}
    for key, spec in DEFAULT_ROLES.items():
        r = Role(id=uuid.uuid4(), tenant_id=tenant.id, key=key, name=spec["name"], permissions=spec["permissions"], is_system=True)
        db.add(r)
        roles[key] = r
    admin = User(id=uuid.uuid4(), tenant_id=tenant.id, email=admin_email.lower(), full_name=admin_name, password_hash=hash_password(admin_password), password_changed_at=utcnow())
    db.add(admin)
    db.flush()
    db.add(UserRole(tenant_id=tenant.id, user_id=admin.id, role_id=roles["org_admin"].id))
    for key, nm, gen in DOC_TYPES:
        db.add(DocumentType(tenant_id=tenant.id, key=key, name=nm, prefix="VAL", generator=gen, review_period_months=24 if key in ("VMP", "PRR") else None))
    for key, body in TEMPLATES.items():
        db.add(DocumentTemplate(tenant_id=tenant.id, doc_type_key=key, name=f"Standard {key} template", template_version=1, body=body))
    for nm, et, dt, steps in WORKFLOW_DEFAULTS:
        db.add(WorkflowDefinition(tenant_id=tenant.id, name=nm, entity_type=et, doc_type_key=dt, steps=steps))
    db.add(AssessmentTemplate(tenant_id=tenant.id, key="gxp_impact", name="GxP Impact & Classification Assessment", template_version=1, questions=GXP_QUESTIONS, scoring=GXP_SCORING))
    for m in (FMEA, MATRIX):
        db.add(RiskMethodology(tenant_id=tenant.id, **m))
    db.flush()
    return tenant, admin
