from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, declared_attr, mapped_column


class UUIDPk:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TenantScoped:
    """Marker mixin: table gets a tenant_id column and an RLS policy (see migration)."""

    @declared_attr
    def tenant_id(cls) -> Mapped[uuid.UUID]:  # noqa: N805
        return mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True, nullable=False)


class Versioned:
    """Optimistic-locking record version. Incremented on every business update."""

    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class Audited:
    """Marker: changes to subclasses are written to the tamper-evident audit trail."""

    __audited__ = True
    # attributes excluded from audit diffs (e.g. secrets)
    __audit_exclude__: tuple[str, ...] = ()
