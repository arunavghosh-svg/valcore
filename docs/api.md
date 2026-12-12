# VALCORE – API

The complete, always-current reference is the generated OpenAPI documentation:

* Swagger UI: `http://<backend>:8000/api/docs`
* OpenAPI JSON: `http://<backend>:8000/api/openapi.json`

## Conventions

| Topic | Convention |
|---|---|
| Base path | `/api` |
| Authentication | `POST /api/auth/login` → httpOnly session cookie **and** `access_token` (JWT) in the body. API clients send `Authorization: Bearer <token>` |
| CSRF | Cookie-authenticated `POST/PUT/PATCH/DELETE` must send `X-Requested-With: valcore` |
| Tenant | Derived from the session only – never from the request |
| Errors | `{"detail": "..."}`; `401` unauthenticated/re-auth failed, `403` permission/SoD/site scope, `404` not found or other tenant, `409` state or version conflict, `422` validation (`errors` array), `423` account locked, `502/503` AI provider errors / not configured |
| Optimistic locking | Updates accept `expected_version`; mismatch → `409` |
| Controlled change | Updating an approved record requires `change_reason` (≥ 5 chars) and returns it to draft with `version + 1` |
| Timestamps | ISO-8601 UTC |

## Endpoint groups

| Group | Main endpoints |
|---|---|
| Auth | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/change-password`, `POST /auth/mfa/setup`, `POST /auth/mfa/enable` |
| Administration | `/admin/users`, `/admin/roles`, `/admin/permissions`, `/sites`, `/admin/settings`, `/config/document-types`, `/config/document-templates`, `/config/workflows`, `/config/assessment-templates`, `/config/risk-methodologies`, `/platform/tenants` (super admin) |
| Audit | `GET /audit?entity_type&entity_id&user_id&action&limit&offset`, `GET /audit/verify` |
| Inventory & projects | `/systems` (+ `/history`, `/relationships`), `/projects` (+ `/transition`), `/project-templates` |
| GxP assessment | `/assessments`, `PATCH /assessments/{id}` (answers), `POST /assessments/{id}/evaluate` |
| Risk | `/risk-assessments`, `/risk-assessments/{id}/items`, `PATCH /risk-items/{id}`, `POST /risk-items/{id}/acceptance` (re-auth), `GET /risk-register` |
| Requirements | `/requirements`, `POST /requirements/{id}/obsolete` |
| Traceability | `POST /trace/links`, `DELETE /trace/links/{id}?reason=`, `GET /trace/matrix`, `GET /trace/matrix.xlsx`, `GET /trace/drilldown/{type}/{id}` |
| Testing | `/test-cases`, `POST /test-cases/{id}/executions`, `PUT /executions/{id}/steps/{n}`, `POST /executions/{id}/steps/{n}/deviation`, `POST /executions/{id}/complete`, `POST /executions/{id}/void`, `POST /attachments` (multipart), `GET /attachments/{id}`, `/deviations` |
| Documents | `/documents`, `PUT /documents/{id}/draft`, `POST /documents/{id}/revisions`, `GET /documents/{id}/versions/{vid}/export?fmt=pdf|docx` |
| Workflow & signatures | `POST /workflows/submit`, `POST /workflows/submit-bulk`, `GET /workflows/my-tasks`, `GET /workflows`, `POST /workflows/tasks/{id}/sign`, `POST /workflows/{id}/cancel`, `GET /signatures/{type}/{id}` |
| AI | `GET /ai/status`, `POST /ai/urs|tests|risks|regulatory|consistency|completeness`, `GET /ai/generations`, `POST /ai/generations/{id}/review`, `/ai/knowledge`, `GET /ai/knowledge/search` |
| Dashboard / meta | `GET /dashboard`, `GET /modules` (implementation status), `GET /health` |

## Example: submit and sign

```bash
curl -s -c jar -H 'Content-Type: application/json' -d '{"organisation":"meridian","email":"val.engineer@meridian.example","password":"Valcore!Demo2026"}' http://localhost:8000/api/auth/login
```

```bash
curl -s -b jar -H 'X-Requested-With: valcore' -H 'Content-Type: application/json' -d '{"entity_type":"requirement","entity_id":"<id>"}' http://localhost:8000/api/workflows/submit
```

```bash
curl -s -b jar2 -H 'X-Requested-With: valcore' -H 'Content-Type: application/json' -d '{"decision":"approved","password":"<signer password>","comment":null}' http://localhost:8000/api/workflows/tasks/<task_id>/sign
```

Workflow `entity_type` values: `document_version`, `requirement`, `gxp_assessment`, `risk_assessment`,
`test_case`, `test_execution`.
