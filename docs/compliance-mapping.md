# VALCORE – Regulatory Compliance Mapping

**Read this first.** This document maps regulatory expectations to *technical controls provided by
VALCORE* and to *responsibilities that remain with the regulated company*. Using VALCORE does not by
itself make an organisation compliant with 21 CFR Part 11, EU GMP Annex 11 or any other regulation, and
VALCORE is not delivered "validated". The customer must validate the platform for its intended use
(supplier documentation may be leveraged per GAMP 5 / CSA), establish procedures, train users and
govern the content they create. Regulatory references below are paraphrased for orientation – consult
the official texts.

This mapping is version-controlled with the source code (`docs/compliance-mapping.md`); the platform's
retrieval library of paraphrased regulatory summaries is in `backend/app/seed_regulatory.py` with a
`source_version` per entry.

Legend: **P** = provided by platform control · **S** = shared (platform supports, customer configures/operates) ·
**C** = customer responsibility.

## 21 CFR Part 11

| Clause (paraphrased) | VALCORE control | Evidence (code/tests) | Resp. |
|---|---|---|---|
| 11.10(a) Validation of systems | Supplier test suite (36 automated tests), architecture & security docs, CI; customer performs risk-based validation of their configuration | `backend/tests`, `.github/workflows/ci.yml` | S |
| 11.10(b) Accurate & complete copies | PDF/DOCX export of document versions with signature manifestation; XLSX trace matrix; JSON API | `services/documents.py`, `/trace/matrix.xlsx` | P |
| 11.10(c) Protection of records for retention period | Append-only tables; locked approved versions; write-once evidence with SHA-256; configurable retention setting; no hard delete of GxP records | migration `0002`, `services/storage.py` | S (backups, retention operations: C) |
| 11.10(d) Limit system access | Authentication, unique accounts, RBAC, site scope, lockout, idle timeout | `api/deps.py`, `test_security.py` | S |
| 11.10(e) Audit trails | Computer-generated, UTC time-stamped, field-level old/new values, user, reason; hash-chained; cannot be modified by users; retained with records; viewable by auditors | `services/audit.py`, `/audit`, `/audit/verify` | P |
| 11.10(f) Operational system checks | Enforced lifecycle states and transitions (projects, documents, tests, executions); approved-before-execution rule; release gate requiring approved VSR/FVR | `PROJECT_TRANSITIONS`, workflow adapters | P |
| 11.10(g) Authority checks | Permission checks per endpoint; role/site eligibility for signature steps; SoD rules | `require()`, `act_on_task` | P (role design: C) |
| 11.10(h) Device checks | Not applicable to a web platform beyond session binding | – | C |
| 11.10(i) Training | Not provided (no LMS integration) | – | C |
| 11.10(j) Accountability policies | Signature statement shown at signing; attributability of every action | `SignDialog` | C (policy) |
| 11.10(k) Systems documentation controls | Controlled documents with versioning & approval; this documentation set | document engine | S |
| 11.50 Signature manifestation | Printed name, date/time (UTC), meaning stored with signature and rendered in UI and exports | `electronic_signatures`, exports | P |
| 11.70 Signature/record linking | Signature stores record hash at submission + own hash; signing refused if record changed; signatures are append-only and cannot be copied | `workflow.py`, `test_validation_lifecycle.py` | P |
| 11.100 Uniqueness of e-signatures | Signatures bound to unique user accounts; accounts deactivated, never reassigned | users model | S (identity verification: C) |
| 11.200(a) Two components (ID + password) | Every signature requires password re-entry (+ TOTP if enabled) within an authenticated session | `reauthenticate()` | P |
| 11.300 ID/password controls | Password policy, lockout, MFA, session timeout, change password | `security.py`, auth API | S (periodic review of accounts: C) |

## EU GMP Annex 11

| Section | VALCORE control | Resp. |
|---|---|---|
| §1 Risk management | Configurable QRM methodologies, risk assessments linked to requirements & tests; risk-based approach recommendation from GxP assessment | S |
| §2 Personnel | – | C |
| §3 Suppliers & service providers | SaaS supplier documentation; supplier assessment module (Phase 3, not started) | C / planned |
| §4 Validation | Validation projects, inventory of GxP systems, URS, risk, test management, traceability, VSR release gate | P (as a tool for customer validations) |
| §5 Data (built-in checks) | Server-side validation of all inputs; enumerations; optimistic locking | P |
| §6 Accuracy checks | Re-authentication & SoD for critical approvals; second-person review of executions | S |
| §7 Data storage / backups | Write-once evidence storage, checksums; backups via managed DB/PITR | S |
| §8 Printouts | PDF/DOCX exports with signature manifestation, draft watermark | P |
| §9 Audit trails | Hash-chained audit trail with reasons for change on approved records | P (audit trail review procedure: C) |
| §10 Change & configuration management | Versioned workflow definitions, templates and methodologies snapshotted into records; controlled change of approved records; change control module (Phase 3) | S / planned |
| §11 Periodic evaluation | Periodic review dates in inventory, overdue KPI; periodic review module (Phase 4) | S / planned |
| §12 Security | RBAC/ABAC, MFA, lockout, idle timeout, tenant isolation (RLS) | P |
| §13 Incident management | Deviations (partial); CAPA (Phase 3) | S / planned |
| §14 Electronic signature | As Part 11 §11.50/11.70/11.200 above | P |
| §15 Batch release | Not in scope | – |
| §16 Business continuity | Stateless containers, managed DB with PITR (deployment guidance) | C |
| §17 Archiving | Exports; retention setting | S |

## Other frameworks

| Framework | How VALCORE supports it |
|---|---|
| GAMP 5 (2nd ed.) | GAMP category per system; configurable GxP assessment; risk-based scripted/unscripted testing; leveraging supplier evidence recorded in requirements/tests; lifecycle deliverable templates (VP, URS, FRS, DS, CS, RA, IQ/OQ/PQ, TM, VSR) |
| FDA CSA guidance | `csa_risk_based` strategy and project template, unscripted/exploratory test approaches, assurance records proportional to risk |
| ICH Q9(R1) | Configurable risk methodologies, initial/residual risk, formal risk acceptance with re-authentication, risk register, risk review via workflow |
| ICH Q10 | Workflow-based review/approval, deviation tracking (partial), management KPIs on the dashboard |
| EU GMP Annex 15 | CQV project strategy, DQ/IQ/OQ/PQ document types and test types, equipment inventory with calibration due dates (dedicated CQV workspace planned) |
| ALCOA+ | Attributable (unique users, attributed actions), Legible (exports), Contemporaneous (server UTC timestamps at step recording), Original (locked versions, write-once evidence), Accurate (validation, checksums), Complete/Consistent/Enduring/Available (append-only, retention, exports) |

## AI governance controls

| Expectation | Control |
|---|---|
| AI cannot approve controlled records | Signing requires a human principal with re-authentication; AI output is only ever created as DRAFT |
| AI content identifiable | `ai_generation_id` on records; "AI-assisted" badge; completeness check flags unapproved AI content |
| Human review mandatory | `pending_review` → accept (all/selected) or reject with mandatory comment |
| Provenance | Provider, model, prompt key/version, inputs, sources with versions, timestamp, reviewer stored in `ai_generations`; audit events |
| No fabricated citations | Only retrieved controlled sources may be cited; invalid IDs removed; regulatory references not present in sources are flagged |
| Controlled sources | Knowledge documents are approved/versioned; tenant documents are indexed only once approved; retirement requires a reason |

## Customer validation checklist (starting point)

1. Intended-use statement and GxP assessment of VALCORE itself.
2. Supplier assessment of the VALCORE provider (and hosting/LLM sub-processors if AI is enabled).
3. Configuration specification: roles, permissions, workflows, signature meanings, templates, methodologies.
4. Risk assessment focused on configured workflows, e-signatures, audit trail and tenant isolation.
5. Leverage supplier test evidence; execute risk-based verification of the configuration (scripted for high risk).
6. Procedures: account management, audit-trail review, backup/restore, incident & change management, AI use.
7. Periodic review of the platform.
