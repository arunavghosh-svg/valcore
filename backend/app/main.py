"""VALCORE API application."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

import app.services.audit  # noqa: F401  (registers audit listeners)
from app.api import admin, ai, auth, dashboard, documents, inventory, testing, validation
from app.core.config import get_settings
from app.core.db import get_engine

log = logging.getLogger("valcore")

settings = get_settings()
app = FastAPI(
    title="VALCORE – GxP Validation Lifecycle Management API",
    version="0.2.0",
    description="Intelligent Validation. Continuous Assurance. Trusted Compliance.\n\n"
    "All endpoints are tenant-isolated (PostgreSQL RLS) and authorised server-side. "
    "Authenticate with `POST /api/auth/login` (cookie or bearer token). Cookie-authenticated "
    "mutating requests must send `X-Requested-With: valcore`.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Cache-Control", "no-store")
    return resp


@app.exception_handler(IntegrityError)
async def integrity_handler(request: Request, exc: IntegrityError):
    log.warning("Integrity error: %s", exc.orig)
    return JSONResponse(status_code=409, content={"detail": "The operation conflicts with existing data (duplicate or referenced record)."})


@app.exception_handler(DBAPIError)
async def dbapi_handler(request: Request, exc: DBAPIError):
    msg = str(exc.orig) if exc.orig else str(exc)
    if "immutable" in msg or "locked and cannot be modified" in msg or "row-level security" in msg:
        return JSONResponse(status_code=403, content={"detail": msg.splitlines()[0]})
    log.exception("Database error")
    return JSONResponse(status_code=500, content={"detail": "Database error"})


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    errs = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "; ".join(f"{e['field']}: {e['message']}" for e in errs), "errors": errs})


for r in (auth.router, admin.router, dashboard.router, inventory.router, validation.router, testing.router, documents.router, ai.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health", tags=["ops"])
def health():
    with get_engine().connect() as c:
        c.execute(text("SELECT 1"))
    return {"status": "ok", "version": app.version}


@app.get("/api/modules", tags=["ops"])
def modules():
    """Explicit implementation status of every module (no hidden placeholders)."""
    done = "implemented"
    return {
        "Multi-tenant foundation": done, "Authentication (password + TOTP MFA)": done, "RBAC / site-scoped ABAC": done,
        "Enterprise Dashboard": done, "Validation Project Management": done, "GxP System Inventory": done,
        "GxP Assessment & Classification": done, "Quality Risk Management": done, "Requirements Management": done,
        "Document Management & Approval": done, "Workflow engine & e-signatures": done, "Test Management & Execution": done,
        "Traceability engine": done, "AI Validation Copilot": "implemented (LLM tasks require a configured provider)",
        "Deviations": "partial – raise/track only; investigation/CAPA workflow is Phase 3",
        "CAPA": "not started (Phase 3)", "Change Control": "not started (Phase 3)", "DIRA": "not started (Phase 3)",
        "Supplier Assessment": "not started (Phase 3)", "CQV / Equipment Qualification workspace": "not started (Phase 4) – equipment can be registered in the inventory",
        "Periodic Review & Continuous Assurance": "not started (Phase 4) – review due dates tracked on systems",
        "SSO (OIDC/SAML)": "not started (Phase 6)", "Regulatory Requirements Mapping module": "documented mapping only (docs/compliance-mapping.md); UI module Phase 6",
        "Workflow delegation / escalation / e-mail reminders": "not started (Phase 6)",
    }
