from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select

from app.api.deps import COOKIE_NAME, Ctx, compute_principal, get_ctx
from app.core.config import get_settings
from app.core.db import new_session
from app.core.security import (
    create_access_token,
    hash_password,
    new_totp_secret,
    password_policy_errors,
    totp_uri,
    utcnow,
    verify_password,
    verify_totp,
)
from app.models import Tenant, User, UserSession
from app.services.audit import record_event

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    organisation: str
    email: EmailStr
    password: str
    totp_code: str | None = None


def user_out(user: User, principal=None) -> dict:
    out = {"id": str(user.id), "email": user.email, "full_name": user.full_name, "job_title": user.job_title, "mfa_enabled": user.mfa_enabled, "is_super_admin": user.is_super_admin, "tenant_id": str(user.tenant_id)}
    if principal is not None:
        out["permissions"] = sorted(principal.permissions)
        out["roles"] = sorted(principal.role_keys)
        out["site_scope"] = None if principal.site_ids is None else [str(s) for s in principal.site_ids]
    return out


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    s = get_settings()
    generic = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid organisation, e-mail or password")
    db = new_session()
    try:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == body.organisation.strip().lower()))
        if tenant is None or tenant.status != "active":
            raise generic
        db.close()
        db = new_session(tenant_id=tenant.id)
        user = db.scalar(select(User).where(User.tenant_id == tenant.id, User.email == body.email.lower()))
        now = utcnow()
        if user is None:
            raise generic
        db.info["user_id"], db.info["user_name"] = user.id, user.full_name
        db.info["ip_address"] = request.client.host if request.client else None
        if user.locked_until and user.locked_until > now:
            record_event(db, "login_blocked_locked", "users", user.id, {})
            db.commit()
            raise HTTPException(status.HTTP_423_LOCKED, "Account locked after repeated failed attempts. Try later or contact an administrator.")
        if not user.is_active or not verify_password(body.password, user.password_hash):
            user.failed_logins += 1
            if user.failed_logins >= s.max_failed_logins:
                user.locked_until = now + timedelta(minutes=s.lockout_minutes)
                record_event(db, "account_locked", "users", user.id, {"failed_logins": user.failed_logins})
            record_event(db, "login_failed", "users", user.id, {})
            db.commit()
            raise generic
        if user.mfa_enabled and not verify_totp(user.mfa_secret or "", body.totp_code):
            record_event(db, "login_failed_mfa", "users", user.id, {})
            db.commit()
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="MFA code required" if not body.totp_code else "Invalid MFA code")
        user.failed_logins = 0
        user.locked_until = None
        user.last_login_at = now
        sess = UserSession(id=uuid.uuid4(), tenant_id=tenant.id, user_id=user.id, created_at=now, last_seen_at=now, expires_at=now + timedelta(minutes=s.access_token_minutes), ip_address=db.info["ip_address"], user_agent=(request.headers.get("user-agent") or "")[:400])
        db.add(sess)
        record_event(db, "login", "users", user.id, {"session_id": sess.id})
        db.commit()
        token = create_access_token(user_id=user.id, tenant_id=tenant.id, session_id=sess.id)
        response.set_cookie(COOKIE_NAME, token, httponly=True, secure=s.cookie_secure, samesite="strict", max_age=s.access_token_minutes * 60, path="/")
        principal = compute_principal(user, sess.id)
        return {"access_token": token, "token_type": "bearer", "user": user_out(user, principal), "tenant": {"id": str(tenant.id), "name": tenant.name, "slug": tenant.slug}, "idle_timeout_minutes": s.idle_timeout_minutes}
    finally:
        db.close()


@router.post("/logout")
def logout(response: Response, ctx: Ctx = Depends(get_ctx)):
    sess = ctx.db.get(UserSession, ctx.principal.session_id)
    if sess:
        sess.revoked_at = utcnow()
    record_event(ctx.db, "logout", "users", ctx.user_id, {})
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(ctx: Ctx = Depends(get_ctx)):
    tenant = ctx.db.get(Tenant, ctx.tenant_id)
    return {"user": user_out(ctx.principal.user, ctx.principal), "tenant": {"id": str(tenant.id), "name": tenant.name, "slug": tenant.slug}, "idle_timeout_minutes": get_settings().idle_timeout_minutes}


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/change-password")
def change_password(body: PasswordChangeIn, ctx: Ctx = Depends(get_ctx)):
    user = ctx.principal.user
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Current password is incorrect")
    errs = password_policy_errors(body.new_password)
    if errs:
        raise HTTPException(422, "Password " + "; ".join(errs))
    if verify_password(body.new_password, user.password_hash):
        raise HTTPException(422, "New password must differ from the current password")
    u = ctx.db.get(User, user.id)
    u.password_hash = hash_password(body.new_password)
    u.password_changed_at = utcnow()
    record_event(ctx.db, "password_changed", "users", u.id, {})
    return {"ok": True}


@router.post("/mfa/setup")
def mfa_setup(ctx: Ctx = Depends(get_ctx)):
    u = ctx.db.get(User, ctx.user_id)
    if u.mfa_enabled:
        raise HTTPException(409, "MFA already enabled")
    u.mfa_secret = new_totp_secret()
    return {"secret": u.mfa_secret, "otpauth_uri": totp_uri(u.mfa_secret, u.email)}


class MfaEnableIn(BaseModel):
    code: str


@router.post("/mfa/enable")
def mfa_enable(body: MfaEnableIn, ctx: Ctx = Depends(get_ctx)):
    u = ctx.db.get(User, ctx.user_id)
    if not u.mfa_secret or not verify_totp(u.mfa_secret, body.code):
        raise HTTPException(422, "Invalid verification code")
    u.mfa_enabled = True
    record_event(ctx.db, "mfa_enabled", "users", u.id, {})
    return {"ok": True}
