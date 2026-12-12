# VALCORE – Architecture

## 1. Overview

```
 Browser ──HTTPS──▶ Next.js frontend (App Router, React 19, Tailwind)
                     │  same-origin /api/* rewrite (httpOnly session cookie, no CORS)
                     ▼
                 FastAPI backend (Python 3.13)
                     │  routers → services/engines → SQLAlchemy 2
                     │  per-request transaction sets app.tenant_id (RLS context)
                     ├──▶ PostgreSQL 16 (RLS, append-only triggers, hash-chained audit)
                     ├──▶ Object storage: local write-once FS or S3 (SSE-KMS) for evidence
                     └──▶ LLM provider (optional): Anthropic | OpenAI | Azure OpenAI
```

Design principles

* **Backend is the source of truth for every control.** Validation, permissions, segregation of duties,
  state transitions, signature binding and tenant isolation are enforced server-side; the UI only
  reflects them.
* **Configuration over code for regulatory logic.** Workflows, roles, signature meanings, risk
  methodologies, assessment questionnaires/scoring, document types and templates are tenant data,
  versioned and snapshotted into the records that use them. Nothing about "who approves what" is hard-coded.
* **Nothing approved is silently changed.** Approved records are locked; changes create a new version
  with a mandatory reason and re-approval. Append-only tables are enforced by database grants *and*
  triggers.
* **Honest status.** Unimplemented functionality returns explicit errors/notices (e.g. AI without a
  provider → `503` recorded as a failed generation; CAPA KPI → `null` with a "not yet available" note).

## 2. Technology

| Layer | Choice |
|---|---|
| Frontend | Next.js 15, React 19, TypeScript, Tailwind CSS, shadcn-style components (hand-written), lucide icons |
| API | FastAPI 0.167, Pydantic 2, OpenAPI at `/api/docs` |
| Persistence | PostgreSQL 16, SQLAlchemy 2.1, Alembic migrations, psycopg 3 |
| Documents | python-docx (DOCX), reportlab (PDF), openpyxl (XLSX trace matrix) |
| Auth | PyJWT (HS256) + server-side session table, bcrypt, PyOTP (TOTP) |
| AI | Official Anthropic SDK; OpenAI / Azure OpenAI over HTTPS; BM25 retrieval in PostgreSQL |
| Packaging | Docker images (non-root), docker-compose, GitHub Actions CI |

## 3. Multi-tenancy

* Every tenant-owned table has `tenant_id` and a PostgreSQL **row-level security** policy
  (`ENABLE` + `FORCE ROW LEVEL SECURITY`) comparing it with `current_setting('app.tenant_id')`.
* The API connects as **`valcore_app`**, which does not own the tables, so RLS cannot be bypassed by
  ownership. Migrations run as **`valcore_owner`**.
* `app.tenant_id` is set transaction-locally (`set_config(..., true)`) in an SQLAlchemy `after_begin`
  listener from the authenticated session, so it cannot leak across pooled connections.
* A bypass flag exists for platform provisioning only; the policy honours it **only when
  `current_user <> 'valcore_app'`** – the runtime role can never use it (tested).
* Shared read-only data (platform regulatory knowledge base) uses `tenant_id IS NULL` rows readable by all
  tenants but writable by none at runtime.
* Application-level checks (`get_or_404` with tenant comparison) provide defence in depth: cross-tenant
  IDs return `404`.

## 4. Data model (36 tables)

```
tenants ─┬─ sites
         ├─ roles ── user_roles(site_id?) ── users ── user_sessions
         ├─ audit_events (hash chain, append-only)   counters   attachments(sha256)
         ├─ gxp_systems ── system_relationships
         ├─ project_templates ── projects
         ├─ assessment_templates ── gxp_assessments(template_snapshot, answers, result)
         ├─ risk_methodologies ── risk_assessments(methodology_snapshot) ── risk_items
         ├─ requirements(parent_id, ai_generation_id) ── record_versions (snapshots, append-only)
         ├─ test_cases(steps) ── test_executions(test_case_version) ── test_step_results
         ├─ deviations
         ├─ trace_links (source_type/id → target_type/id, any traceable entity)
         ├─ document_types ── document_templates ── documents ── document_versions(locked, content_hash)
         ├─ workflow_definitions ── workflow_instances(definition_snapshot, record_hash) ── workflow_tasks
         ├─ electronic_signatures (append-only; meaning, record_hash, signature_hash)
         └─ ai_generations (provider, model, prompt version, sources, citation check, review)
knowledge_documents / knowledge_chunks (tenant_id NULL = platform library)
```

Every record carries `created_at`, `updated_at` and an optimistic-lock `version`; updates accept
`expected_version` and return `409` on conflict.

## 5. Audit trail

* A SQLAlchemy `before_flush` hook records create/update/delete of every audited model with field-level
  old/new values, user, UTC timestamp, IP and optional reason; business events (login, signature,
  workflow, AI review, exports, voids) are recorded explicitly.
* Events are **hash-chained per tenant** (`hash = SHA-256(prev_hash + canonical event)`) under a
  per-tenant advisory lock. `GET /api/audit/verify` recomputes the chain and reports the first broken
  sequence number (tamper detection is tested by disabling the trigger as the owner and editing a row).
* `audit_events`, `electronic_signatures` and `record_versions` are append-only: the app role has only
  `SELECT, INSERT`, and a trigger rejects `UPDATE/DELETE` for everyone.

## 6. Workflow engine & electronic signatures

* Definitions: ordered steps (same `order` = parallel), each with allowed roles, signature meaning,
  `min_approvals`, optional condition (`field op value`, evaluated on the record at submission). Resolved
  by specificity: project > site > document type > entity type. Definitions are snapshotted into each
  instance.
* Entity adapters (document version, requirement, GxP assessment, risk assessment, test case, test
  execution) define submit preconditions, the record hash and what "approved"/"rejected" means.
* Signing requires password re-authentication (+ TOTP if enabled), the user's role and site scope,
  and passes segregation-of-duties checks (author cannot approve; one signer per workflow – both
  tenant-configurable). The signature stores printed name, e-mail, meaning text, decision, UTC time,
  record version, **record hash at submission** and its own hash. If the record changed after
  submission the signature is refused.
* Rejection returns the record to draft with a mandatory comment. Overdue tasks are reported on the
  dashboard. AI can never be a signer.

## 7. Traceability engine

`trace_links` is a typed, bidirectional graph across GxP assessments, requirements, risk items, test
cases, executions, deviations and documents with allowed-direction rules. The engine provides
neighbours, multi-depth drill-down, the project matrix (requirement → risks → tests/latest reviewed
result → deviations, *verified* flag) and gap analysis: orphaned requirements, untested critical
requirements, requirements without a reviewed pass, unresolved risks, risks without verification,
tests without requirements, failed executions without deviations, open deviations. Exported to XLSX.

## 8. Document engine

Document types define numbering patterns and generators; templates (Markdown with `{{placeholders}}`
and `{{section:requirements:URS}}`, `{{section:risk_register}}`, `{{section:trace_matrix}}`, …) render
live record data into a new draft. Versions are major/minor; approval locks the version (DB trigger
prevents content change of locked versions), makes it effective, supersedes the previous one and
indexes it into the tenant knowledge base. Exports (PDF/DOCX) carry the signature manifestation and a
DRAFT watermark when not approved.

## 9. AI copilot

```
request → retrieve controlled sources (BM25 over approved knowledge chunks, tenant + platform)
        → versioned prompt (governance preamble + task template) → provider (Anthropic/OpenAI/Azure)
        → JSON parsing & validation → citation guard (invalid source IDs removed, regulatory
          references not present in sources flagged) → ai_generations (pending_review)
        → human review: accept (all/selected) → DRAFT records flagged ai_generation_id | reject (comment)
```

* Tasks: URS drafting, test case drafting, risk recommendations, regulatory Q&A, document consistency
  review (LLM); validation package completeness check (deterministic rules engine).
* Stored provenance: provider, model, prompt key/version, inputs, retrieved sources with versions,
  raw/parsed output, citation check, confidence and basis, requester, reviewer, decision, applied records.
* Anthropic calls stream via the official SDK with server-side refusal fallback enabled; refusals and
  truncation are recorded as failed generations, never as partial success.
* Without a provider every LLM task returns `503` and is recorded as a failed generation.

## 10. Frontend

App Router with an authenticated layout (sidebar of all modules, user/tenant header, idle-timeout
redirect). Module pages call the API through `/api` with credentials and the CSRF header
(`X-Requested-With: valcore`). Shared components: `WorkflowPanel` (status, sign, submit, cancel),
`SignDialog` (re-authentication, meaning, mandatory rejection comment), `SignatureList`,
`VersionHistory`, `TraceGraph`, `AuditTable`. AI-derived records carry an "AI-assisted" badge everywhere.
Dashboard charts are dependency-free SVG/CSS with labels/legends and a table view.

## 11. Roadmap & outstanding work

| Phase | Scope | Status |
|---|---|---|
| 1 | Tenancy, auth, RBAC/ABAC, audit, inventory, GxP assessment, risk, requirements, documents, workflow, e-signatures | **Done** |
| 2 | Test management, traceability, AI copilot, dashboard, demo data | **Done** |
| 3 | Deviation investigation/closure, CAPA, Change Control (trace-based impact analysis), DIRA data-flow mapping, Supplier assessment | Not started (deviation basics & DIRA-as-risk-assessment exist) |
| 4 | Periodic review records & continuous assurance, CQV workspace (commissioning, calibration, mapping data) | Not started |
| 5 | Report builder, scheduled reports, inspection-readiness pack, regulatory requirements mapping module in-app | Not started (static mapping in docs) |
| 6 | SSO (OIDC/SAML), SCIM, workflow delegation/escalation and e-mail notifications, pgvector semantic retrieval, Kubernetes Helm chart | Not started |

Known limitations / technical debt

* S3 storage backend is implemented but not integration-tested (local storage is tested).
* Retrieval is lexical (BM25); semantic embeddings are planned.
* Workflow definitions are edited as JSON in the admin UI (validated server-side); a visual editor is planned.
* Notification e-mails are not sent; tasks appear in "My approvals" and the dashboard.
* Document editing is Markdown; rich-text/Office round-tripping is not implemented.
* The regulatory library contains paraphrased summaries – customers should load licensed/official
  texts as controlled knowledge documents.
* No rate limiting at the API layer (expected at the ingress/WAF).
