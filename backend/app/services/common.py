"""Shared domain helpers: controlled numbering, record snapshots, serialisation."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import HTTPException, status
from sqlalchemy import inspect, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.security import canonical_hash, utcnow
from app.models import Counter, RecordVersion


def next_number(db: Session, tenant_id: uuid.UUID, key: str) -> int:
    """Atomically allocate the next number in a per-tenant sequence (gap-free under concurrency)."""
    stmt = (
        insert(Counter)
        .values(tenant_id=tenant_id, key=key, value=1)
        .on_conflict_do_update(index_elements=["key", "tenant_id"], set_={"value": Counter.value + 1})
        .returning(Counter.value)
    )
    return db.execute(stmt).scalar_one()


def next_code(db: Session, tenant_id: uuid.UUID, key: str, prefix: str, width: int = 4) -> str:
    return f"{prefix}-{next_number(db, tenant_id, key):0{width}d}"


def to_dict(obj, exclude: tuple[str, ...] = ()) -> dict:
    out = {}
    for attr in inspect(obj).mapper.column_attrs:
        if attr.key in exclude:
            continue
        v = getattr(obj, attr.key)
        if isinstance(v, uuid.UUID):
            v = str(v)
        elif isinstance(v, (datetime, date)):
            v = v.isoformat()
        out[attr.key] = v
    return out


def record_hash(obj, exclude: tuple[str, ...] = ("updated_at", "created_at", "status", "approved_at", "version")) -> str:
    """Hash of the business content of a record (used to bind signatures to content)."""
    return canonical_hash(to_dict(obj, exclude=exclude))


def snapshot(db: Session, obj, entity_type: str, reason: str | None, user_id: uuid.UUID | None) -> RecordVersion:
    rv = RecordVersion(
        tenant_id=obj.tenant_id,
        entity_type=entity_type,
        entity_id=obj.id,
        version=obj.version,
        snapshot=to_dict(obj),
        change_reason=reason,
        changed_by=user_id,
        changed_at=utcnow(),
    )
    db.add(rv)
    return rv


def history(db: Session, entity_type: str, entity_id: uuid.UUID) -> list[RecordVersion]:
    return list(db.scalars(select(RecordVersion).where(RecordVersion.entity_type == entity_type, RecordVersion.entity_id == entity_id).order_by(RecordVersion.version)))


def bad_request(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=msg)


def conflict(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail=msg)


def apply_controlled_update(db: Session, obj, entity_type: str, changes: dict, *, reason: str | None, user_id, locked_statuses=("in_review",), reapproval_statuses=("approved",)) -> None:
    """Update a controlled record.

    * Records in review cannot be edited (cancel the workflow first).
    * Editing an approved record requires a reason, snapshots the approved version, and
      returns the record to draft (re-approval required). Nothing is silently overwritten.
    """
    if not changes:
        return
    status_ = getattr(obj, "status", None)
    if status_ in locked_statuses:
        raise conflict(f"Record is {status_}; cancel the approval workflow before editing")
    if status_ in ("obsolete", "superseded"):
        raise conflict(f"Record is {status_} and cannot be edited")
    if status_ in reapproval_statuses:
        if not reason or len(reason.strip()) < 5:
            raise bad_request("A reason for change (min. 5 characters) is required to modify an approved record")
        obj.status = "draft"
        if hasattr(obj, "approved_at"):
            obj.approved_at = None
    for k, v in changes.items():
        setattr(obj, k, v)
    obj.version = (obj.version or 1) + 1
    db.info["change_reason"] = reason
    db.flush()
    snapshot(db, obj, entity_type, reason, user_id)
