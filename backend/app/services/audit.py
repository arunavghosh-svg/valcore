"""Automatic, tamper-evident audit trail.

A ``before_flush`` listener captures every insert/update/delete of models marked
``Audited`` (old and new values per attribute), together with the acting user and an
optional reason for change (``session.info['change_reason']``). Events are
hash-chained per tenant; a per-tenant advisory lock serialises chain extension.

Business events that are not plain row changes (login, signature, export, AI request)
are written with :func:`record_event`.
"""
from __future__ import annotations

import enum
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import event, inspect, select, text
from sqlalchemy.orm import Session

from app.core.security import canonical_hash, utcnow
from app.models.identity import AuditEvent

GENESIS = "0" * 64


def _jsonable(v):
    if isinstance(v, (uuid.UUID, Decimal)):
        return str(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, enum.Enum):
        return v.value
    return v


def _event_payload(ev: AuditEvent) -> dict:
    return {
        "tenant_id": str(ev.tenant_id),
        "seq": ev.seq,
        "occurred_at": ev.occurred_at.astimezone(UTC).isoformat(),
        "user_id": str(ev.user_id) if ev.user_id else None,
        "action": ev.action,
        "entity_type": ev.entity_type,
        "entity_id": ev.entity_id,
        "changes": ev.changes,
        "reason": ev.reason,
    }


def compute_hash(prev_hash: str, ev: AuditEvent) -> str:
    return canonical_hash({"prev": prev_hash, "event": _event_payload(ev)})


def _chain_state(session: Session, tenant_id: uuid.UUID) -> tuple[int, str]:
    cache = session.info.setdefault("_audit_chain", {})
    if tenant_id in cache:
        return cache[tenant_id]
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"audit:{tenant_id}"})
    row = session.execute(
        select(AuditEvent.seq, AuditEvent.hash)
        .where(AuditEvent.tenant_id == tenant_id)
        .order_by(AuditEvent.seq.desc())
        .limit(1)
    ).first()
    state = (row[0], row[1]) if row else (0, GENESIS)
    cache[tenant_id] = state
    return state


def _append(session: Session, *, tenant_id, action, entity_type, entity_id, changes, reason=None) -> AuditEvent:
    seq, prev = _chain_state(session, tenant_id)
    ev = AuditEvent(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        seq=seq + 1,
        occurred_at=utcnow(),
        user_id=session.info.get("user_id"),
        user_name=session.info.get("user_name"),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id else None,
        changes=changes,
        reason=reason if reason is not None else session.info.get("change_reason"),
        ip_address=session.info.get("ip_address"),
        prev_hash=prev,
    )
    ev.hash = compute_hash(prev, ev)
    session.info["_audit_chain"][tenant_id] = (ev.seq, ev.hash)
    session.add(ev)
    return ev


def record_event(session: Session, action: str, entity_type: str, entity_id=None, details: dict | None = None, reason: str | None = None, tenant_id=None) -> None:
    tid = tenant_id or session.info.get("tenant_id")
    if tid is None:
        return
    with session.no_autoflush:
        _append(session, tenant_id=tid, action=action, entity_type=entity_type, entity_id=entity_id, changes={k: _jsonable(v) for k, v in (details or {}).items()}, reason=reason)


def _tenant_of(obj) -> uuid.UUID | None:
    tid = getattr(obj, "tenant_id", None)
    if tid is None and obj.__class__.__name__ == "Tenant":
        return obj.id
    return tid


def _diff(obj, mode: str) -> dict:
    excl = set(getattr(obj, "__audit_exclude__", ())) | {"updated_at", "created_at"}
    state = inspect(obj)
    out: dict = {}
    for attr in state.mapper.column_attrs:
        key = attr.key
        if key in excl:
            continue
        hist = state.attrs[key].history
        if mode == "insert":
            val = getattr(obj, key)
            if val is not None:
                out[key] = {"new": _jsonable(val)}
        elif mode == "delete":
            out[key] = {"old": _jsonable(getattr(obj, key))}
        elif hist.has_changes():
            old = hist.deleted[0] if hist.deleted else None
            new = hist.added[0] if hist.added else None
            if old != new:
                out[key] = {"old": _jsonable(old), "new": _jsonable(new)}
    return out


@event.listens_for(Session, "before_flush")
def _audit_before_flush(session: Session, flush_context, instances) -> None:  # noqa: ANN001
    if session.info.get("disable_audit"):
        return
    with session.no_autoflush:
        for obj in list(session.new):
            if getattr(obj, "__audited__", False):
                if getattr(obj, "id", None) is None:
                    obj.id = uuid.uuid4()
                tid = _tenant_of(obj)
                if tid:
                    _append(session, tenant_id=tid, action="create", entity_type=obj.__tablename__, entity_id=obj.id, changes=_diff(obj, "insert"))
        for obj in list(session.dirty):
            if getattr(obj, "__audited__", False) and session.is_modified(obj, include_collections=False):
                changes = _diff(obj, "update")
                tid = _tenant_of(obj)
                if changes and tid:
                    _append(session, tenant_id=tid, action="update", entity_type=obj.__tablename__, entity_id=obj.id, changes=changes)
        for obj in list(session.deleted):
            if getattr(obj, "__audited__", False):
                tid = _tenant_of(obj)
                if tid:
                    _append(session, tenant_id=tid, action="delete", entity_type=obj.__tablename__, entity_id=obj.id, changes=_diff(obj, "delete"))


@event.listens_for(Session, "after_commit")
@event.listens_for(Session, "after_rollback")
def _reset_chain_cache(session: Session) -> None:
    session.info.pop("_audit_chain", None)


def verify_chain(session: Session, tenant_id: uuid.UUID) -> dict:
    prev = GENESIS
    count = 0
    for ev in session.scalars(select(AuditEvent).where(AuditEvent.tenant_id == tenant_id).order_by(AuditEvent.seq)):
        count += 1
        if ev.prev_hash != prev or compute_hash(prev, ev) != ev.hash or ev.seq != count:
            return {"valid": False, "events_checked": count, "broken_at_seq": ev.seq}
        prev = ev.hash
    return {"valid": True, "events_checked": count, "head_hash": prev}
