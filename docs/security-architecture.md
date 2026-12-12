# VALCORE – Security Architecture

## Threat model (summary)

| Threat | Primary controls |
|---|---|
| Cross-tenant data access | PostgreSQL RLS (FORCE) with non-owner runtime role; tenant from server-side session only; app-level tenant checks; tests for read/insert/ID-guessing |
| Account takeover | Password policy, bcrypt (cost ≥ 12 in production), lockout after 5 failures/30 min, TOTP MFA, idle timeout 30 min, server-side session revocation |
| CSRF | SameSite=Strict httpOnly cookie **and** mandatory `X-Requested-With: valcore` header on cookie-authenticated mutations |
| Privilege escalation | Permission catalogue, require(permission) on every route; site-scoped roles; site admins cannot grant roles outside their scope or org-level roles (tested) |
| Repudiation / record tampering | Hash-chained audit trail, append-only tables (grants + triggers), signatures bound to record hash, locked document versions (trigger) |
| Forged approvals | Re-authentication per signature, SoD rules, role/site eligibility checks, AI excluded from signing |
| Evidence tampering | Write-once storage, SHA-256 recorded at upload and verified on download |
| Prompt injection / AI fabrication | Governance preamble, controlled sources only, citation guard, output is never applied without human review and only as drafts |
| Secrets exposure | Settings from environment; production start-up refuses default JWT secret/insecure cookie/weak bcrypt; no secrets in images |

## Authentication

* `POST /api/auth/login` with organisation slug, e-mail, password (+ TOTP when enabled). Unknown user and wrong
  password return the same generic error; failures increment a counter and lock the account (a locked
  account returns `423`, and the TOTP prompt appears only after a correct password).
* On success the server creates a `user_sessions` row and issues a JWT (`sub`, `tid`, `sid`) as an
  httpOnly, SameSite=Strict cookie (Secure in production). Bearer tokens are accepted for API clients.
* Each request validates the JWT **and** the session row (not revoked, not idle beyond the timeout,
  user active); activity refreshes `last_seen_at`. Logout revokes the session.
* Password changes enforce the policy and differ from the current password.
* SSO (OIDC/SAML) is planned (Phase 6); the session model is designed to accept an external IdP.

## Authorisation

* 33 permissions (e.g. `document.write`, `signature.sign`, `risk.accept`, `ai.review`); 10 default roles
  provisioned per tenant and editable; custom roles supported.
* Role assignments may be scoped to a site (ABAC). Site scope is enforced when site-bound records
  (systems, projects and their child records) are created, modified or signed, when users/roles are
  administered, and in dashboard aggregation. *Limitation:* not every list endpoint filters by site yet –
  site-scoped users can currently read (not change) other sites' records in some lists.
* SaaS super administrators exist in the `platform` tenant and can only provision tenants.

## Data protection

* TLS terminates at the ingress; DB connections should use TLS in production (`?sslmode=require`).
* Evidence in S3 uses server-side encryption (SSE-KMS); local storage is for development.
* PostgreSQL storage encryption is expected from the managed database service.
* Retention is configurable per tenant (`data_retention_years`); records are not hard-deleted by the API.

## Audit & integrity

See [architecture §5](architecture.md#5-audit-trail). The auditor role has read-only access to the audit
trail and a one-click chain verification.

## Security testing

`backend/tests/test_security.py` covers: RLS on read and insert, runtime role cannot enable bypass,
cross-tenant ID access → 404, permission enforcement, site scope, lockout, CSRF header requirement,
idle timeout, logout revocation, password policy, MFA, audit append-only and capture, tamper detection,
role escalation prevention, tenant-scoped audit queries.

## Operational recommendations

Run behind a WAF with rate limiting; restrict database network access to the API; rotate
`VALCORE_JWT_SECRET` (forces re-login); back up PostgreSQL with PITR; monitor `audit/verify` periodically;
perform penetration testing before production use.
