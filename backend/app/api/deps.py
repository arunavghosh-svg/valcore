"""Request authentication, tenant binding and server-side authorisation."""
from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import new_session
from app.core.security import decode_access_token, utcnow
from app.models import User, UserSession

COOKIE_NAME = "valcore_session"
CSRF_HEADER = "x-requested-with"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class Principal:
    user: User
    tenant_id: uuid.UUID
    session_id: uuid.UUID
    permissions: set[str] = field(default_factory=set)
    role_keys: set[str] = field(default_factory=set)
    # None = all sites; otherwise the set of sites the user's roles are scoped to
    site_ids: set[uuid.UUID] | None = None

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id

    def has(self, perm: str) -> bool:
        return perm in self.permissions

    def can_access_site(self, site_id: uuid.UUID | None) -> bool:
        return self.site_ids is None or site_id is None or site_id in self.site_ids


@dataclass
class Ctx:
    db: Session
    principal: Principal

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.principal.tenant_id

    @property
    def user_id(self) -> uuid.UUID:
        return self.principal.user_id


def compute_principal(user: User, session_id: uuid.UUID) -> Principal:
    perms: set[str] = set()
    role_keys: set[str] = set()
    site_ids: set[uuid.UUID] | None = set()
    for ra in user.role_assignments:
        perms.update(ra.role.permissions or [])
        role_keys.add(ra.role.key)
        if ra.site_id is None:
            site_ids = None
        elif site_ids is not None:
            site_ids.add(ra.site_id)
    if not user.role_assignments:
        site_ids = set()
    return Principal(user=user, tenant_id=user.tenant_id, session_id=session_id, permissions=perms, role_keys=role_keys, site_ids=site_ids)


def _extract_token(request: Request) -> tuple[str | None, bool]:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip(), False
    return request.cookies.get(COOKIE_NAME), True


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail)


def get_ctx(request: Request) -> Iterator[Ctx]:
    token, from_cookie = _extract_token(request)
    if not token:
        raise _unauthorized()
    if from_cookie and request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "valcore":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Missing CSRF header")
    try:
        claims = decode_access_token(token)
        tenant_id = uuid.UUID(claims["tid"])
        user_id = uuid.UUID(claims["sub"])
        session_id = uuid.UUID(claims["sid"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise _unauthorized("Invalid or expired token") from exc

    db = new_session(tenant_id=tenant_id, user_id=user_id)
    try:
        sess = db.get(UserSession, session_id)
        now = utcnow()
        idle = timedelta(minutes=get_settings().idle_timeout_minutes)
        if sess is None or sess.user_id != user_id or sess.revoked_at is not None or sess.expires_at < now:
            raise _unauthorized("Session expired")
        if now - sess.last_seen_at > idle:
            sess.revoked_at = now
            db.commit()
            raise _unauthorized("Session timed out due to inactivity")
        user = db.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id))
        if user is None or not user.is_active:
            raise _unauthorized("User inactive")
        sess.last_seen_at = now
        db.info["user_name"] = user.full_name
        db.info["ip_address"] = request.client.host if request.client else None
        principal = compute_principal(user, session_id)
        db.commit()  # persist last_seen; new transaction re-applies tenant context
        yield Ctx(db=db, principal=principal)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def require(*perms: str):
    """Dependency factory: user must hold ALL listed permissions."""

    def _dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        missing = [p for p in perms if not ctx.principal.has(p)]
        if missing:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"Missing permission: {', '.join(missing)}")
        return ctx

    return _dep


def get_or_404(db: Session, model, obj_id: uuid.UUID, tenant_id: uuid.UUID, label: str | None = None):
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "tenant_id", tenant_id) != tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"{label or model.__name__} not found")
    return obj


def check_version(obj, expected: int | None) -> None:
    """Optimistic concurrency: reject stale updates."""
    if expected is not None and getattr(obj, "version", None) != expected:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"Record was modified by someone else (current version {obj.version}). Reload and retry.")
