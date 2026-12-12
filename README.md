# VALCORE – GxP Validation Lifecycle Management Platform

*Intelligent Validation. Continuous Assurance. Trusted Compliance.*

VALCORE is a multi-tenant SaaS platform for planning, executing and maintaining the validated state of
GxP computerised systems and equipment (CSV, CSA, CQV) in pharma, biotech, medical-device and CDMO
organisations. It provides a system inventory, GxP and risk assessments, requirements, controlled
documents with configurable approval workflows and electronic signatures, test management and
execution, end-to-end traceability and a governed AI validation copilot.

> **Compliance statement.** Installing or using VALCORE does not by itself make an organisation GxP
> compliant, and the platform is not "pre-validated". It provides technical controls that *support*
> 21 CFR Part 11 / EU GMP Annex 11 expectations. The regulated company remains responsible for
> validating the platform for its intended use, its procedures, training and the content it creates.
> See [docs/compliance-mapping.md](docs/compliance-mapping.md).

## What is implemented (Phase 1–2 scope)

| Area | Status |
|---|---|
| Multi-tenant foundation (PostgreSQL row-level security, tenant-scoped sessions) | Implemented |
| Authentication: password policy, lockout, idle timeout, TOTP MFA, session revocation | Implemented |
| RBAC with configurable roles + site-scoped assignments (ABAC) | Implemented |
| Hash-chained, append-only audit trail with integrity verification | Implemented |
| GxP system inventory (systems, equipment, relationships, versioned history) | Implemented |
| GxP assessment & classification (configurable questionnaire + scoring rules) | Implemented |
| Quality risk management (configurable FMEA / additive / matrix methodologies, acceptance with re-authentication) | Implemented |
| Requirements management (URS/FRS/…; controlled change of approved records) | Implemented |
| Document management (templates, generated sections, versions, locking, revisions, PDF/DOCX export) | Implemented |
| Configurable workflow engine + electronic signatures (sequential/parallel, conditions, SoD, re-auth) | Implemented |
| Test management (test cases, controlled execution, evidence with checksums, review workflow) | Implemented |
| Traceability engine (bidirectional links, matrix, gap analysis, XLSX export) | Implemented |
| AI validation copilot (provider-agnostic, RAG over controlled sources, citation guard, human review) | Implemented – LLM tasks require a configured provider |
| Enterprise dashboard | Implemented (CAPA KPI explicitly "not available") |
| Deviations | **Partial** – raise/track/impact/root cause; no investigation/closure workflow |
| DIRA | **Partial** – as risk assessments of type `dira`; no data-flow mapping |
| CAPA, Change Control, Supplier Assessment | **Not started** (Phase 3) |
| Periodic Review, CQV workspace | **Not started** (Phase 4); schedule & equipment data visible |
| Report builder / scheduled reports | **Not started** (Phase 5) |
| SSO (OIDC/SAML), workflow delegation/escalation/e-mail | **Not started** (Phase 6) |

Unimplemented modules are shown in the UI as such and return no simulated data. The backend reports the
same status at `GET /api/modules`. Full roadmap and outstanding work: [docs/architecture.md](docs/architecture.md#11-roadmap--outstanding-work).

## Quick start (Docker)

```bash
cp .env.example .env
```

```bash
docker compose up --build
```

Open http://localhost:3000. The backend applies migrations and (with `VALCORE_SEED_DEMO=true`) loads the
synthetic demo organisation. API docs: http://localhost:8000/api/docs.

## Open in the browser (GitHub Codespaces)

Once this repository is on GitHub, open `https://codespaces.new/<owner>/<repo>`.
The dev container in `.devcontainer/` installs Docker, copies `.env.example` to `.env`
and runs `docker compose up -d --build`. The first build takes a few minutes; the
web app then opens on the forwarded port 3000 (Ports tab, "VALCORE web app").
The forwarded URL is private to your GitHub account unless you change its visibility.

## Demo organisation (synthetic data only)

Organisation identifier **`meridian`** – *Meridian Biologics Ltd (synthetic demo)*: two manufacturing sites
(Dublin, Cork), one QC laboratory (Galway), 5 GxP computerised systems (LIMS, CDS, MES, eQMS, ERP),
3 equipment assets, one CSV, one CSA and one CQV project with URS, FMEA risk assessment, test scripts and
executions (incl. a failure with deviation), a DIRA, controlled documents in several states and a pending
approval task. A second tenant (`harbour`) exists to demonstrate isolation.

All demo users share the password **`Valcore!Demo2026`** (demo only):

| User | Role |
|---|---|
| admin@meridian.example | Organisation Administrator |
| val.manager@meridian.example | Validation Manager |
| val.engineer@meridian.example | Validation Engineer |
| qa.manager@meridian.example | QA Manager |
| qa.reviewer@meridian.example | QA Reviewer |
| author@meridian.example | Document Author |
| tester@meridian.example | Test Executor |
| system.owner@meridian.example | System Owner |
| auditor@meridian.example | Read-only Auditor |
| site.admin@meridian.example | Site Administrator (Cork only) |
| superadmin@valcore.example (organisation `platform`) | SaaS Super Administrator |

## Local development

Requirements: Python 3.13, Node 22, PostgreSQL 16.

```bash
sudo -u postgres psql -f deploy/postgres/init.sql
```

```bash
cd backend && pip install -r requirements-dev.txt && alembic upgrade head && python -m app.seed && uvicorn app.main:app --reload
```

```bash
cd frontend && npm install && npm run dev
```

Tests (need a `valcore_test` database owned by `valcore_owner`, see `.github/workflows/ci.yml`):

```bash
cd backend && python -m pytest -q
```

## Repository layout

```
backend/            FastAPI application
  app/core/         config, DB/session + tenant context, security, permission catalogue
  app/models/       SQLAlchemy models (identity, inventory, validation, documents, AI)
  app/services/     audit trail, workflow engine, risk scoring, traceability, documents, storage, provisioning
  app/ai/           LLM providers, prompts (versioned), RAG retrieval, copilot governance
  app/api/          REST routers
  alembic/          migrations (0001 schema, 0002 RLS/grants/immutability triggers)
  tests/            security/isolation, lifecycle and AI governance tests
frontend/           Next.js 15 (App Router) + Tailwind UI
deploy/postgres/    database role bootstrap
docs/               architecture, security, compliance mapping, deployment, API, user guide
```

## Documentation

- [Architecture](docs/architecture.md) – components, data model, engines, roadmap & outstanding work
- [Security architecture](docs/security-architecture.md) – tenant isolation, authN/Z, audit, signatures
- [Regulatory compliance mapping](docs/compliance-mapping.md) – Part 11 / Annex 11 / GAMP 5 / ICH Q9 → controls
- [API](docs/api.md) – conventions; live OpenAPI at `/api/docs`
- [Deployment](docs/deployment.md) – Docker, Kubernetes notes, configuration, backups
- [User guide](docs/user-guide.md)
