"""Permission catalogue and default role templates.

Roles are stored per tenant in the ``roles`` table and are fully configurable by an
Organisation Administrator. The definitions below are only the *defaults* used when a
tenant is provisioned. All authorisation decisions are made server-side.
"""

PERMISSIONS: dict[str, str] = {
    # administration
    "tenant.admin": "Administer organisation settings",
    "users.manage": "Create and manage users",
    "roles.manage": "Configure roles and permissions",
    "sites.manage": "Manage sites",
    "workflow.manage": "Configure approval workflows",
    "config.manage": "Configure templates, methodologies and document types",
    "audit.read": "Read audit trail",
    "dashboard.read": "View dashboards",
    # inventory / projects
    "system.read": "View GxP system inventory",
    "system.write": "Create and edit GxP systems",
    "project.read": "View validation projects",
    "project.write": "Create and edit validation projects",
    # validation core
    "assessment.read": "View GxP assessments",
    "assessment.write": "Create and edit GxP assessments",
    "risk.read": "View risk assessments",
    "risk.write": "Create and edit risk assessments",
    "risk.accept": "Accept residual risk",
    "requirement.read": "View requirements",
    "requirement.write": "Create and edit requirements",
    "document.read": "View controlled documents",
    "document.write": "Author controlled documents",
    "test.read": "View test cases and executions",
    "test.write": "Author test cases",
    "test.execute": "Execute tests and record results",
    "test.review": "Review executed tests",
    "deviation.read": "View deviations",
    "deviation.write": "Raise and edit deviations",
    "trace.read": "View traceability",
    "trace.write": "Create and remove trace links",
    "signature.sign": "Apply electronic signatures within workflows",
    # AI
    "ai.use": "Use the AI Validation Copilot",
    "ai.review": "Accept or reject AI-generated output",
    "kb.manage": "Manage the controlled knowledge base",
}

_READ_ALL = [p for p in PERMISSIONS if p.endswith(".read")]

DEFAULT_ROLES: dict[str, dict] = {
    "org_admin": {
        "name": "Organisation Administrator",
        "permissions": list(PERMISSIONS),
    },
    "site_admin": {
        "name": "Site Administrator",
        "permissions": _READ_ALL + ["users.manage", "sites.manage", "system.write", "project.write"],
    },
    "validation_manager": {
        "name": "Validation Manager",
        "permissions": _READ_ALL
        + [
            "system.write", "project.write", "assessment.write", "risk.write", "requirement.write",
            "document.write", "test.write", "test.review", "deviation.write", "trace.write",
            "signature.sign", "ai.use", "ai.review", "config.manage", "workflow.manage",
        ],
    },
    "validation_engineer": {
        "name": "Validation Engineer",
        "permissions": _READ_ALL
        + [
            "system.write", "project.write", "assessment.write", "risk.write", "requirement.write",
            "document.write", "test.write", "test.execute", "deviation.write", "trace.write",
            "signature.sign", "ai.use", "ai.review",
        ],
    },
    "qa_manager": {
        "name": "QA Manager",
        "permissions": _READ_ALL + ["risk.accept", "signature.sign", "test.review", "ai.use", "ai.review", "kb.manage", "workflow.manage"],
    },
    "qa_reviewer": {
        "name": "QA Reviewer",
        "permissions": _READ_ALL + ["signature.sign", "test.review", "ai.use"],
    },
    "document_author": {
        "name": "Document Author",
        "permissions": _READ_ALL + ["document.write", "requirement.write", "signature.sign", "ai.use", "ai.review"],
    },
    "test_executor": {
        "name": "Test Executor",
        "permissions": _READ_ALL + ["test.execute", "deviation.write", "signature.sign"],
    },
    "system_owner": {
        "name": "System Owner",
        "permissions": _READ_ALL + ["system.write", "risk.accept", "signature.sign"],
    },
    "auditor": {
        "name": "Read-only Auditor",
        "permissions": _READ_ALL,
    },
}

# Electronic signature meanings (configurable per tenant via tenant.settings["signature_meanings"]).
DEFAULT_SIGNATURE_MEANINGS: dict[str, str] = {
    "author": "I am the author of this record and confirm its content is accurate and complete.",
    "reviewer": "I have reviewed this record and confirm it is technically correct.",
    "approver": "I approve this record for its intended use.",
    "qa_approval": "I approve this record on behalf of Quality Assurance.",
    "final_release": "I authorise the final release of this record / system for GxP use.",
}
