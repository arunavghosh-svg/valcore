# VALCORE – Deployment

## Components

| Component | Image / runtime | Notes |
|---|---|---|
| Database | PostgreSQL 16 | Two roles: `valcore_owner` (migrations) and `valcore_app` (runtime, non-owner → RLS applies) |
| Backend | `backend/Dockerfile` (python:3.13-slim, non-root uid 10001) | Entrypoint runs `alembic upgrade head`, optional demo seed, then uvicorn on :8000 |
| Frontend | `frontend/Dockerfile` (node:22-alpine, Next.js standalone, non-root) | Proxies `/api/*` to the backend; `VALCORE_API_URL` is a **build argument** (rewrites are resolved at build time) |
| Object storage | Local volume (dev) or S3 (`VALCORE_STORAGE_BACKEND=s3`, SSE-KMS) | Evidence is write-once |

## Docker Compose (evaluation)

```bash
cp .env.example .env
```

```bash
docker compose up --build -d
```

* `deploy/postgres/init.sql` creates the roles and database on first start (demo passwords – change them).
* Set `VALCORE_SEED_DEMO=false` to start with an empty platform, then create tenants as the super
  administrator (`POST /api/platform/tenants`) – or seed once with `docker compose exec backend python -m app.seed`.
* Verified: images build, migrations apply on an empty database, seeding is idempotent, login through the
  frontend proxy works and the audit chain verifies.

## Production checklist

* `VALCORE_ENV=production` – the API refuses to start with the default/short JWT secret, insecure cookies
  or bcrypt cost < 12.
* Strong `VALCORE_JWT_SECRET` from a secrets manager; `VALCORE_COOKIE_SECURE=true`; TLS at the ingress.
* Managed PostgreSQL with encryption at rest, TLS (`?sslmode=require` in both URLs), PITR backups, and
  separate credentials for owner/app roles. Run migrations as a one-off job with the owner URL; the
  runtime pods only need the app URL (the entrypoint uses the migration URL, so in Kubernetes run a
  migration Job and override the container command to start uvicorn only).
* `VALCORE_FORWARDED_ALLOW_IPS` set to your ingress so client IPs in the audit trail are correct.
* S3 bucket with versioning/object lock (recommended for evidence), KMS key, IAM role for the backend.
* WAF/rate limiting at the edge; restrict DB network access to backend pods.
* AI: set `VALCORE_AI_PROVIDER` and the provider key via secrets. Review data-processing terms with the
  LLM provider before sending GxP content; leave `none` to disable LLM features.

## Kubernetes notes

Stateless backend and frontend Deployments (≥ 2 replicas), a migration Job per release, readiness probe
`GET /api/health` (backend) and `/login` (frontend), PodSecurity `restricted` (images run as non-root,
no write needs except the storage path when using local storage – use S3 in Kubernetes). A Helm chart
is planned (Phase 6).

## Backups & restore

Back up PostgreSQL (logical + PITR) and the object store together; after a restore run
`GET /api/audit/verify` per tenant to confirm audit-chain integrity. Test restores periodically.

## Upgrades

Database changes are delivered only as Alembic migrations (`backend/alembic/versions`). Upgrade:
deploy new images → run the migration Job → roll pods. Downgrades are supported by migrations for
development but are not recommended in production; restore from backup instead.
