"""Database engine and tenant-scoped sessions.

Tenant isolation is enforced twice:

1. PostgreSQL row-level security (RLS) policies on every tenant-owned table compare
   ``tenant_id`` with the transaction-local setting ``app.tenant_id``. The runtime
   role (``valcore_app``) is not the table owner and RLS is FORCEd, so a query that
   forgets a tenant filter still cannot see another tenant's rows.
2. Repository/service code additionally filters by ``tenant_id`` (defence in depth).

``app.tenant_id`` is set with ``set_config(..., is_local => true)`` at the start of
every transaction, so it can never leak between pooled connections.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


_engine = None
_SessionLocal: sessionmaker | None = None


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True, future=True)
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=True)
    return _engine


def reset_engine() -> None:
    """Used by tests to rebind to a different database URL."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def _session_factory() -> sessionmaker:
    get_engine()
    assert _SessionLocal is not None
    return _SessionLocal


@event.listens_for(Session, "after_begin")
def _apply_tenant_context(session: Session, transaction, connection) -> None:  # noqa: ANN001
    tenant_id = session.info.get("tenant_id")
    bypass = session.info.get("bypass_rls", False)
    connection.execute(
        text("SELECT set_config('app.tenant_id', :t, true), set_config('app.bypass_rls', :b, true)"),
        {"t": str(tenant_id) if tenant_id else "", "b": "on" if bypass else "off"},
    )


def new_session(
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    user_name: str | None = None,
    bypass_rls: bool = False,
) -> Session:
    s = _session_factory()()
    s.info["tenant_id"] = tenant_id
    s.info["user_id"] = user_id
    s.info["user_name"] = user_name
    s.info["bypass_rls"] = bypass_rls
    return s


def set_session_tenant(session: Session, tenant_id: uuid.UUID) -> None:
    """Bind an existing (unscoped) session to a tenant for the remaining transactions."""
    session.info["tenant_id"] = tenant_id
    if session.in_transaction():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})


@contextmanager
def session_scope(**kwargs) -> Iterator[Session]:
    s = new_session(**kwargs)
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def owner_session() -> Session:
    """Session as the schema-owner role with RLS bypass enabled.

    Only for platform-level maintenance (migrations, seeding platform-wide reference
    data). Never used to serve API requests: the runtime role cannot bypass RLS.
    """
    eng = create_engine(get_settings().migration_database_url, pool_pre_ping=True, future=True)
    s = sessionmaker(bind=eng, expire_on_commit=False)()
    s.info["bypass_rls"] = True
    s.info["disable_audit"] = False
    return s
