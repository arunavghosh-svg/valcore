from app.models.ai import AIGeneration, KnowledgeChunk, KnowledgeDocument  # noqa: F401
from app.models.documents import (  # noqa: F401
    Document,
    DocumentTemplate,
    DocumentType,
    DocumentVersion,
    ElectronicSignature,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowTask,
)
from app.models.identity import (  # noqa: F401
    Attachment,
    AuditEvent,
    Counter,
    Role,
    Site,
    Tenant,
    User,
    UserRole,
    UserSession,
)
from app.models.inventory import GxPSystem, Project, ProjectTemplate, SystemRelationship  # noqa: F401
from app.models.validation import (  # noqa: F401
    AssessmentTemplate,
    Deviation,
    GxPAssessment,
    RecordVersion,
    Requirement,
    RiskAssessment,
    RiskItem,
    RiskMethodology,
    TestCase,
    TestExecution,
    TestStepResult,
    TraceLink,
)

# Tables whose rows belong to exactly one tenant (RLS: tenant_id = app.tenant_id)
TENANT_TABLES = [
    "sites", "roles", "users", "user_roles", "user_sessions", "counters", "attachments",
    "gxp_systems", "system_relationships", "project_templates", "projects",
    "assessment_templates", "gxp_assessments", "risk_methodologies", "risk_assessments", "risk_items",
    "requirements", "record_versions", "trace_links", "test_cases", "test_executions",
    "test_step_results", "deviations", "document_types", "document_templates", "documents",
    "document_versions", "workflow_definitions", "workflow_instances", "workflow_tasks",
    "electronic_signatures", "ai_generations", "audit_events",
]
# Tables that also allow reading platform-wide rows (tenant_id IS NULL)
SHARED_READ_TABLES = ["knowledge_documents", "knowledge_chunks"]
